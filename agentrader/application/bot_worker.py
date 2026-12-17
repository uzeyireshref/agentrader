"""Explicit terminal worker; never started by HTTP lifespan."""
import json
import sqlite3
import re
import time
import threading
import logging
import traceback
from pathlib import Path
from agentrader.shared.transport import request_budget,remaining_budget,RequestBudgetExpired
from contextlib import ExitStack, contextmanager, closing, nullcontext, suppress
from functools import partial
from dataclasses import dataclass

from .bot_inbox import BotInbox,BotError,READINESS_STORAGE_UNAVAILABLE,connect as connect_inbox
from .bot_engine import BotEngine,verified_store
from agentrader.migrations import connect
from agentrader.shared.locking import execution_lock,execution_lock_path,ExecutionBusy
from agentrader.shared.errors import ExchangeError, LocalRateLimit
from agentrader.shared.restore_fence import REQUIRED, review_required
from agentrader.shared.execution_owner import execution_owner
from agentrader.shared.error_records import ErrorAttempt, use_attempt
from agentrader.shared.mutation_deadline import command_deadline
from agentrader.bot.preflight_errors import PreflightRejection
from agentrader.bot.operation_catalog import OPERATIONS


@contextmanager
def engine_for(settings, *, store=None):
    from agentrader.shared.config import Config
    from agentrader.shared.exchange import DemoExchange
    from agentrader.bot.risk import RiskLimits
    connection = closing(verified_store(settings.execution_database)) if store is None else nullcontext(store)
    with connection as active_store:
        try:
            yield BotEngine(settings, DemoExchange(Config.load(), store=active_store),
                            active_store, RiskLimits.load(settings.bot_risk_profile))
        finally:
            if active_store.db.in_transaction:
                active_store.db.rollback()


@contextmanager
def turn_engine_factory(settings, factory, execute):
    if execute and factory is engine_for:
        # Keep the verified connection for this locked turn. Each phase still
        # constructs a fresh adapter and reloads credentials and risk limits.
        started = time.monotonic()
        with closing(verified_store(settings.execution_database)) as store:
            yield partial(engine_for, store=store), time.monotonic() - started
    else:
        yield factory, None


SINGLE_CONFIRM_BUDGET = 24


def process_bot_once(inbox,*,execute=False,factory=engine_for,checkpoint=None,admission=None,readiness=None,finalize=None,
                     error_records=None, defer_background_reads=False, queue_budget=None):
    """Process one job. The long-running worker retains an unwritten completion."""
    completion = _next_bot_completion(inbox, execute=execute, factory=factory,
                                      checkpoint=checkpoint, admission=admission, readiness=readiness,
                                      error_records=error_records, defer_background_reads=defer_background_reads,
                                      queue_budget=queue_budget)
    if completion is None:
        return None
    return finalize(completion) if finalize is not None else completion.persist(inbox)


@dataclass(frozen=True)
class BotJobCompletion:
    job_id: str
    claimed_at: float
    result: object = None
    error: str | None = None
    needs_review: bool = False
    attempt: ErrorAttempt | None = None

    def persist(self, inbox):
        result = inbox.finish(self.job_id, result=self.result, error=self.error,
                              claimed_at=self.claimed_at, needs_review=self.needs_review)
        if self.attempt is not None:
            try:
                self.attempt.job_result(result)
            except Exception:
                self.attempt.sink.drop('CAPTURE_FAILED')
        return result


def _next_bot_completion(inbox, *, execute, factory, checkpoint, admission, readiness, error_records,
                         defer_background_reads, queue_budget):
    with request_budget(queue_budget):
        job = inbox.claim(defer_background_reads=True) if defer_background_reads else inbox.claim()
    if job is None:
        return None
    attempt = None
    if error_records is not None and job['action'] not in ('SNAPSHOT', 'ANALYZE_PLAN', 'ANALYZE_PROTECTION'):
        attempt = ErrorAttempt(error_records, job['action'], 'worker', __name__, attempt_id=job['job_id'],
                               secrets=(inbox.settings.token, inbox.settings.bot_token))
        attempt.correlate(job_id=job['job_id'])
        try:
            payload = json.loads(job['payload'])
            attempt.input(payload)
            attempt.correlate(review_id=payload.get('review_id'), command_id=payload.get('command_id'))
            operation = payload.get('operation')
            if type(operation) is str and operation in OPERATIONS:
                attempt.record['operation'] = operation
        except Exception:
            error_records.drop('CAPTURE_FAILED')
    claimed_session = None

    def completion(*, result=None, error=None, needs_review=False):
        if error and claimed_session:
            result = dict(result or {}, **claimed_session)
            needs_review = True
        return BotJobCompletion(job['job_id'], job['updated_at'], result, error, needs_review, attempt)
    possibly_mutating = False
    try:
        with factory(inbox.settings) as engine, no_store_wait(engine.store):
            with request_budget(queue_budget):
                budget=admission(engine,job) if admission is not None else None
            if job['action'] in ('SNAPSHOT','ANALYZE_PLAN','ANALYZE_PROTECTION'):
                budget=min(12,budget) if budget is not None else 12
            previous = getattr(engine.commands, 'read_checkpoint', None)
            previous_gate = getattr(engine,'review_gate',None)
            try:
                if checkpoint is not None:
                    engine.commands.read_checkpoint = lambda: checkpoint(engine)
                if readiness:
                    engine.review_gate=lambda review:readiness.admit(
                        engine, review, job['created_at'], inbox,
                        job_budget=budget if budget == SINGLE_CONFIRM_BUDGET else 0)
                with request_budget(budget):
                    check_read_budget()
                    possibly_mutating = job['action'] == 'RECONCILE' or (execute and job['action'] == 'CONFIRM')
                    with use_attempt(attempt):
                        engine.confirmed_plan = None
                        try:
                            result=engine.perform(inbox,job,execute)
                        except Exception:
                            if engine.confirmed_plan:
                                bound = engine.store.db.execute("""
                                    SELECT s.session_id, json_extract(s.body,'$.status') AS session_status
                                    FROM plan_versions p JOIN managed_sessions s ON s.session_id=p.session_id
                                    WHERE p.plan_id=? AND p.version=? AND p.digest=?
                                      AND json_extract(s.body,'$.entry_id')=p.action_id
                                """, engine.confirmed_plan).fetchone()
                                if bound:
                                    claimed_session = dict(bound)
                            raise
            finally:
                engine.commands.read_checkpoint = previous
                engine.review_gate=previous_gate
    except BotError as exc:
        if attempt is not None:
            attempt.failure(exc.code, category='application_rejection', outcome='request_rejected')
            attempt.message_key(exc.code)
        return completion(error=exc.code)
    except ExchangeError as exc:
        delivery = exc.delivery_status if exc.delivery_status in ('NOT_SENT','REJECTED','UNKNOWN','READ_FAILED') else 'UNKNOWN'
        diagnostic = {'category':'EXCHANGE','correlation_id':job['job_id'],
                      'code':exc.code if type(exc.code) is int else None, 'delivery_status':delivery}
        if isinstance(exc, LocalRateLimit):
            diagnostic['reason'] = LocalRateLimit.reason
        elif isinstance(exc, RequestBudgetExpired) and delivery == 'READ_FAILED':
            diagnostic['reason'] = 'READ_BUDGET_EXPIRED'
        if attempt is not None:
            attempt.exchange(exc.code, exc.http_status, delivery)
            attempt.exception(exc, frames=True)
            attempt.message_key('BOT_EXCHANGE_UNAVAILABLE')
        return completion(error='BOT_EXCHANGE_UNAVAILABLE', result={'diagnostic': diagnostic})
    except PreflightRejection as exc:
        if attempt is not None:
            attempt.record_exception(exc, 'BOT_VALIDATION_OR_PREFLIGHT_REJECTED')
        # A public reason explains the rejection, never the delivery status.
        result = {'diagnostic': {'category':'PREFLIGHT','reason':exc.reason,'correlation_id':job['job_id']}}
        return completion(error='BOT_VALIDATION_OR_PREFLIGHT_REJECTED', result=result,
                          needs_review=possibly_mutating)
    except (ValueError,KeyError,TypeError,ArithmeticError) as exc:
        if attempt is not None:
            attempt.failure('BOT_VALIDATION_OR_PREFLIGHT_REJECTED', category='validation', outcome='rejected')
            attempt.exception(exc, frames=True)
        frames=[(Path(f.filename).name,f.lineno,f.name) for f in traceback.extract_tb(exc.__traceback__)]
        logging.getLogger(__name__).warning('Bot validation correlation=%s exception=%s frames=%s',job['job_id'],type(exc).__name__,frames)
        return completion(error='BOT_VALIDATION_OR_PREFLIGHT_REJECTED', needs_review=possibly_mutating)
    except (OSError,sqlite3.Error) as exc:
        if attempt is not None:
            attempt.failure('BOT_STORAGE_UNAVAILABLE', category='storage', outcome='unavailable')
            attempt.exception(exc, frames=True)
        return completion(error='BOT_STORAGE_UNAVAILABLE', needs_review=possibly_mutating)
    except Exception as exc:
        if attempt is not None:
            attempt.failure('BOT_JOB_UNAVAILABLE', category='exception', outcome='failed')
            attempt.exception(exc, frames=True)
        # A claimed job must reach the same finalizer even when the handler
        # has no typed result. Interruptions still use restart recovery.
        logging.getLogger(__name__).error('Bot job execution failed correlation=%s exception=%s',
                                          job['job_id'], type(exc).__name__)
        return completion(error='BOT_JOB_UNAVAILABLE', needs_review=possibly_mutating)
    return completion(result=result)


def check_read_budget():
    if remaining_budget(12) <= 0:
        raise RequestBudgetExpired('GET')


def timer_job_admission(engine,timers,inbox,job,*,now_ms=None,budget_ms=16000):
    """Conservative one-request budget, not a bound on a whole user operation.

    A refused job is explicitly failed before perform, never requeued/replayed.
    Local timer inspection and reviewed disable remain possible to avoid lockout.
    """
    if not timers:return
    from agentrader.bot.cancel_timers import load,DISABLE,QUERY
    now=int(time.time()*1000) if now_ms is None else now_ms
    tight=False;remaining=[]
    for timer_id,source in timers.items():
        row,body=load(engine.commands,timer_id)
        if source!=body['source_digest']:raise BotError('BOT_TIMER_CONTEXT_CHANGED')
        if (row['state']!='ACTIVE' or now<row['last_attempt_ms'] or
                min(body['lease_until_ms'],row['last_attempt_ms']+body['heartbeat_ms'],
                    row['last_attempt_ms']+body['countdown_ms'])-now<=budget_ms):
            tight=True
        remaining.append((min(body['lease_until_ms'],row['last_attempt_ms']+body['heartbeat_ms'],row['last_attempt_ms']+body['countdown_ms'])-now-1000)/1000)
    if not tight:return max(0,min(remaining))
    payload=json.loads(job['payload'])
    if job['action']=='CONTEXT':return
    if job['action'] in ('PREVIEW_COMMAND','READ_COMMAND') and payload['operation'] in (DISABLE,QUERY):return
    if job['action']=='CONFIRM':
        # This only selects the admission exemption. confirm still validates the
        # review digest, account, expiry, authority and command before sending.
        review=inbox.row(payload['review_id'])
        result=json.loads(review['result']) if review['result'] else {}
        if review['action']=='PREVIEW_COMMAND' and result.get('kind')=='COMMAND':
            _,command=engine.commands._row(result['payload']['command_id'])
            if command['request']['operation'] in (DISABLE,QUERY):return
    raise BotError('BOT_TIMER_PRIORITY_REQUIRED',409)


from agentrader.bot.uncertainty import uncertain_financial


def tick_timers(engine,timers):
    from agentrader.bot.cancel_timers import tick
    for tid,source in list(timers.items()):
        if remaining_budget(12) <= 0:
            return
        try:
            result=tick(engine.commands,tid,source,execute=True)
        except (ValueError,ExchangeError):result={'worker_state':'STOPPED_UNCERTAIN'}
        if result['worker_state'] not in ('WAITING','REFRESHED'):timers.pop(tid,None)


@contextmanager
def no_store_wait(store):
    db = store.db
    previous = db.execute('PRAGMA busy_timeout').fetchone()[0]
    db.execute('PRAGMA busy_timeout=0')
    try:
        yield
    finally:
        db.execute(f'PRAGMA busy_timeout={int(previous)}')


def monitor(engine,timers,*,error_records=None,first_session=None,verified_at=None,inventory='account'):
    sessions=engine.store.sessions()
    grid = any(s.get('engine') in ('grid-v2','neutral-v2') for s in sessions)
    terminal_recovery = (not timers and len(sessions)==1 and sessions[0].get('engine')=='v2'
                         and engine.store.db.execute("SELECT 1 FROM control WHERE name=?",
                             ('terminal_recovery_halt:'+sessions[0]['id'],)).fetchone() is not None)
    terminal_read = False
    if not timers and len(sessions) == 1 and sessions[0].get('engine') == 'v2':
        from agentrader.bot.single_evidence import read_session_evidence
        evidence = read_session_evidence(engine.store.db, sessions[0]['id'])
        terminal_read = bool(evidence and any(
            row.get('verified') == 'FINISHED' and row.get('child_id')
            and not row.get('child_pending') and not row.get('unresolved')
            for row in evidence[1]['orders'].values()))
    if timers or terminal_read or not all(s.get('engine')=='v2' for s in sessions):
        inventory = 'account'
    with request_budget(45 if not timers and (grid or terminal_recovery or terminal_read) else 12), no_store_wait(engine.store):
        return _monitor_sessions(engine, timers, error_records, sessions, first_session,
                                 terminal_read=terminal_read, verified_at=verified_at, inventory=inventory)


def _monitor_sessions(engine,timers,error_records,sessions,first_session, *, terminal_read=False, verified_at=None,inventory='account'):
    from agentrader.bot.account_runtime import runner_for
    from agentrader.bot.history import PendingTradeHistory, TradeHistoryCoverage
    from agentrader.shared.runtime import monitor_session
    tick_timers(engine,timers)
    sessions = sorted(sessions,key=lambda session:session['id'])
    cursor = engine.store.db.execute("SELECT value FROM control WHERE name='monitor_next_session'").fetchone()
    if cursor:
        start = next((i for i,s in enumerate(sessions) if s['id'] >= cursor[0]),0)
        sessions = sessions[start:] + sessions[:start]
    if first_session:
        sessions.sort(key=lambda s: not (s['id']==first_session and s.get('engine')=='v2'))
    resume = None
    filled_entries = {}
    turn_started = time.monotonic()
    for index,session in enumerate(sessions):
        if remaining_budget(12) <= 0:
            if resume is None:
                resume = index
            for deferred in sessions[index:]:
                engine.store.runtime_health(deferred['id'],dict(state='MONITOR_BUDGET_DEFERRED'),time.time())
            break
        tick_timers(engine,timers)
        sid = session['id']
        pause_key, retry_key = 'bot_monitor_paused:'+sid, 'bot_monitor_retry:'+sid
        flags = dict(engine.store.db.execute('SELECT name,value FROM control WHERE name IN (?,?)',
                                             (pause_key, retry_key)).fetchall())
        halted = bool(engine.store.halt_reason())
        if pause_key in flags and not halted:
            continue
        retrying = retry_key in flags
        attempts = 0
        runner = None
        pause = None
        attempt = ErrorAttempt(error_records, 'MONITOR', 'worker', __name__) if error_records else None
        if attempt and re.fullmatch(r'v2-[a-f0-9]{28}', sid):
            attempt.record['session_id'] = sid
        mutation_before=getattr(engine.x,'mutation_sequence',None)
        try:
            attempts = int(flags[retry_key]) if retrying else 0
            budget=None
            if timers:
                from agentrader.bot.cancel_timers import load
                deadlines=[]
                for tid in timers:
                    timer,body=load(engine.commands,tid)
                    deadlines.append(min(body['lease_until_ms'],timer['last_attempt_ms']+body['countdown_ms'])/1000-time.time()-1)
                    if 'heartbeat_ms' in body:
                        deadlines.append((timer['last_attempt_ms']+body['heartbeat_ms'])/1000-time.time())
                budget=max(0,min(deadlines))
            with request_budget(budget), use_attempt(attempt):
                # The three v2 runners synchronize inside their reconciliation turn.
                if session.get('engine') not in ('v2', 'grid-v2', 'neutral-v2'):
                    engine.x.sync_time()
                engine.owned_session(sid)
                runner = runner_for(engine.plans,engine.x,engine.limits,session)
                if session.get('engine') == 'v2' and session['status'] == 'OPENING' and not (retrying or halted):
                    runner.defer_initial_protection_read = True
                if session.get('engine')=='v2' and (session['status'] in ('PROTECTED','MANAGING_WITHOUT_STOP') or first_session==sid):
                    focused = not (retrying or halted) and (inventory=='managed' or inventory=='last' and index+1<len(sessions))
                    runner.management_scope = 'symbol' if focused else 'account'
                if (session.get('engine')=='v2' and len(sessions)>1 and mutation_before is not None
                        and not (retrying or halted) and time.monotonic()-turn_started < engine.limits.max_age_seconds):
                    runner.monitor_entries = filled_entries
                if halted and pause_key in flags and session.get('engine') in ('v2','grid-v2','neutral-v2'):
                    from agentrader.bot.halted_entries import manage_halted_risk
                    risk = manage_halted_risk(runner,session)
                    if risk:
                        engine.store.runtime_health(sid,dict(risk, service_stopped=True),time.time())
                        if (verified_at is not None and risk.get('state') == 'MANAGING'
                                and risk.get('status') in ('protected', 'without_stop')):
                            verified_at[sid] = time.monotonic()
                if pause_key in flags:
                    continue
                baseline = next(monitor_session(runner,sid,execute=False,iterations=1)) if retrying or terminal_read else None
                if baseline and (baseline['state'] in ('CLOSED', 'MARKET_DATA_DEFERRED') or baseline.get('service_stopped')):
                    report = baseline
                else:
                    recovering = engine.store.db.execute('SELECT 1 FROM control WHERE name=?',
                                                         ('terminal_recovery_halt:'+sid,)).fetchone()
                    with request_budget(12 if terminal_read and not recovering else None):
                        report = next(monitor_session(runner, sid, execute=not recovering, iterations=1))
            if report['state'] == 'MONITOR_BUDGET_DEFERRED':
                if remaining_budget(12)<=0:
                    resume = index
                from agentrader.shared.mutation_deadline import suspend_monitor_entries
                suspend_monitor_entries()
                if timers and remaining_budget(12)>0:
                    report['state'] = 'MONITOR_TIMER_DEFERRED'
            elif report['state'] == 'MARKET_DATA_DEFERRED' or (
                    report['state'] == 'PROTECTION_REQUIRED' and report.get('reconciliation_pending')):
                from agentrader.shared.mutation_deadline import suspend_monitor_entries
                suspend_monitor_entries()
            elif retrying:
                with engine.store.db:
                    engine.store.db.execute('DELETE FROM control WHERE name=?',(retry_key,))
        except (ValueError,ExchangeError,StopIteration) as exc:
            if attempt is not None:
                attempt.record_exception(exc, 'MONITOR_FAILED')
            from agentrader.bot.single_recovery import ProtectionEvidenceError
            from agentrader.shared.mutation_deadline import suspend_monitor_entries
            suspend_monitor_entries()
            if (isinstance(exc,PendingTradeHistory) and mutation_before is not None
                    and mutation_before==getattr(engine.x,'mutation_sequence',None)):
                # An acknowledged order is ahead of REST. Keep observing on
                # the normal cadence, including after an UNKNOWN composite
                # command. The next turn must prove ownership before acting.
                engine.store.runtime_health(sid,dict(state='MONITOR_TRADE_HISTORY_PENDING',
                    session_id=sid,service_stopped=False,automatic_resend=False),time.time())
                tick_timers(engine,timers)
                continue
            uncertain = uncertain_financial(engine.store)
            from agentrader.shared.errors import LocalRateLimit
            if (session.get('engine') == 'neutral-v2' and session.get('phase') == 'STOPPING'
                    and isinstance(exc, LocalRateLimit) and exc.delivery_status == 'NOT_SENT'
                    and mutation_before is not None and mutation_before == engine.x.mutation_sequence
                    and not uncertain):
                engine.store.runtime_health(sid,dict(state='MONITOR_BUDGET_DEFERRED',service_stopped=False),time.time())
                tick_timers(engine,timers)
                continue
            if ((isinstance(exc,RequestBudgetExpired) or remaining_budget(12)<=0 and isinstance(exc,ExchangeError)) and mutation_before is not None
                    and mutation_before==getattr(engine.x,'mutation_sequence',None) and not uncertain):
                if remaining_budget(12)<=0:
                    resume = index
                engine.store.runtime_health(sid,dict(state='MONITOR_TIMER_DEFERRED' if timers and remaining_budget(12)>0 else 'MONITOR_BUDGET_DEFERRED',service_stopped=False),time.time())
                tick_timers(engine,timers)
                continue
            diagnostic = ({'category':'EXCHANGE','code':exc.code if type(exc.code) is int else None,
                           'http_status':exc.http_status,'delivery_status':exc.delivery_status,
                           'retryable':exc.retryable}
                          if isinstance(exc,ExchangeError) else {'category':'VALIDATION'})
            if isinstance(exc, TradeHistoryCoverage):
                diagnostic = exc.diagnostic
            protection_failure = exc if isinstance(exc, ProtectionEvidenceError) else None
            if protection_failure is not None:
                diagnostic = {'category': 'PROTECTION_EVIDENCE'}
            mutation_attempted = (mutation_before is not None
                                  and mutation_before != getattr(engine.x,'mutation_sequence',None))
            recoverable = (isinstance(exc,ExchangeError) and exc.delivery_status=='READ_FAILED'
                           and exc.retryable and not uncertain and not mutation_attempted and attempts < 3)
            if recoverable:
                with engine.store.db:
                    engine.store.db.execute('INSERT OR REPLACE INTO control VALUES(?,?)',(retry_key,str(attempts+1)))
                report = dict(state='MONITOR_READ_RETRY',session_id=sid,service_stopped=False,automatic_resend=False,
                              diagnostic=diagnostic,read_attempt=attempts+1)
            else:
                reason = 'UNCERTAIN_MUTATION' if uncertain else 'READ_RETRIES_EXHAUSTED' if retrying else 'RECONCILIATION_REQUIRED'
                pause = dict(reason=reason,observed_at=time.time(),diagnostic=diagnostic)
                report = dict(state='SESSION_REVIEW_REQUIRED',session_id=sid,service_stopped=True,automatic_resend=False,
                              diagnostic=diagnostic)
                if runner is not None and session.get('account_ref'):
                    from agentrader.bot.close_status import unresolved_closes
                    try:
                        closing=unresolved_closes(engine.store,session,runner.account_ref,runner.service.owner,
                                                  failure=protection_failure)
                        if closing:report['close_status']=closing
                    except (ValueError,KeyError):
                        pass  # An invalid local scope is not evidence of a broker order.
        finally:
            if attempt is not None:
                attempt.emit()
        if report.get('service_stopped') is True and pause is None:
            with engine.store.db:
                engine.store.db.execute('INSERT OR IGNORE INTO control VALUES(?,?)',(pause_key,json.dumps({'reason':'SERVICE_STOPPED'})))
        # CLOSED already required a full inventory after the last cancellation.
        # Still reconcile the remaining symbols with fresh orders and positions.
        if inventory=='last' and first_session==sid and report['state']=='CLOSED':
            inventory = 'managed'
        if (verified_at is not None and report['state']=='MANAGING'
                and report.get('status') in ('protected','without_stop') and not report.get('service_stopped')):
            verified_at[sid] = time.monotonic()
        engine.store.runtime_health(sid,report,time.time(),pause=pause)
        tick_timers(engine,timers)
    if sessions:
        # Resume the unfinished tail. Rotate if the first session alone exhausted the turn.
        next_id = sessions[(resume or 1) % len(sessions)]['id']
        with engine.store.db:
            engine.store.db.execute("INSERT OR REPLACE INTO control VALUES('monitor_next_session',?)",(next_id,))
    return remaining_budget(12) > 0


@contextmanager
def worker_heartbeat(inbox, execute):
    stopped=threading.Event()
    def beat():
        while not stopped.wait(5):
            try:
                with closing(connect(inbox.settings.application_database)) as db,db:
                    db.execute("UPDATE app_bot_worker SET updated_at=? WHERE owner=? AND mode!='STOPPED'",
                               (time.time(),inbox.settings.owner))
            except (OSError,sqlite3.Error):
                return
    thread=threading.Thread(target=beat,name='bot-heartbeat',daemon=True)
    inbox.pulse(execute)
    thread.start()
    try:
        yield
    finally:
        stopped.set()
        thread.join()


def run_bot_worker(settings,*,execute=False,once=False,interval=1,sleep=time.sleep,factory=engine_for,emit=None,error_records=None):
    from .service import ApplicationService
    if not settings.bot_enabled or not settings.token:raise BotError('BOT_ENABLED_AND_WEB_TOKEN_REQUIRED')
    if type(interval)is not int or not 1<=interval<=10:raise BotError('INVALID_WORKER_INTERVAL')
    inbox=BotInbox(settings)
    path=settings.application_database.with_suffix(settings.application_database.suffix+'.bot-worker.lock')
    next_cleanup=0
    timers={}  # Only leases explicitly armed in THIS process; never reload on restart.
    with ExitStack() as worker:
        from agentrader.shared.locking import deployment_lock
        worker.enter_context(deployment_lock(settings.execution_database, financial=execute))
        worker.enter_context(execution_lock(path))
        if execute:
            worker.enter_context(execution_lock(execution_lock_path(settings.execution_database)))
            if review_required(settings.execution_database):
                raise BotError(REQUIRED)
            with execution_owner(settings.execution_database):
                pass
            with closing(sqlite3.connect(settings.execution_database.as_uri()+'?mode=rw',uri=True)) as db,db:
                if db.execute("SELECT 1 FROM sqlite_schema WHERE name='control'").fetchone():
                    db.execute("DELETE FROM control WHERE name='worker_readiness'")
        ApplicationService(settings).initialize()
        return _run_locked_worker(settings,inbox,execute,once,interval,sleep,factory,emit,timers,next_cleanup,error_records)


def active_job_budget(action, *, slack, ready, protecting, timers, timer_budget, single_review=False):
    # Share only unused monitor time. A confirmed SINGLE still needs both snapshots.
    if timers or timer_budget is not None:
        return min(3, timer_budget) if timer_budget is not None else 3
    if ready and not protecting and (single_review or action in (
            'SNAPSHOT', 'ANALYZE_PLAN', 'ANALYZE_PROTECTION', 'PREVIEW_PLAN', 'PREVIEW_PLAN_AUTHORIZATION')):
        return max(3, min(8, slack))
    return 3


def _idle_wait(engine, active, inbox, until, interval, sleep):
    """A changed stop only wakes reconciliation. Never act on a probe."""
    from agentrader.bot.single_evidence import has_timed_coverage, read_session_evidence
    from agentrader.bot.v2_preflight import read_many
    stops = {}
    for sid,_,status,_,_ in active:
        if status != 'PROTECTED':
            continue
        evidence = read_session_evidence(engine.store.db,sid)
        if not evidence or not has_timed_coverage(evidence[1]):
            sleep(interval)
            return
        proof = evidence[1]
        for cid in proof['coverage']['cids']:
            order = proof['orders'][cid]
            stops[cid] = (order['params']['symbol'],order['algo_id'],order['detail_ms'])
    requests = [('/fapi/v1/algoOrder',{'clientAlgoId':cid}) for cid in stops]
    tick = time.monotonic()
    while tick < until:
        tick = min(until, tick+interval)
        sleep(max(0,tick-time.monotonic()))
        left = until-time.monotonic()
        if left<=0 or inbox.queue_delayed(max_age=0):
            return
        try:
            with request_budget(min(interval,left)):
                rows = read_many(engine.x,requests)
        except (ExchangeError,OSError,ValueError):
            return
        for cid,row in zip(stops,rows,strict=True):
            if (not isinstance(row,dict) or row.get('clientAlgoId')!=cid or row.get('algoStatus')!='NEW'
                    or (row.get('symbol'),row.get('algoId'),row.get('updateTime'))!=stops[cid]):
                return
        if time.monotonic() >= tick+interval:
            return


def _run_locked_worker(settings,inbox,execute,once,interval,sleep,factory,emit,timers,next_cleanup,error_records):
    from .worker_readiness import WorkerReadiness
    readiness = WorkerReadiness()
    idle_job_budget = 12
    close_cursor = ''
    next_close_check = 0.0
    active_singles = set()
    next_inventory = 0.0
    idle_scan_cap = 10
    pending_completion = None
    worker_error = None

    def admit_job(engine, job, *, active, single_session):
        nonlocal next_monitor_at
        timer_budget = timer_job_admission(engine, timers, inbox, job)
        single_review = closing = False
        if not timers and job['action'] == 'CONFIRM':
            review = inbox.row(json.loads(job['payload'])['review_id'])
            if review['state'] == 'SUCCEEDED':
                if active and review['action'] == 'PREVIEW_COMMAND':
                    reviewed = json.loads(review['result'])
                    request = reviewed['data']['request']
                    if request['operation'] == 'CLOSE_POSITION':
                        target = request['parameters']['session_id']
                        if target == single_session:
                            return max(0, command_deadline(reviewed, engine.clock).remaining())
                        # With peers, share only the same verified monitor slack as a SINGLE entry.
                        single_review = closing = any(sid == target and kind == 'v2' for sid,kind,*_ in active)
                if review['action'] == 'PREVIEW_PLAN':
                    kind=json.loads(review['payload'])['draft']['kind']
                    if not active and kind in ('SINGLE','GRID','NEUTRAL'):
                        return SINGLE_CONFIRM_BUDGET
                    single_review = kind=='SINGLE' and (single_session is not None or all(
                        row[1:3]==('v2','PROTECTED') for row in active))
                if active and review['action']=='PREVIEW_CONTROL':
                    reviewed = json.loads(review['result'])
                    if (reviewed['payload']['kind']=='RESUME_MONITOR' and single_session
                            and reviewed['payload']['session_id']==single_session):
                        return min(45, max(0, command_deadline(reviewed, engine.clock).remaining()))
                    if reviewed['payload']['kind']=='STOP_GRID' and reviewed['payload']['close_position']:
                        return max(0, command_deadline(reviewed, engine.clock).remaining())
        if active or timers:
            # A submitted SINGLE goes straight to monitoring. On refusal shorten only the idle wait.
            deadline = started + 12 - interval
            if single_review:
                # Bound the age of the oldest verified position. No previous turn's
                # health can grant time to a skipped, partial or paused entry.
                deadline = min((verified_at.get(sid,started) if (not paused or closing and sid == target) and (
                    state=='FILLED' and status=='PROTECTED' or closing and status=='MANAGING_WITHOUT_STOP'
                    and state in ('FILLED','CANCELED','EXPIRED','EXPIRED_IN_MATCH')) else started
                    for sid,_,status,state,paused in active), default=started) + 12
                next_monitor_at = started + 12
            # A halt blocks entries. Only a reviewed exit with freshly monitored peers
            # may use the same bounded slack; it still rechecks the target before sending.
            exit_ready = (closing and 'ENTRY_HALTED' in readiness.reasons
                          and (set(readiness.reasons) == {'ENTRY_HALTED'} or (
                              set(readiness.reasons) == {'ENTRY_HALTED', 'SESSION_REVIEW_REQUIRED'}
                              and any(sid == target and paused for sid, *_, paused in active)))
                          and all(kind == 'v2' and sid in verified_at and (sid == target or not paused)
                                  for sid,kind,_,_,paused in active))
            return active_job_budget(job['action'], slack=deadline - time.monotonic(),
                                     ready=worker_error is None and (not readiness.reasons or exit_ready),
                                     protecting=protecting, timers=timers, timer_budget=timer_budget,
                                     single_review=single_review)
        return idle_job_budget

    def observe(engine, first_session=None):
        nonlocal close_cursor, next_close_check, next_inventory, active_singles
        started = time.monotonic()
        from agentrader.shared.mutation_deadline import monitor_entry_window
        window=readiness.deadline if readiness.account==engine.account_ref and not readiness.reasons else None
        with no_store_wait(engine.store):
            delayed=pending_completion is not None or inbox.queue_delayed()
            if delayed or window is not None and readiness.financial_blockers(engine,time.time()):
                window=None
            verified_at.clear()
            # Intermediate checks still read every managed symbol. No list is cached.
            inventory = 'account'
            if first_session or window is not None:
                inventory = 'last' if first_session or started >= next_inventory else 'managed'
            with monitor_entry_window(window):
                completed = monitor(engine,timers,error_records=error_records,first_session=first_session,
                                    verified_at=verified_at,inventory=inventory)
            if engine.store.db.in_transaction:
                engine.store.db.rollback()
            active = engine.store.db.execute("""
                SELECT s.session_id, json_extract(s.body,'$.engine'), json_extract(s.body,'$.status'), i.state, p.name
                FROM managed_sessions AS s
                LEFT JOIN intents AS i ON i.client_id=json_extract(s.body,'$.entry_id')
                LEFT JOIN control AS p ON p.name='bot_monitor_paused:'||s.session_id
                WHERE s.active=1
            """).fetchall()
            # A closed session can settle an earlier UNKNOWN before the next idle scan.
            current_singles = {sid for sid,kind,*_ in active if kind=='v2'}
            if active_singles - current_singles:
                next_close_check = 0
            active_singles = current_singles
            single_session = active[0][0] if len(active) == 1 and active[0][1] == 'v2' else None
            protection_states = {status for _,kind,status,state,paused in active
                                 if kind=='v2' and status in ('OPENING','PROTECTION_REQUIRED','CRITICAL_UNPROTECTED')
                                 and state in ('FILLED','PARTIALLY_FILLED') and not paused}
            # Monitor all peers first. Spend only slack from this turn, never
            # extend a protection window or compete with a due timer.
            now = time.monotonic()
            slack = min(remaining_budget(12), 12 - (now - started))
            if (completed and protection_states <= {'CRITICAL_UNPROTECTED'} and not timers
                    and not delayed and slack >= 3 and now >= next_close_check):
                next_close_check = now + idle_job_budget
                # A clean execution store may not have any reservations yet.
                if engine.store.db.execute("SELECT 1 FROM sqlite_schema WHERE name='risk_reservations'").fetchone():
                    command_id = engine.commands.pending_reduction(close_cursor, closed_only=bool(protection_states))
                    if command_id:
                        close_cursor = command_id
                        with request_budget(3):
                            engine.commands.reconcile(command_id)
            observed = readiness.observe(engine, completed, delayed=delayed, job_budget=idle_job_budget)
            if (inventory!='managed' and observed and readiness.reasons in ([], ['ENTRY_HALTED'])
                    and active and len(verified_at)==len(active)):
                next_inventory = started + min(idle_scan_cap, engine.limits.max_age_seconds)
            return active, single_session, bool(protection_states), None if observed else READINESS_STORAGE_UNAVAILABLE

    def publish(phase=None, error=None):
        # Shared application state is advisory and must not delay protection
        # while the API holds its database writer lock.
        with request_budget(.25), suppress(sqlite3.Error):
            if phase is not None:
                inbox.progress(phase)
            else:
                inbox.pulse(execute,error)

    def persist_completion():
        nonlocal pending_completion
        with request_budget(.25):
            result = pending_completion.persist(inbox)
        pending_completion = None
        return result

    def finish_job(completion):
        nonlocal pending_completion
        pending_completion = completion
        result = completion.result
        if execute and isinstance(result, dict) and result.get('state') == 'APPLIED':
            if result.get('request', {}).get('operation') == 'SET_CANCEL_TIMER':
                # Arm from the domain outcome even if publishing it fails.
                timer_id = result.get('result', {}).get('timer_id')
                if timer_id:
                    timers[timer_id] = result['digest']
        return persist_completion()

    with worker_heartbeat(inbox,execute):
        inbox.recover()
        try:
            while True:
                result=None
                idle_until = None
                waited = False
                next_monitor_at = None
                verified_at = {}
                monitor_seconds, store_seconds = 0, None
                retrying_completion = pending_completion is not None
                publish(error=worker_error)
                # This slot belongs to the current owner. Never reclaim its job.
                # A restart without the receipt uses the existing inbox recovery.
                if retrying_completion:
                    try:
                        result = persist_completion()
                    except (sqlite3.Error, OSError):
                        pass
                phase = 'MONITOR'
                try:
                    with ExitStack() as turn:
                        with request_budget(45 if execute and not timers else 12 if execute else None):
                            if execute and review_required(settings.execution_database):
                                raise BotError(REQUIRED)
                            phase_factory, store_seconds = turn.enter_context(turn_engine_factory(settings, factory, execute))
                            active = False
                            single_session = None
                            protecting = False
                            worker_error = None
                            if execute:
                                publish('MONITORING')
                                started = time.monotonic()
                                with phase_factory(settings) as engine:
                                    sequence = getattr(engine.x, 'mutation_sequence', None)
                                    active, single_session, protecting, worker_error = observe(engine)
                                    # An entry halt alone does not invalidate a verified idle scan.
                                    # Keep the next scan account-wide and never grant entry authority.
                                    if (active and not once and not timers and not worker_error
                                            and readiness.reasons in ([], ['ENTRY_HALTED'])
                                            and sequence is not None and sequence == engine.x.mutation_sequence
                                            and all(kind=='v2' and sid in verified_at and not paused
                                                    and state in ('FILLED','CANCELED','EXPIRED','EXPIRED_IN_MATCH')
                                                    for sid,kind,_,state,paused in active)
                                            and all(len(s['plan']['targets']) <= 1 and not s['plan']['management'].get('trailing')
                                                    for s in engine.store.sessions())):
                                        idle_until = min(next_inventory, started + 5 * len(active))
                                monitor_seconds = time.monotonic() - started
                                # Keep the previous proof out of the API readiness
                                # view even while safe jobs are allowed to run.
                                publish(error=worker_error)
                        phase = 'JOB'
                        queue_budget = (3 if timers or active else SINGLE_CONFIRM_BUDGET) if execute else None
                        if not retrying_completion:
                            with request_budget(queue_budget):
                                inbox.progress('JOB')
                            result = process_bot_once(
                                inbox, execute=execute, factory=phase_factory,
                                checkpoint=(lambda _: check_read_budget()) if execute else None,
                                readiness=readiness if execute else None,
                                admission=(lambda engine,job: admit_job(engine,job,active=active,single_session=single_session)) if execute else None,
                                finalize=finish_job, error_records=error_records,
                                defer_background_reads=protecting, queue_budget=queue_budget)
                        outcome = (result or {}).get('result') or {}
                        entry_submitted = outcome.get('state') in ('ENTRY_SUBMITTED','NEUTRAL_OPENING')
                        close_pending = ((result or {}).get('action')=='CONFIRM' and outcome.get('state')=='UNKNOWN'
                                         and (outcome.get('request') or {}).get('operation')=='CLOSE_POSITION')
                        if close_pending:
                            next_close_check = 0
                        if execute and (entry_submitted or close_pending or once and result is not None):
                            phase = 'MONITOR'
                            # Give a new MARKET fill the next monitor window without the idle sleep.
                            with request_budget(12 if timers else 45):
                                publish('MONITORING')
                                with phase_factory(settings) as engine:
                                    first = (outcome['request']['parameters']['session_id'] if close_pending
                                             else outcome.get('session_id') if entry_submitted else None)
                                    _, _, _, worker_error = observe(engine, first)
                                    next_monitor_at = None
                        publish('IDLE')
                        if idle_until and result is None and not worker_error and not retrying_completion and not timers:
                            phase = 'MONITOR'
                            with phase_factory(settings) as engine:
                                _idle_wait(engine,active,inbox,idle_until,interval,sleep)
                            waited = True
                except ExecutionBusy:
                    worker_error = 'EXECUTION_BUSY'
                    readiness.invalidate(worker_error)
                except BotError as exc:
                    worker_error = exc.code
                    readiness.invalidate(worker_error)
                except (sqlite3.Error,OSError):
                    worker_error = 'BOT_STORAGE_UNAVAILABLE' if phase == 'JOB' else 'BOT_MONITOR_UNAVAILABLE'
                    readiness.invalidate(worker_error)
                except (ValueError,AttributeError,ExchangeError):
                    worker_error = 'BOT_JOB_UNAVAILABLE' if phase == 'JOB' else 'BOT_MONITOR_UNAVAILABLE'
                    readiness.invalidate(worker_error)
                if pending_completion is not None and worker_error is None:
                    worker_error = 'BOT_STORAGE_UNAVAILABLE'
                publish(error=worker_error)
                if result and emit:
                    timing = result.get('timing')
                    if timing:
                        result_for_emit = result | {'timing': timing | {
                            'monitor_before_seconds': monitor_seconds,
                            'execution_store_open_seconds': store_seconds}}
                    else:
                        result_for_emit = result
                    emit(result_for_emit)
                if once:return result
                if time.monotonic()>=next_cleanup:
                    with request_budget(.25), suppress(sqlite3.Error):
                        removed = inbox.prune_readings(batch_size=200)
                        next_cleanup = time.monotonic() + (60 if removed == 200 else 3600)
                if not waited:
                    sleep(interval if next_monitor_at is None else min(interval, max(0, next_monitor_at-time.monotonic())))
        finally:
            publish('STOPPED')
            with request_budget(.25), suppress(sqlite3.Error), closing(connect_inbox(settings.application_database)) as db,db:
                db.execute("UPDATE app_bot_worker SET mode='STOPPED',updated_at=? WHERE owner=?",(time.time(),settings.owner))
