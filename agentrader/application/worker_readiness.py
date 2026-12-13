"""Worker-owned evidence for admission. Shared queue observations can only block."""
import json
import sqlite3
import time

from agentrader.shared.errors import ExchangeError
from agentrader.shared.monitor_health import monitor_health
from agentrader.shared.mutation_deadline import MutationDeadline
from agentrader.shared.restore_fence import review_required
from agentrader.bot.uncertainty import uncertain_financial
from agentrader.bot.recovery_guardian import guardian_required
from .bot_inbox import BotError, READINESS_STORAGE_UNAVAILABLE


class WorkerReadiness:
    def __init__(self):
        self.account_until = 0
        self.account = None
        self.deadline = None
        self.reasons = ['WORKER_STARTING']

    def invalidate(self, reason):
        self.account_until = 0
        self.account = None
        self.deadline = None
        self.reasons = [reason]

    def financial_blockers(self, engine, now):
        store = engine.store
        reasons = []
        if review_required(store.path, store.db):
            reasons.append('RESTORE_RECONCILIATION_REQUIRED')
        if uncertain_financial(store):
            reasons.append('FINANCIAL_DELIVERY_UNCERTAIN')
        if store.halt_reason():
            reasons.append('ENTRY_HALTED')
        for session in store.sessions():
            row = store.db.execute('SELECT value FROM control WHERE name=?', ('runtime_health:'+session['id'],)).fetchone()
            report = json.loads(row[0]) if row else None
            if not report or monitor_health(report, now) != 'FRESH':
                reasons.append(report['state'] if report else 'SESSION_NOT_OBSERVED')
            if guardian_required(store.path, session.get('plan', {})):
                from agentrader.bot.recovery_guardian import require_guardian
                try:
                    require_guardian(store.path, engine.settings.owner, engine.x, engine.limits)
                except ValueError:
                    reasons.append('INDEPENDENT_DEMO_GUARDIAN_REQUIRED')
        return reasons

    def observe(self, engine, completed, *, delayed=False, job_budget=0):
        store=engine.store
        now=time.time()
        reasons=self.financial_blockers(engine,now)
        if delayed:
            reasons.append('WORKER_QUEUE_DELAYED')
        if completed is not True:
            reasons.append('MONITOR_BUDGET_EXHAUSTED')
        account, account_until = self.account, self.account_until
        # A ready turn must leave time for the job's bounded preflight.
        if not reasons and (account != engine.account_ref or account_until-time.monotonic() <= job_budget):
            try:
                from agentrader.shared.exchange import sync_for_reads
                sync_for_reads(engine.x)
                if engine.x.get('/fapi/v1/accountConfig').get('canTrade') is not True:
                    raise ValueError('ACCOUNT_NOT_READY')
                account = engine.account_ref
                account_until = time.monotonic()+30
            except (ExchangeError, OSError, ValueError, AttributeError):
                reasons.append('BROKER_ACCOUNT_UNVERIFIED')
        if reasons:
            account_until = 0
        reasons = list(dict.fromkeys(reasons))
        now = time.time()
        ttl = max(0, min(30, account_until-time.monotonic()))
        deadline = MutationDeadline(now+ttl)
        evidence = dict(observed_at=now, expires_at=now+ttl, reasons=reasons)
        try:
            with store.db:
                store.db.execute("INSERT OR REPLACE INTO control VALUES('worker_readiness',?)",(json.dumps(evidence),))
        except sqlite3.Error:
            self.invalidate(READINESS_STORAGE_UNAVAILABLE)
            return False
        self.account, self.account_until = account, account_until
        self.reasons, self.deadline = reasons, deadline
        return True

    def admit(self, engine, review, created_at, inbox, *, job_budget=0):
        if review.get('kind') == 'CONTROL':
            return
        if review.get('kind') == 'COMMAND':
            _, command = engine.commands._row(review['payload']['command_id'])
            if command['request']['operation'] in (
                'REDUCE_POSITION','CLOSE_POSITION','CREATE_NATIVE_TRAILING','DISABLE_CANCEL_TIMER',
                'REFRESH_CANCEL_TIMER','CANCEL_SELECTED_ORDERS','BATCH_CANCEL_ORDERS'):
                return
        if self.reasons or self.account != engine.account_ref or not self.deadline or self.deadline.remaining() <= 0:
            raise BotError(self.reasons[0] if self.reasons else 'WORKER_EVIDENCE_STALE',409)
        if time.time()-created_at > 30 or inbox.queue_delayed():
            raise BotError('WORKER_QUEUE_DELAYED',409)
        blockers=self.financial_blockers(engine,time.time())
        if blockers:
            raise BotError(blockers[0],409)
        if review.get('kind')=='PLAN' and review.get('payload',{}).get('plan_id'):
            payload=review['payload']
            plan=engine.plans.show(payload['plan_id'],payload['version'])['plan']
            if guardian_required(engine.store.path, plan):
                from agentrader.bot.recovery_guardian import require_guardian
                try:
                    require_guardian(engine.store.path,engine.settings.owner,engine.x,engine.limits)
                except ValueError:
                    raise BotError('INDEPENDENT_DEMO_GUARDIAN_REQUIRED',409) from None
        if job_budget and self.deadline.remaining() <= job_budget:
            # The current turn's monitor already passed. Renew only the broker
            # proof for this confirmation, using the normal evidence checks.
            if not self.observe(engine, True, delayed=inbox.queue_delayed(), job_budget=job_budget):
                raise BotError(READINESS_STORAGE_UNAVAILABLE,409)
            if self.reasons or self.deadline.remaining() <= 0:
                raise BotError(self.reasons[0] if self.reasons else 'WORKER_EVIDENCE_STALE',409)
        return self.deadline
