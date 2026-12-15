"""Independent demo recovery supervisor. Never opens a plan or repeats an entry.

The foreground executor owns the execution store lock for its whole lifetime. This process
pulses a separate lease while waiting, then recovers only after that OS lock is
released. Exchange capabilities are restricted to recorded protection/reduction
and cancellation. Default mode performs observations only.
"""
from contextlib import closing
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import secrets
import sqlite3
import time

from agentrader.chart.chart_bindings import binding_hash
from agentrader.shared.exchange import DemoExchange, allowed_requests
from agentrader.shared.locking import deployment_lock, execution_lock, execution_lock_path, ExecutionBusy, managed_deployment
from agentrader.shared.mutation_deadline import MutationDeadlineExpired
from agentrader.shared.restore_fence import check_dispatch, review_required
from agentrader.shared.execution_owner import execution_owner
from agentrader.shared.transport import request_budget,remaining_budget,RequestBudgetExpired
from agentrader.bot.single_recovery import ProtectionBudgetDeferred
from agentrader.bot.risk import number

MAX_LEASE_AGE = 5


def paths(database):
    database=Path(database).resolve()
    return database,Path(str(database)+'.guardian.lock'),Path(str(database)+'.guardian.json')


def process_token(pid):
    """Live process creation identity; a stale/reused PID is not a guardian."""
    if type(pid) is not int or pid<=0:return None
    if os.name=='nt':
        import ctypes
        from ctypes import wintypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD];kernel.WaitForSingleObject.restype=wintypes.DWORD
        kernel.GetProcessTimes.argtypes=[wintypes.HANDLE]+[ctypes.POINTER(wintypes.FILETIME)]*4;kernel.GetProcessTimes.restype=wintypes.BOOL
        kernel.CloseHandle.argtypes=[wintypes.HANDLE];kernel.CloseHandle.restype=wintypes.BOOL
        handle=kernel.OpenProcess(0x100000|0x1000,False,pid)
        if not handle:return None
        try:
            if kernel.WaitForSingleObject(handle,0)!=0x102:return None
            values=[wintypes.FILETIME() for _ in range(4)]
            if not kernel.GetProcessTimes(handle,*(ctypes.byref(v) for v in values)):return None
            return 'windows:'+str((values[0].dwHighDateTime<<32)|values[0].dwLowDateTime)
        finally:kernel.CloseHandle(handle)
    try:
        os.kill(pid,0)
        stat=Path(f'/proc/{pid}/stat')
        return 'posix:'+stat.read_text().rsplit(')',1)[1].split()[19] if stat.exists() else 'pid:'+str(pid)
    except (OSError,ValueError,IndexError):return None


def account_ref(exchange):
    if not exchange.config.api_key:raise ValueError('DEMO_ACCOUNT_IDENTITY_REQUIRED')
    return hashlib.sha256(exchange.config.api_key.encode()).hexdigest()


def profile_hash(limits):return binding_hash(limits.profile_values())


def lease_signature(body,exchange):
    secret=exchange.config.api_secret
    if not secret:raise ValueError('DEMO_CREDENTIALS_REQUIRED')
    payload=json.dumps({k:v for k,v in body.items() if k!='signature'},sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    return hmac.new(secret.encode(),('agentrader-demo-recovery-lease-v1:'+payload).encode(),hashlib.sha256).hexdigest()


def replace_lease(source,target):
    # Windows readers may briefly deny FILE_SHARE_DELETE. Never truncate an
    # in-use lease or publish partial JSON; retry the atomic rename, bounded <1s.
    for attempt in range(8):
        try:os.replace(source,target);return
        except PermissionError:
            if attempt==7:raise
            time.sleep(.01*2**min(attempt,4))


def read_lease(database):
    try:
        raw=paths(database)[2].read_bytes()
        if len(raw)>8192:return None
        result=json.loads(raw)
        return result if isinstance(result,dict) else None
    except (OSError,ValueError):return None


def lock_held(path):
    try:
        with execution_lock(path):return False
    except ExecutionBusy:return True


def require_guardian(database,owner,exchange,limits,*,clock=time.time,pid=os.getpid):
    """Live independent OS lease, same DB/account/owner/risk and executor lock."""
    try:
        db,lock,_=paths(database);lease=read_lease(db)
        runtime_lock = execution_lock_path(db)
        if (not lease or lease['schema']!='demo-recovery-guardian/1' or lease['state']!='ARMED'
                or lease['execute_demo'] is not True or type(lease['pid']) is not int or lease['pid']<=0
                or lease['pid']==pid() or not isinstance(lease['instance'],str) or len(lease['instance'])!=32
                or not lease['process_token'] or lease['process_token']!=process_token(lease['pid'])
                or lease['database']!=str(db) or lease['runtime_lock']!=str(Path(runtime_lock).resolve())
                or lease['owner']!=owner or lease['account_ref']!=account_ref(exchange)
                or not hmac.compare_digest(lease['signature'],lease_signature(lease,exchange))
                or lease['risk_profile_hash']!=profile_hash(limits)
                or not math.isfinite(lease['observed_at']) or not 0<=clock()-lease['observed_at']<=MAX_LEASE_AGE
                or not lock_held(lock)):
            raise ValueError()
        return lease['instance']
    except (ValueError,OSError,KeyError,TypeError):
        raise ValueError('INDEPENDENT_DEMO_GUARDIAN_REQUIRED') from None


def status(database,*,clock=time.time):
    if review_required(database):
        return dict(state='RESTORE_RECONCILIATION_REQUIRED',entry_ready=False)
    lease=read_lease(database)
    if not lease:return dict(state='NOT_RUNNING',entry_ready=False)
    try:
        age=clock()-lease['observed_at']
        alive=math.isfinite(age) and 0<=age<=MAX_LEASE_AGE and lease['process_token'] is not None and lease['process_token']==process_token(lease['pid']) and lock_held(paths(database)[1])
        state='STOPPED' if lease['state']=='STOPPED' else lease['state'] if alive else 'STALE'
        return dict(state=state,entry_ready=bool(alive and lease['state']=='ARMED' and lease['execute_demo'] is True),
                    execute_demo=lease['execute_demo'],pid=lease['pid'],observed_at=lease['observed_at'],mode='RECOVERY_ONLY')
    except (OSError,ValueError,KeyError,TypeError):return dict(state='INVALID',entry_ready=False)


def guardian_required(database, plan):
    source = plan.get('analysis_ref', '')
    strategy = plan.get('execution', {}).get('strategy')
    return (source.startswith('shadow-event:') and strategy in (None, 'SINGLE')) or (
        managed_deployment(database) and source.startswith('web-terminal:')
        and (plan.get('environment'), plan.get('exchange'), plan.get('product')) == ('demo', 'binance', 'USD-M')
        and strategy in ('SINGLE', 'GRID')
    )


class GuardianDeadline:
    """Use the existing mutation deadline checks through the first network write."""

    def __init__(self, deadline, check_guardian):
        self.deadline = deadline
        self.check_guardian = check_guardian

    def check(self):
        self.deadline.check()
        try:
            self.check_guardian()
        except ValueError:
            error = MutationDeadlineExpired()
            error.code = 'INDEPENDENT_DEMO_GUARDIAN_REQUIRED'
            raise error from None


def supported_session(database, session):
    plan = session.get('plan', {})
    expected = 'grid-v2' if plan.get('execution', {}).get('strategy') == 'GRID' else 'v2'
    return session.get('engine') == expected and guardian_required(database, plan)


class RecoveryExchange:
    """Every mutation must match an existing session and durable V2 intent."""
    def __init__(self,exchange,store,session_id,execute):
        self._exchange,self.store,self.session_id,self.execute=exchange,store,session_id,execute
        self.config=exchange.config

    @property
    def offset_ms(self):return getattr(self._exchange,'offset_ms',0)

    @property
    def supports_trade_cursor(self):return getattr(self._exchange,'supports_trade_cursor',False)

    @property
    def mutation_sequence(self):return getattr(self._exchange,'mutation_sequence',None)

    def sync_time(self):return self._exchange.sync_time()
    def get(self,path,params=None):return self.request('GET',path,params)

    def grid_child(self, session, params, protections):
        from agentrader.bot.single_recovery import bind_protection

        found = self.get('/fapi/v1/order', params)
        if (found.get('clientOrderId') != params['origClientOrderId'] or found.get('symbol') != session['symbol']
                or type(found.get('orderId')) is not int or found['orderId'] <= 0):
            return False
        for proposal in protections:
            expected = proposal['params']
            cid = expected['clientAlgoId']
            intent = self.store.intent(cid)
            if not intent or not intent['response']:
                continue
            saved = json.loads(intent['response'])
            if not saved.get('algoId'):
                continue
            row = self.get('/fapi/v1/algoOrder', {'clientAlgoId': cid})
            parent = bind_protection(row, expected, saved, source='DETAIL')
            if (parent.get('actualOrderId') == found['orderId']
                    and all(found.get(key) == expected[key] for key in ('side', 'positionSide'))):
                return True
        return False

    def request(self,method,path,params=None):
        if remaining_budget(12)<=0:
            raise RequestBudgetExpired(method)
        if (method,path) not in allowed_requests():raise ValueError('RECOVERY_ENDPOINT_DENIED')
        if method=='GET':return self._exchange.get(path,params)
        if not self.execute:raise ValueError('RECOVERY_OBSERVATION_ONLY')
        sessions=[s for s in self.store.sessions() if s['id']==self.session_id]
        if len(sessions)!=1:raise ValueError('RECOVERY_SESSION_REQUIRED')
        s=sessions[0];plan=s['plan'];p=dict(params or {})
        check_dispatch(self.store.path, method, path, p, self.store.db)
        if not supported_session(self.store.path, s) or s['account_ref'] != account_ref(self._exchange):
            raise ValueError('RECOVERY_SCOPE_MISMATCH')
        grid = s['engine'] == 'grid-v2'
        grid_orders = [row['proposal'] for row in s.get('orders', ())] if grid else []
        grid_closes = [row['proposal'] for row in s.get('orders', ()) if row['kind'] == 'CLOSE'] if grid else []
        repairs = [row['proposal'] for row in s.get('stop_transitions', ()) if grid or row.get('restore_nonce')]
        protections = s['protections'] + repairs
        closes = s.get('exits', []) + grid_closes
        if s.get('sl_repair'):
            protections = protections + [s['sl_repair']]
        maximum = (sum(number(slot['quantity']) for slot in s['compiled']['slots'])
                   if grid else number(s['prepared']['quantity']))
        if method=='DELETE':
            normal={s['entry_id']}|{v['params']['newClientOrderId'] for v in closes + grid_orders}
            algos={v['params']['clientAlgoId'] for v in protections}
            permitted=(path=='/fapi/v1/order' and set(p)=={'symbol','origClientOrderId'} and p['symbol']==s['symbol'] and p['origClientOrderId'] in normal
                       or path=='/fapi/v1/algoOrder' and set(p)=={'clientAlgoId'} and p['clientAlgoId'] in algos)
            if path=='/fapi/v1/order' and set(p)=={'symbol','orderId'} and p['symbol']==s['symbol']:
                saved = self.store.intent(s['entry_id'])
                permitted = bool(saved and saved['response'] and json.loads(saved['response']).get('orderId')==p['orderId'])
            if grid and path == '/fapi/v1/batchOrders' and set(p) == {'symbol', 'origClientOrderIdList'} and p['symbol'] == s['symbol']:
                ids = json.loads(p['origClientOrderIdList'])
                permitted = (type(ids) is list and 1 <= len(ids) <= 10 and all(type(cid) is str and cid in normal for cid in ids)
                             and len(set(ids)) == len(ids))
            if (not permitted and grid and s.get('phase') == 'STOPPING' and path == '/fapi/v1/order'
                    and set(p) == {'symbol', 'origClientOrderId'} and p['symbol'] == s['symbol']):
                permitted = self.grid_child(s, p, protections)
        elif method=='POST':
            permitted=any(v['path']==path and v['params']==p for v in protections + closes)
            side='SELL' if plan['direction']=='LONG' else 'BUY'
            ps='BOTH' if plan['position_mode']=='one-way' else plan['direction']
            permitted=permitted and p.get('symbol')==s['symbol'] and p.get('side')==side and p.get('positionSide')==ps
            if path=='/fapi/v1/order':
                permitted=permitted and p.get('type')=='MARKET' and 0<number(p.get('quantity','0'))<=maximum
                if ps=='BOTH':permitted=permitted and p.get('reduceOnly')=='true'
            elif path=='/fapi/v1/algoOrder':
                close_all = p.get('type') in ('STOP_MARKET','TAKE_PROFIT_MARKET') and p.get('closePosition')=='true'
                quantity_stop = (any(v['path']==path and v['params']==p for v in repairs) and
                                 p.get('type')=='STOP_MARKET' and
                                 0<number(p.get('quantity',0))<=maximum and
                                 (ps!='BOTH' or p.get('reduceOnly')=='true'))
                permitted=permitted and (close_all or quantity_stop)
            else:permitted=False
            cid=p.get('newClientOrderId',p.get('clientAlgoId'));intent=self.store.intent(cid)
            permitted=permitted and bool(intent and intent['state']=='SUBMITTING' and intent['path']==path and json.loads(intent['params'])==p)
        else:permitted=False
        if not permitted:raise ValueError('RECOVERY_NEW_ENTRY_OR_SETTINGS_DENIED')
        if not grid:
            from agentrader.bot.single_action import guardian_dispatch
            guardian_dispatch(self.store, account_ref(self._exchange), method, path, p)
        return self._exchange.request(method,path,p)


def orphan_blocker(database, db):
    # A claim without a session could not have reached POST. Keep its authority and reserve for review.
    orphans = db.execute("SELECT body FROM plan_versions p WHERE state IN ('EXECUTING','MANAGING','NEEDS_REVIEW') AND NOT EXISTS (SELECT 1 FROM managed_sessions m WHERE m.session_id=p.session_id)")
    if any(guardian_required(database, json.loads(body)) for (body,) in orphans):
        return 'ORPHAN_PLAN_REVIEW_REQUIRED', 'Guardian: oturum kaydı eksik; giriş ve rezerv uzlaştırılmalı.'
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='risk_reservations'").fetchone():
        if db.execute("SELECT 1 FROM risk_reservations r WHERE state!='RELEASED' AND NOT EXISTS (SELECT 1 FROM managed_sessions m WHERE m.session_id=r.reservation_id) LIMIT 1").fetchone():
            return 'ORPHAN_RESERVATION_REVIEW_REQUIRED', 'Guardian: kullanılmamış rezerv uzlaştırılmalı; otomatik serbest bırakılmaz.'
    return None


@request_budget(12)
def recover_once(store,owner,exchange,limits,*,execute=False,runner_factory=None):
    """Caller owns the execution store lock. Read-only reconciliation precedes every mutation."""
    from agentrader.bot.plans import PlanService
    from agentrader.bot.account_runtime import runner_for
    from agentrader.bot.single_runner import SingleRunner
    service=PlanService(store,owner)
    selected=[s for s in store.sessions() if supported_session(store.path, s)]
    foreign=[s for s in store.sessions() if s not in selected]
    if foreign:
        return dict(state='UNSUPPORTED_ACTIVE_SESSION',sessions=[],entry_ready=False)
    orphan = orphan_blocker(store.path, store.db)
    if orphan:
        state, reason = orphan
        if execute:
            pause_entries(store, reason)
        return dict(state=state,sessions=[],entry_ready=False)
    if not selected:
        if review_required(store.path, store.db):
            return dict(state='RESTORE_RECONCILIATION_REQUIRED',sessions=[],entry_ready=False)
        return dict(state='IDLE',sessions=[],entry_ready=True)
    rows=[]
    selected.sort(key=lambda s:s['id'])
    cursor=store.db.execute("SELECT value FROM control WHERE name='guardian_next_session'").fetchone()
    if cursor:
        start=next((i for i,s in enumerate(selected) if s['id']>=cursor[0]),0)
        selected=selected[start:]+selected[:start]
    if execute:
        with store.db:
            store.db.execute("INSERT OR REPLACE INTO control VALUES('guardian_next_session',?)",(selected[1%len(selected)]['id'],))
    for s in selected:
        if remaining_budget(12)<=0:
            rows.append(dict(session_id=s['id'],state='MONITOR_BUDGET_DEFERRED',executed=False))
            continue
        try:
            if s['account_ref']!=account_ref(exchange):raise ValueError('RECOVERY_ACCOUNT_MISMATCH')
            wrapped=RecoveryExchange(exchange,store,s['id'],execute)
            runner = runner_factory(service, wrapped, limits) if runner_factory else runner_for(service, wrapped, limits, s)
            if execute:
                pause_entries(store, 'Guardian devraldı; yeni girişler kapalı, mevcut pozisyon korunuyor.')
                service.cancel(s['plan_ref']['plan_id'],s['plan_ref']['version'],owner)
            if execute and type(runner) is SingleRunner and not review_required(store.path, store.db):
                # SINGLE reconciles inside manage before each guarded action.
                # RecoveryExchange still limits dispatch to this session's risk reduction.
                result = runner.manage(s['id'], execute=True)
                executed = result.get('executed', False)
            else:
                barrier = runner.manage(s['id'], execute=False)
                active = any(v['id'] == s['id'] for v in store.sessions())
                watch_only = barrier['state'] in ('CRITICAL_UNPROTECTED', 'MARKET_DATA_DEFERRED', 'MONITOR_BUDGET_DEFERRED')
                executed = execute and active and not watch_only
                result = runner.manage(s['id'], execute=True) if executed else barrier
            store.runtime_health(s['id'],result,time.time())
            rows.append(dict(session_id=s['id'], state=result['state'], executed=executed))
        except ProtectionBudgetDeferred:
            report = dict(session_id=s['id'], state='MONITOR_BUDGET_DEFERRED',
                          executed=False, delivery_status='NOT_SENT', automatic_resend=False)
            store.runtime_health(s['id'],report,time.time())
            rows.append(report)
        except Exception:
            # Never export signed URLs, credentials or raw account payloads.
            if execute:
                pause_entries(store, 'Guardian doğrulaması eksik; yeni giriş kapalı, yerel inceleme gerekiyor.')
            rows.append(dict(session_id=s['id'],state='NEEDS_REVIEW',error_code='RECOVERY_RECONCILIATION_REQUIRED',executed=False))
    return dict(state='NEEDS_REVIEW' if any(v['state'] in ('NEEDS_REVIEW', 'CRITICAL_UNPROTECTED') for v in rows)
                else 'RECOVERING',sessions=rows,entry_ready=False)


def pause_entries(store, reason):
    with store.db:
        store.db.execute("INSERT INTO control VALUES ('halt',?) ON CONFLICT(name) DO NOTHING", (reason,))


def standby_ready(database, owner, exchange):
    if isinstance(exchange, DemoExchange):
        with execution_owner(database, read_only=True):
            pass
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=0)) as db:
        db.execute('BEGIN')
        if review_required(database, db) or orphan_blocker(database, db):
            return False
        configured = db.execute("SELECT value FROM control WHERE name='plan_owner'").fetchone()
        if configured and configured[0] != owner:
            return False
        sessions = (json.loads(body) for (body,) in db.execute('SELECT body FROM managed_sessions WHERE active=1'))
        account = account_ref(exchange)
        return all(supported_session(database, session) and session['account_ref'] == account for session in sessions)


def run_guardian(database,owner,exchange_factory,limits,*,execute=False,interval=1,iterations=0,
                 clock=time.time,sleep=time.sleep,emit=None):
    """Separate process only. No financial activity until execute=True is explicit."""
    if type(interval) is not int or not 1<=interval<=2 or type(iterations) is not int or iterations<0:
        raise ValueError('Guardian interval 1–2 ve iterations >=0 olmalı.')
    database,guardian_lock,lease_path=paths(database)
    runtime_lock = execution_lock_path(database)
    with deployment_lock(database, financial=execute), execution_lock(guardian_lock):
        exchange=exchange_factory();identity=account_ref(exchange)
        if isinstance(exchange, DemoExchange) and exchange.database != database:
            raise ValueError('RECOVERY_EXECUTION_DATABASE_MISMATCH')
        lease=dict(schema='demo-recovery-guardian/1',instance=secrets.token_hex(16),pid=os.getpid(),owner=owner,
                   process_token=process_token(os.getpid()),
                   database=str(database),runtime_lock=str(Path(runtime_lock).resolve()),account_ref=identity,
                   risk_profile_hash=profile_hash(limits),execute_demo=execute)
        published_state = None

        def pulse(state):
            nonlocal published_state
            body={**lease,'state':state,'observed_at':clock()};tmp=Path(str(lease_path)+'.'+lease['instance']+'.tmp')
            body['signature']=lease_signature(body,exchange)
            try:
                with tmp.open('w',encoding='utf-8') as stream:
                    json.dump(body,stream,sort_keys=True);stream.flush();os.fsync(stream.fileno())
                replace_lease(tmp,lease_path)
            finally:
                if tmp.exists():tmp.unlink()
            if state != published_state:
                previous = published_state
                published_state = state
                if emit:
                    emit(dict(event='guardian_state_transition', previous_state=previous, state=state,
                              observed_at=body['observed_at']))

        turn=0
        try:
            if lease['process_token'] is None:raise ValueError('RECOVERY_PROCESS_IDENTITY_UNAVAILABLE')
            pulse('STARTING')
            exchange.sync_time()
            if exchange.get('/fapi/v1/accountConfig').get('canTrade') is not True:
                raise ValueError('DEMO_RECOVERY_ACCOUNT_NOT_READY')
            while iterations==0 or turn<iterations:
                try:
                    with request_budget(12),execution_lock(runtime_lock):
                        if execute and isinstance(exchange, DemoExchange):
                            with execution_owner(database):
                                pass
                        from agentrader.shared.state import StateStore
                        store=StateStore(database)
                        try:
                            pulse('RECOVERING' if execute else 'OBSERVING')
                            store.db.execute('PRAGMA busy_timeout=0')
                            result=recover_once(store,owner,exchange,limits,execute=execute)
                        finally:store.close()
                        pulse(('ARMED' if execute else 'OBSERVING') if result['state']=='IDLE' else result['state'])
                        if emit:emit(result)
                except ExecutionBusy:
                    if execute:
                        try:
                            ready = standby_ready(database, owner, exchange)
                        except (ValueError, OSError, sqlite3.Error, KeyError, TypeError):
                            ready = False
                        pulse('ARMED' if ready else 'STANDBY_BLOCKED')
                    else:
                        pulse('OBSERVING')
                turn+=1
                if iterations and turn>=iterations:break
                sleep(interval)
        finally:pulse('STOPPED')
