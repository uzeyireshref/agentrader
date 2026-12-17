"""Authenticated terminal inbox. HTTP never owns exchange credentials or a writer."""
import hashlib
import json
import re
import time
from contextlib import closing

from agentrader.migrations import connect as application_connect
from agentrader.shared.transport import remaining_budget


def connect(path):
    db = application_connect(path)
    db.execute(f"PRAGMA busy_timeout={int(1000 * remaining_budget(10))}")
    return db

ACTIONS={'CONTEXT','SNAPSHOT','ANALYZE_PLAN','ANALYZE_PROTECTION','COMMAND_DETAIL','READ_COMMAND','SAVE_PLAN','PREVIEW_PLAN_AUTHORIZATION','PREVIEW_PLAN','PREVIEW_COMMAND','PREVIEW_CONTROL','CONFIRM','RECONCILE'}
READS={'CONTEXT','SNAPSHOT','ANALYZE_PLAN','ANALYZE_PROTECTION','RECONCILE'}
QUEUED_JOB_INTEGRITY_ERROR = 'BOT_QUEUED_JOB_INTEGRITY'
READINESS_STORAGE_UNAVAILABLE = 'WORKER_READINESS_STORAGE_UNAVAILABLE'


def encoded(value):
    from decimal import Decimal
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False,
                      default=lambda v:str(v) if isinstance(v,Decimal) else (_ for _ in ()).throw(ValueError('Invalid value')))


def checksum(value):return hashlib.sha256(encoded(value).encode()).hexdigest()


class BotError(ValueError):
    def __init__(self,code,status=422):self.code,self.status=code,status;super().__init__(code)


class BotInbox:
    def __init__(self,settings,clock=None):
        self.settings = settings
        self.clock = time.time if clock is None else clock

    def initialize(self):
        from agentrader.migrations import migrate
        migrate(self.settings.application_database)

    def _close_reviews(self, db):
        # Match the original consent to its immutable preview, never to the latest symbol.
        reviews = {}
        rows = db.execute('''SELECT j.*, p.result AS preview, p.result_hash AS preview_hash FROM (
            SELECT job_id FROM app_bot_jobs WHERE owner=? AND action NOT IN ('SNAPSHOT','ANALYZE_PLAN','ANALYZE_PROTECTION')
            ORDER BY created_at DESC,job_id DESC LIMIT 100
        ) recent JOIN app_bot_jobs j USING(job_id) JOIN app_bot_jobs p ON p.owner=j.owner AND p.action='PREVIEW_COMMAND' AND p.state='SUCCEEDED'
            AND p.job_id=json_extract(CASE WHEN json_valid(j.payload) THEN j.payload END,'$.review_id')
        LEFT JOIN app_bot_job_outcomes o ON o.job_id=j.job_id
        WHERE j.action='CONFIRM' AND (j.state='NEEDS_REVIEW' OR (j.state='SUCCEEDED' AND o.result_state='UNKNOWN'))
            AND p.result IS NOT NULL''', (self.settings.owner,))
        for row in rows:
            try:
                payload = json.loads(self._verified(row, pending=True)['payload'])
                review = json.loads(row['preview'])
                if (checksum(review) == row['preview_hash'] and review.pop('review_digest') == payload['review_digest'] == checksum(review)
                        and review['account_ref'] == payload['account_ref'] and review['data']['request']['operation'] == 'CLOSE_POSITION'):
                    reviews[review['payload']['command_id']] = (row['job_id'], review['payload']['digest'], payload['account_ref'])
            except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                continue
        return reviews

    def status(self, *, execution=None):
        with closing(connect(self.settings.application_database)) as db:
            row=db.execute('SELECT * FROM app_bot_worker WHERE owner=?',(self.settings.owner,)).fetchone()
            queue=db.execute("""SELECT
                sum(CASE WHEN state='PENDING' THEN 1 ELSE 0 END) AS pending,
                sum(CASE WHEN state='RUNNING' THEN 1 ELSE 0 END) AS running,
                min(CASE WHEN state='PENDING' THEN created_at END) AS oldest,
                min(CASE WHEN state='RUNNING' THEN updated_at END) AS started
                FROM app_bot_jobs WHERE owner=? AND state IN ('PENDING','RUNNING')""",(self.settings.owner,)).fetchone()
            progress=db.execute('SELECT phase,updated_at FROM app_bot_progress WHERE owner=?',(self.settings.owner,)).fetchone()
            fresh=bool(row and 0<=self.clock()-row['updated_at']<=30 and row['mode']!='STOPPED')
            reviews = self._close_reviews(db) if not fresh and execution is None else {}
        from .queries import execution_status,StorageUnavailable
        if execution is None:
            try:
                execution=execution_status(self.settings.execution_database,self.settings.owner,self.clock,close_reviews=reviews)
            except StorageUnavailable:
                execution={}
        proof=execution.get('worker_evidence') or {}
        now=self.clock()
        advancing=bool(progress and progress['phase']!='STOPPED' and 0<=now-progress['updated_at']<=30)
        reasons=list(proof.get('reasons',[]))
        if not fresh:reasons.append('HEARTBEAT_STALE')
        if not advancing:reasons.append('LOOP_NOT_PROGRESSING')
        if row and row['mode']=='READ_ONLY':reasons.append('READ_ONLY')
        if row and row['error_code']:reasons.append(row['error_code'])
        if not proof or not proof['observed_at']<=now<proof['expires_at']:reasons.append('WORKER_EVIDENCE_STALE')
        if execution.get('restore_required'):reasons.append('RESTORE_RECONCILIATION_REQUIRED')
        if execution.get('entry_halted'):reasons.append('ENTRY_HALTED')
        if any(execution.get('intent_counts',{}).get(s) for s in ('UNKNOWN','SUBMITTING')):reasons.append('FINANCIAL_DELIVERY_UNCERTAIN')
        if any(s['monitor']['health']!='FRESH' for s in execution.get('active_sessions',[])):reasons.append('SESSION_NOT_FRESH')
        if any(t is not None and now-t>30 for t in (queue['oldest'],queue['started'])):reasons.append('WORKER_QUEUE_DELAYED')
        ready=bool(self.settings.bot_enabled and fresh and row['mode']=='EXECUTE_DEMO' and not reasons)
        return dict(enabled=self.settings.bot_enabled,environment='demo',product='USD-M',
                    authenticated_access_required=True,worker='FRESH' if fresh else 'NOT_READY',
                    execution_enabled=ready, protection_enabled=bool(fresh and advancing and row['mode']=='EXECUTE_DEMO'
                        and row['error_code'] in (None, READINESS_STORAGE_UNAVAILABLE)
                         and not execution.get('restore_required') and execution.get('storage')=='AVAILABLE'),
                    readiness=dict(state='READY' if ready else 'NOT_READY',
                    live=fresh,progressing=advancing,reasons=list(dict.fromkeys(reasons)),observed_at=proof.get('observed_at')),
                    settled_reductions=execution.get('settled_reductions', []),
                    recorded_closes=execution.get('recorded_closes', {}),
                    monitors=[{key: item[key] for key in ('session_id', 'symbol', 'monitor', 'monitor_paused','terminal_entry') if key in item}
                              for item in execution.get('active_sessions', [])]
                             if execution.get('storage')=='AVAILABLE' else None,
                    error_code=row['error_code'] if row else None,
                    progress=dict(progress) if progress else None,
                    queue=dict(pending=queue['pending'] or 0,running=queue['running'] or 0,
                               running_age_seconds=max(0,int(self.clock()-queue['started'])) if queue['started'] is not None else None,
                               oldest_pending_age_seconds=max(0,int(self.clock()-queue['oldest'])) if queue['oldest'] is not None else None))

    def queue_delayed(self, *, max_age=30):
        from agentrader.shared.transport import remaining_budget
        import sqlite3
        try:
            with closing(sqlite3.connect(self.settings.application_database.as_uri()+'?mode=ro',uri=True,timeout=remaining_budget(0.25))) as db:
                cutoff = self.clock()-max_age if max_age else float('inf')
                return bool(db.execute("""
                    SELECT 1 FROM app_bot_jobs WHERE owner=? AND state='PENDING' AND created_at<?
                    UNION ALL
                    SELECT 1 FROM app_bot_jobs WHERE owner=? AND state='RUNNING' AND updated_at<?
                    LIMIT 1""",
                    (self.settings.owner,cutoff,self.settings.owner,cutoff)).fetchone())
        except sqlite3.Error:
            return True

    def pulse(self,execute,error=None):
        with closing(connect(self.settings.application_database)) as db,db:
            db.execute('INSERT OR REPLACE INTO app_bot_worker VALUES(?,?,?,?)',
                       (self.settings.owner,self.clock(),'EXECUTE_DEMO' if execute else 'READ_ONLY',error))

    def progress(self,phase):
        if phase not in ('MONITORING','JOB','IDLE','STOPPED'):raise ValueError('Invalid worker phase')
        with closing(connect(self.settings.application_database)) as db,db:
            db.execute('INSERT OR REPLACE INTO app_bot_progress VALUES(?,?,?)',(self.settings.owner,phase,self.clock()))

    @staticmethod
    def _validate_payload(action, p):
        if not isinstance(action,str) or action not in ACTIONS or not isinstance(p,dict):raise BotError('INVALID_BOT_JOB')
        expected={'CONTEXT':set(),'SNAPSHOT':{'symbol'},'ANALYZE_PLAN':{'draft'},'ANALYZE_PROTECTION':{'symbol','basis','draft'},'COMMAND_DETAIL':{'command_id'},'READ_COMMAND':{'operation','scope','parameters'},'SAVE_PLAN':{'draft'},'PREVIEW_PLAN_AUTHORIZATION':{'draft'},'PREVIEW_PLAN':{'draft'},'PREVIEW_COMMAND':{'operation','scope','parameters'},
                  'PREVIEW_CONTROL':{'session_id','kind','close_position'},'CONFIRM':{'review_id','review_digest','account_ref','execute_demo'},'RECONCILE':{'command_id'}}[action]
        if action=='PREVIEW_CONTROL' and p.get('kind')=='TIGHTEN_STOP':
            expected |= {'basis','stop'}
        if action=='PREVIEW_CONTROL' and p.get('kind')=='CHANGE_TARGETS':
            expected |= {'basis','targets'}
        if action=='PREVIEW_CONTROL' and p.get('kind')=='MOVE_TO_ENTRY':
            expected |= {'basis'}
        if action=='PREVIEW_CONTROL' and p.get('kind')=='CHANGE_STOP_POLICY':
            expected |= {'basis','break_even_after_target','trailing'}
        if set(p)!=expected:raise BotError('INVALID_BOT_PAYLOAD')
        if action=='ANALYZE_PROTECTION' and (not isinstance(p['basis'],str)
                or not re.fullmatch('[a-f0-9]{64}',p['basis']) or not isinstance(p['draft'],dict)):
            raise BotError('INVALID_BOT_PAYLOAD')
        if action in ('SNAPSHOT','ANALYZE_PROTECTION') and (not isinstance(p['symbol'],str) or not re.fullmatch('[A-Z0-9]{2,20}USDT',p['symbol'])):raise BotError('INVALID_SYMBOL')
        if action=='CONFIRM':
            if p['execute_demo'] is not True or not all(isinstance(p[k],str) and re.fullmatch('[a-f0-9]{64}',p[k]) for k in ('review_digest','account_ref')):raise BotError('EXPLICIT_DEMO_CONSENT_REQUIRED')
            if not isinstance(p['review_id'],str) or not re.fullmatch('job-[a-f0-9]{40}',p['review_id']):raise BotError('INVALID_REVIEW_ID')
        if action in ('RECONCILE','COMMAND_DETAIL') and (not isinstance(p['command_id'],str) or not re.fullmatch('cmd-[a-f0-9]{40}',p['command_id'])):raise BotError('INVALID_COMMAND_ID')

    def accept(self,request):
        if not self.settings.bot_enabled:raise BotError('BOT_DISABLED',503)
        if not isinstance(request,dict) or set(request)!={'request_id','action','payload'}:raise BotError('INVALID_BOT_JOB')
        rid,action,p=request['request_id'],request['action'],request['payload']
        if not isinstance(rid,str) or not re.fullmatch('[A-Za-z0-9_-]{1,64}',rid):raise BotError('INVALID_BOT_JOB')
        self._validate_payload(action, p)
        try:
            body = encoded(p)
            h = checksum([self.settings.owner, action, p])
        except (ValueError, TypeError, RecursionError, OverflowError):
            raise BotError('INVALID_BOT_PAYLOAD') from None
        if len(body.encode())>32768:raise BotError('BOT_PAYLOAD_TOO_LARGE',413)
        # One irreversible consent job per review, even across double-clicks/tabs.
        jid = (self.confirmation_id(p['review_id']) if action == 'CONFIRM'
               else 'job-' + checksum([self.settings.owner, ['request', rid]])[:40])
        now=self.clock()
        with closing(connect(self.settings.application_database)) as db,db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT * FROM app_bot_jobs WHERE job_id=?',(jid,)).fetchone()
            coalesced=False
            if old is None and action in ('SNAPSHOT','ANALYZE_PLAN','ANALYZE_PROTECTION'):
                old=db.execute("SELECT * FROM app_bot_jobs WHERE owner=? AND action=? AND payload_hash=? AND state IN ('PENDING','RUNNING') ORDER BY created_at,job_id LIMIT 1",
                               (self.settings.owner,action,h)).fetchone()
                if old is not None:jid=old['job_id'];coalesced=True
            if old is None and action=='ANALYZE_PLAN':
                cached=db.execute("SELECT * FROM app_bot_jobs WHERE owner=? AND action=? AND payload_hash=? AND state='SUCCEEDED' AND updated_at>? ORDER BY updated_at DESC LIMIT 1",
                                  (self.settings.owner,action,h,now-5)).fetchone()
                if cached is not None:
                    verified=self._verified(cached)
                    data=json.loads(verified['result']) if verified['result'] else {}
                    observed=data.get('observed_at') if isinstance(data,dict) else None
                    if type(observed) in (int,float) and 0<=now-observed<5:
                        old=cached;jid=old['job_id'];coalesced=True
            if old:
                if old['payload_hash']!=h:raise BotError('BOT_JOB_CONFLICT',409)
            else:
                pending=db.execute("SELECT count(*) FROM app_bot_jobs WHERE owner=? AND state IN ('PENDING','RUNNING')",(self.settings.owner,)).fetchone()[0]
                if action in ('SNAPSHOT','ANALYZE_PLAN','ANALYZE_PROTECTION'):
                    reads=db.execute("SELECT count(*) FROM app_bot_jobs WHERE owner=? AND action IN ('SNAPSHOT','ANALYZE_PLAN','ANALYZE_PROTECTION') AND state IN ('PENDING','RUNNING')",(self.settings.owner,)).fetchone()[0]
                    if reads>=2:raise BotError('BOT_READ_QUEUE_BUSY',429)
                if pending>=50:raise BotError('BOT_QUEUE_FULL',429)
                db.execute('INSERT INTO app_bot_jobs VALUES(?,?,?,?,?,?,?, ?,NULL,NULL,NULL)',
                           (jid,self.settings.owner,action,body,h,'PENDING',now,now))
        return self.show(jid)|{'duplicate':bool(old),'coalesced':coalesced}

    def confirmation_id(self, review_id):
        return 'job-' + checksum([self.settings.owner, ['confirm', review_id]])[:40]

    def cached_snapshot(self,symbol):
        """Verified read projection; never invokes an exchange adapter/writer."""
        if not isinstance(symbol,str) or not re.fullmatch('[A-Z0-9]{2,20}USDT',symbol):raise BotError('INVALID_SYMBOL')
        with closing(connect(self.settings.application_database)) as db:
            row=db.execute("""
                SELECT snapshot.* FROM (
                    SELECT * FROM app_bot_jobs
                    WHERE owner=? AND action='SNAPSHOT' AND state='SUCCEEDED'
                      AND (CASE WHEN json_valid(payload) THEN json_extract(payload,'$.symbol') ELSE '' END)=?
                    ORDER BY updated_at DESC,job_id DESC LIMIT 1
                ) AS snapshot
                WHERE NOT EXISTS (
                    SELECT 1 FROM app_bot_jobs AS change
                    WHERE change.owner=snapshot.owner
                      AND change.action IN ('CONFIRM','RECONCILE')
                      AND change.state!='PENDING'
                      AND change.updated_at>=snapshot.updated_at
                  )
                  AND NOT EXISTS (
                    SELECT 1 FROM app_bot_jobs AS invalid
                    WHERE invalid.owner=snapshot.owner AND invalid.action='SNAPSHOT'
                      AND invalid.state='SUCCEEDED'
                      AND (CASE WHEN json_valid(invalid.payload)
                                THEN json_extract(invalid.payload,'$.symbol') ELSE '' END)=''
                      AND NOT json_valid(invalid.payload)
                  )
            """,(self.settings.owner,symbol)).fetchone()
        if row is None:return {'snapshot':None}
        value=self._view(self._verified(row))['result']
        if not isinstance(value,dict) or value.get('symbol')!=symbol:return {'snapshot':None}
        value=dict(value)
        # Old snapshots may still contain the large pre-summary representation.
        value['commands']=[{k:v for k,v in c.items() if k not in ('result','prepared_details')}|{'result':None,'result_loaded':False} for c in value.get('commands',[])]
        return {'snapshot':value,'job_id':row['job_id'],'cached':True}

    def row(self,jid):
        with closing(connect(self.settings.application_database)) as db:
            row=db.execute('SELECT * FROM app_bot_jobs WHERE job_id=? AND owner=?',(jid,self.settings.owner)).fetchone()
        return self._verified(row)

    def _verified(self, row, *, pending=False):
        if row is None:raise BotError('BOT_JOB_NOT_FOUND',404)
        if row['error_code'] == QUEUED_JOB_INTEGRITY_ERROR:
            raise BotError('BOT_JOB_INTEGRITY', 409)
        try:
            payload = json.loads(row['payload'])
            payload_hash = checksum([self.settings.owner, row['action'], payload])
        except (ValueError, TypeError, RecursionError, OverflowError):
            raise BotError('BOT_JOB_INTEGRITY', 409) from None
        if row['payload_hash'] != payload_hash:
            raise BotError('BOT_JOB_INTEGRITY', 409)
        if pending:
            self._validate_payload(row['action'], payload)
            if row['action'] == 'CONFIRM' and row['job_id'] != self.confirmation_id(payload['review_id']):
                raise BotError('BOT_JOB_INTEGRITY', 409)
        if row['result']:
            try:
                result_hash = checksum(json.loads(row['result']))
            except (ValueError, TypeError, RecursionError, OverflowError):
                raise BotError('BOT_RESULT_INTEGRITY', 409) from None
            if row['result_hash'] != result_hash:
                raise BotError('BOT_RESULT_INTEGRITY', 409)
        return dict(row)

    def _view(self, r):
        return {k:r[k] for k in ('job_id','action','state','created_at','updated_at','error_code')} | {
            'result': json.loads(r['result']) if r['result'] else None,
            'automatic_resend': False,
        }

    def _public_view(self, row):
        if (row is not None and row['state'] in ('FAILED', 'NEEDS_REVIEW')
                and row['error_code'] == QUEUED_JOB_INTEGRITY_ERROR):
            # The raw record stays in the inbox for review, outside the verified execution path.
            action = row['action'] if row['action'] in ACTIONS else 'UNKNOWN'
            return self._view(dict(row) | {'action': action, 'result': None})
        return self._view(self._verified(row))

    def show(self, jid):
        with closing(connect(self.settings.application_database)) as db:
            row=db.execute("""
                SELECT j.*,t.started_at,t.finished_at FROM app_bot_jobs j
                LEFT JOIN app_bot_job_timing t ON t.job_id=j.job_id
                WHERE j.job_id=? AND j.owner=?
            """,(jid,self.settings.owner)).fetchone()
        value=self._public_view(row)
        if row['started_at'] is not None:
            value['timing']=self._timing(row,self.clock())
        return value

    @staticmethod
    def _timing(row,now):
        started=row['started_at']
        if started is None:
            return None
        finished=row['finished_at']
        return dict(started_at=started,finished_at=finished,
                    queue_seconds=max(0,started-row['created_at']),
                    run_seconds=max(0,(now if finished is None else finished)-started))

    def recent(self, *, summary=False, include_snapshots=True):
        # The summary projects only scalar fields. Details retain
        # payload/result verification; a list row cannot authorize any action.
        columns = 'j.job_id,j.action,j.state,j.created_at,j.updated_at,j.error_code,o.result_state,t.started_at,t.finished_at' if summary else 'j.*'
        if summary:
            # Only bounded diagnostics and confirmation receipts can enrich the summary.
            diagnostic = (
                "((j.state IN ('FAILED','NEEDS_REVIEW') AND j.error_code='BOT_EXCHANGE_UNAVAILABLE')"
                " OR (j.state IN ('FAILED','NEEDS_REVIEW') AND j.action IN ('CONFIRM','PREVIEW_PLAN','PREVIEW_PLAN_AUTHORIZATION','PREVIEW_COMMAND','ANALYZE_PLAN')"
                " AND j.error_code='BOT_VALIDATION_OR_PREFLIGHT_REJECTED')"
                " OR (j.action='CONFIRM' AND j.state='SUCCEEDED')) AND length(j.result)<=4096"
            )
            columns += f", CASE WHEN {diagnostic} THEN j.result END AS exchange_result"
            columns += f", CASE WHEN {diagnostic} THEN j.result_hash END AS exchange_result_hash"
        join = 'LEFT JOIN app_bot_job_outcomes o ON o.job_id=j.job_id LEFT JOIN app_bot_job_timing t ON t.job_id=j.job_id' if summary else ''
        snapshot_filter = '' if include_snapshots else "AND j.action NOT IN ('SNAPSHOT','ANALYZE_PLAN','ANALYZE_PROTECTION')"
        with closing(connect(self.settings.application_database)) as db:
            rows = db.execute(
                f'SELECT {columns} FROM app_bot_jobs j {join} WHERE j.owner=? {snapshot_filter} ORDER BY j.created_at DESC,j.job_id DESC LIMIT 100',
                (self.settings.owner,),
            ).fetchall()
        if summary:
            now=self.clock()
            summaries = []
            for row in rows:
                summary_row = dict(row)
                body = summary_row.pop('exchange_result')
                expected_hash = summary_row.pop('exchange_result_hash')
                delivery = None
                extra = {}
                if body and isinstance(body, str) and hashlib.sha256(body.encode()).hexdigest() == expected_hash:
                    try:
                        receipt = json.loads(body)
                        sid = receipt.get('session_id')
                        confirmed = row['action'] == 'CONFIRM' and row['state'] == 'SUCCEEDED'
                        if confirmed and receipt.get('state') == 'UNKNOWN' and receipt.get('close_phase') == 'FULL_FILL':
                            extra['close_phase'] = 'FULL_FILL'
                        if confirmed and isinstance(sid, str) and 0 < len(sid) <= 128:
                            extra['receipt_session_id'] = sid
                        diagnostic = receipt.get('diagnostic')
                        reason = None
                        if confirmed and receipt.get('state') == receipt.get('delivery_status') == 'NOT_SENT':
                            reason = receipt.get('reason')
                        if (row['error_code'] == 'BOT_VALIDATION_OR_PREFLIGHT_REJECTED'
                                and isinstance(diagnostic, dict) and diagnostic.get('category') == 'PREFLIGHT'):
                            reason = diagnostic.get('reason')
                        if isinstance(reason, str) and re.fullmatch('[A-Z0-9_]{1,64}', reason):
                            extra['preflight_reason'] = reason
                        if (row['error_code'] == 'BOT_EXCHANGE_UNAVAILABLE'
                                and isinstance(diagnostic, dict) and diagnostic.get('category') == 'EXCHANGE'):
                            status = diagnostic.get('delivery_status')
                            if isinstance(status, str) and len(status) <= 64:
                                delivery = status
                    except (ValueError, AttributeError, RecursionError):
                        pass
                summaries.append(summary_row | extra | {'result': None, 'result_loaded': False, 'automatic_resend': False,
                                                'delivery_status': delivery, 'timing': self._timing(row, now)})
            return summaries
        return [self._public_view(r) for r in rows]

    def recover(self):
        with closing(connect(self.settings.application_database)) as db,db:
            # No blanket replay after crash; financial intent is reconciled separately.
            db.execute("UPDATE app_bot_job_timing SET finished_at=? WHERE finished_at IS NULL AND job_id IN (SELECT job_id FROM app_bot_jobs WHERE owner=? AND state='RUNNING')",(self.clock(),self.settings.owner))
            db.execute("UPDATE app_bot_jobs SET state='NEEDS_REVIEW',error_code='WORKER_INTERRUPTED',updated_at=? WHERE owner=? AND state='RUNNING'",(self.clock(),self.settings.owner))

    def prune_readings(self, *, retention_seconds=86400, batch_size=200):
        """Bounded cleanup of completed successful ephemeral readings."""
        if type(retention_seconds) is not int or retention_seconds<86400:
            raise ValueError('Retention must be at least one day')
        if type(batch_size) is not int or not 1<=batch_size<=1000:
            raise ValueError('Invalid cleanup batch size')
        with closing(connect(self.settings.application_database)) as db,db:
            db.execute('BEGIN IMMEDIATE')
            rows=db.execute("""SELECT job_id FROM app_bot_jobs WHERE owner=?
                AND action IN ('SNAPSHOT','ANALYZE_PLAN','ANALYZE_PROTECTION') AND state='SUCCEEDED'
                AND updated_at<? ORDER BY updated_at,job_id LIMIT ?""",
                (self.settings.owner,self.clock()-retention_seconds,batch_size)).fetchall()
            ids=[(r[0],) for r in rows]
            db.executemany('DELETE FROM app_bot_job_outcomes WHERE job_id=?',ids)
            db.executemany('DELETE FROM app_bot_job_timing WHERE job_id=?',ids)
            db.executemany('DELETE FROM app_bot_jobs WHERE job_id=?',ids)
        return len(ids)

    def claim(self, *, defer_background_reads=False):
        # A persistent protection obligation must not starve the operator's
        # account view. The worker still bounds read time and commands go first.
        with closing(connect(self.settings.application_database)) as db,db:
            db.execute('BEGIN IMMEDIATE')
            while True:
                row = db.execute("""
                    SELECT j.*, EXISTS(SELECT 1 FROM app_bot_job_timing t WHERE t.job_id=j.job_id) AS has_timing
                    FROM app_bot_jobs j WHERE j.owner=? AND j.state='PENDING'
                      AND (NOT ? OR j.action NOT IN ('SNAPSHOT','ANALYZE_PLAN','ANALYZE_PROTECTION')
                           OR (j.action='SNAPSHOT' AND j.created_at<=?))
                    ORDER BY CASE WHEN j.action IN ('SNAPSHOT','ANALYZE_PLAN','ANALYZE_PROTECTION') THEN 1 ELSE 0 END,
                             j.created_at,j.job_id LIMIT 1
                """, (self.settings.owner, defer_background_reads, self.clock()-2)).fetchone()
                if row is None:
                    return None
                jid, now = row['job_id'], self.clock()
                has_history = row['has_timing'] or any(
                    row[field] is not None for field in ('result', 'result_hash', 'error_code')
                )
                try:
                    if has_history:
                        raise BotError(QUEUED_JOB_INTEGRITY_ERROR, 409)
                    job = self._verified(row, pending=True)
                except BotError:
                    state = 'NEEDS_REVIEW' if has_history else 'FAILED'
                    db.execute('UPDATE app_bot_jobs SET state=?,error_code=?,updated_at=? WHERE job_id=?',
                               (state, QUEUED_JOB_INTEGRITY_ERROR, now, jid))
                    if row['has_timing']:
                        db.execute('UPDATE app_bot_job_timing SET finished_at=? WHERE job_id=? AND finished_at IS NULL',
                                   (now, jid))
                    continue
                db.execute("UPDATE app_bot_jobs SET state='RUNNING',updated_at=? WHERE job_id=?", (now, jid))
                db.execute('INSERT INTO app_bot_job_timing VALUES(?,?,NULL)', (jid, now))
                job.pop('has_timing')
                return job | {'state': 'RUNNING', 'updated_at': now}

    def finish(self,jid,result=None,error=None,*,claimed_at=None,needs_review=False):
        if error and result is None:
            category = 'STORAGE' if error=='BOT_STORAGE_UNAVAILABLE' else 'VALIDATION' if error=='BOT_VALIDATION_OR_PREFLIGHT_REJECTED' else 'CONTROL'
            result = {'diagnostic': {'category':category,'correlation_id':jid,'code':error}}
        try:
            body = encoded(result) if result is not None else None
        except (ValueError, TypeError, RecursionError, OverflowError):
            if claimed_at is None:
                raise
            error, needs_review = 'BOT_RESULT_UNAVAILABLE', True
            result = {'diagnostic': {'category': 'STORAGE', 'correlation_id': jid, 'code': error}}
            body = encoded(result)
        result_hash = hashlib.sha256(body.encode()).hexdigest() if body is not None else None
        terminal_state = 'NEEDS_REVIEW' if needs_review else 'FAILED' if error else 'SUCCEEDED'
        with closing(connect(self.settings.application_database)) as db,db:
            changed = db.execute("""UPDATE app_bot_jobs SET state=?,result=?,result_hash=?,error_code=?,updated_at=?
                WHERE job_id=? AND owner=? AND state='RUNNING'
                  AND (? IS NULL OR EXISTS (SELECT 1 FROM app_bot_job_timing
                      WHERE job_id=app_bot_jobs.job_id AND started_at=? AND finished_at IS NULL))
                """, (terminal_state,body,result_hash,error,self.clock(),jid,self.settings.owner,claimed_at,claimed_at))
            if changed.rowcount:
                db.execute('UPDATE app_bot_job_timing SET finished_at=? WHERE job_id=?',(self.clock(),jid))
                state = result.get('state') if isinstance(result,dict) else None
                state = state if isinstance(state,str) and len(state)<=64 else None
                db.execute('INSERT OR REPLACE INTO app_bot_job_outcomes VALUES(?,?)',(jid,state))
        return self.show(jid)
