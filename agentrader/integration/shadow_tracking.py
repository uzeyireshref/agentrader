"""Demo closed-candle shadow tracking. No plan, exchange writer or delivery adapter."""
from contextlib import closing
import json
import threading
import time
import uuid
from pathlib import Path

from agentrader.chart.binding_catalog import catalog
from agentrader.chart.binding_eligibility import evaluate_binding
from agentrader.chart.chart_bindings import BindingService, binding_hash
from agentrader.chart.chart_clock import POLICY
from agentrader.chart.chart_evidence import canonical
from agentrader.chart.drawings.service import DrawingError, DrawingConflict, identifier
from agentrader.chart.local_chart_events import closed_candidate, target_view
from agentrader.shared.locking import execution_lock
from agentrader.shared.market_feed import BindingContextBatch, age_binding_context
from agentrader.shared.market_data import INTERVALS
from agentrader.shared.market_environment import SOURCE, ENVIRONMENT
from agentrader.migrations import connect

ACTIVE = ('WATCHING', 'WAITING_DATA')
PROFILE = 'DEMO_SHADOW_CLOSED_EXPLICIT_REARM/1'


class ShadowError(DrawingError):
    def __init__(self, reason):
        self.code = reason
        super().__init__(reason)


class ShadowTracking:
    def __init__(self, database, owner, *, clock=time.time, monotonic=time.monotonic):
        self.database, self.owner = database, owner
        self.clock, self.monotonic = clock, monotonic
        self.wall_anchor,self.mono_anchor=clock(),monotonic()
        self.bindings = BindingService(database, owner)

    def _supported(self, b):
        d = b['definition']
        if (b['state'] != 'DISABLED' or d['target']['type'] != 'drawing'
                or d['target']['kind'] not in ('horizontal', 'horizontal_ray')
                or d['query'] != dict(operation='priceAt', output='value', ratio=None)
                or d['rule']['kind'] not in ('approach', 'touch', 'close_cross')
                or d['market']['source'] != SOURCE or d['market']['environment'] != ENVIRONMENT):
            raise ShadowError('SHADOW_UNSUPPORTED_OR_STOPPED_BINDING')

    def command(self, workspace, binding_id, expected_revision, definition_hash, action, ttl_seconds=3600):
        identifier(workspace);identifier(binding_id)
        if (action not in ('start', 'pause', 'resume') or type(expected_revision) is not int
                or not isinstance(definition_hash, str) or type(ttl_seconds) is not int
                or not 60 <= ttl_seconds <= 86400):
            raise ShadowError('INVALID_SHADOW_COMMAND')
        now = self.clock()
        with closing(connect(self.database)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            b = self.bindings._view_binding(self.bindings._binding(db,workspace,binding_id),True)
            if b['revision'] != expected_revision or b['definition_hash'] != definition_hash:
                raise DrawingConflict()
            self._supported(b)
            key = (self.owner,workspace,binding_id,expected_revision)
            row = db.execute('SELECT * FROM app_shadow_runs WHERE owner=? AND workspace_id=? AND binding_id=? AND binding_revision=?', key).fetchone()
            if row is None:
                if action != 'start':raise ShadowError('SHADOW_NOT_STARTED')
                count = db.execute("SELECT COUNT(*) FROM app_shadow_runs WHERE owner=? AND state IN ('WATCHING','WAITING_DATA')", (self.owner,)).fetchone()[0]
                if count >= 100:raise ShadowError('SHADOW_RUN_LIMIT')
                db.execute('INSERT INTO app_shadow_runs VALUES (?,?,?,?,?,?,?,?,?,?)', (*key,definition_hash,'WAITING_DATA','INITIAL_SEED_REQUIRED',now+ttl_seconds,'{}',now))
            elif row['expires_at'] <= now or row['state'] in ('LATCHED','STOPPED','EXPIRED'):
                raise ShadowError('SHADOW_EXPLICIT_REBIND_REQUIRED')
            elif action == 'pause':
                db.execute("UPDATE app_shadow_runs SET state='PAUSED',reason='USER_PAUSED',updated_at=? WHERE owner=? AND workspace_id=? AND binding_id=? AND binding_revision=?", (now,*key))
            elif action == 'resume' and row['state'] == 'PAUSED':
                # Resume never extends TTL or interprets closes missed while paused.
                db.execute("UPDATE app_shadow_runs SET state='WAITING_DATA',reason='RESUME_SEED_REQUIRED',checkpoint='{}',updated_at=? WHERE owner=? AND workspace_id=? AND binding_id=? AND binding_revision=?", (now,*key))
        return self.status(workspace,binding_id)

    def runs(self):
        with closing(connect(self.database)) as db:
            return [dict(r) for r in db.execute("SELECT * FROM app_shadow_runs WHERE owner=? AND state IN ('WATCHING','WAITING_DATA') ORDER BY updated_at,binding_id", (self.owner,))]

    def status(self, workspace, binding_id):
        identifier(workspace);identifier(binding_id)
        with closing(connect(self.database)) as db:
            rows = db.execute('SELECT * FROM app_shadow_runs WHERE owner=? AND workspace_id=? AND binding_id=? ORDER BY binding_revision DESC LIMIT 1', (self.owner,workspace,binding_id)).fetchall()
            run = dict(rows[0]) if rows else None
            if run:
                run['checkpoint'] = json.loads(run['checkpoint'])
                if run['state'] in (*ACTIVE,'PAUSED') and run['expires_at'] <= self.clock():run.update(state='EXPIRED',reason='TTL_EXPIRED')
            events = [json.loads(r[0]) for r in db.execute('SELECT body FROM app_shadow_events WHERE owner=? AND workspace_id=? AND binding_id=? ORDER BY created_at DESC,event_id LIMIT 50', (self.owner,workspace,binding_id))]
            worker = db.execute('SELECT state,observed_at FROM app_shadow_worker WHERE name=?', ('shadow',)).fetchone()
        runtime = dict(worker) if worker else dict(state='NOT_OBSERVED',observed_at=None)
        if worker and worker['state']=='RUNNING' and not 0 <= self.clock()-worker['observed_at'] <= 15:runtime['state']='STALE'
        return dict(schema='shadow-status/1',mode='SHADOW_ONLY',source=SOURCE,environment=ENVIRONMENT,product='USD-M',price_type='LAST_PRICE',order_authority=False,run=run,events=events,worker=runtime)

    def heartbeat(self, state):
        with closing(connect(self.database)) as db, db:
            db.execute('INSERT OR REPLACE INTO app_shadow_worker VALUES (?,?,?)', ('shadow',state,self.clock()))

    def process(self, run, context, boot, *, _fault=None):
        captured,wall = self.monotonic(),self.clock()
        key = (self.owner,run['workspace_id'],run['binding_id'],run['binding_revision'])
        with closing(connect(self.database)) as db:
            def current_run():
                return db.execute('SELECT * FROM app_shadow_runs WHERE owner=? AND workspace_id=? AND binding_id=? AND binding_revision=?',key).fetchone()

            def current_binding():
                return self.bindings._view_binding(self.bindings._binding(db, run['workspace_id'], run['binding_id']), True)

            row = current_run()
            if not row or row['state'] not in ACTIVE:return dict(created=False,reason='INACTIVE')
            checkpoint = json.loads(row['checkpoint'])

            def save(state, reason, *, verify_target=True, event=None, evidence=None):
                outcome = dict(created=False, reason=reason, state=state, order_authority=False)
                encoded = canonical(checkpoint)
                if event is None and (state, reason, encoded) == (row['state'], row['reason'], row['checkpoint']):
                    return outcome
                changed = dict(created=False, reason='EVALUATION_SUPERSEDED', order_authority=False)
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    if current_run() != row:
                        return changed
                    if verify_target and (current_binding() != b or target_view(self.bindings, db, b) != target):
                        return changed
                    now = self.clock()
                    if state != 'EXPIRED' and now >= row['expires_at']:
                        return changed
                    if event is not None:
                        elapsed = (self.monotonic() - captured) * 1000
                        untrusted = abs((now - wall) * 1000 - elapsed) > POLICY['wall_jump_ms']
                        if age_binding_context(context, elapsed, clock_untrusted=untrusted)['timing']['state'] != 'FRESH':
                            return changed
                        db.execute('INSERT OR IGNORE INTO app_shadow_events VALUES (?,?,?,?,?,?,?,?)',
                                   (event['event_id'], *key, now, canonical(event), canonical(evidence)))
                        if _fault:
                            _fault('after_event_insert')
                        outcome = dict(created=True, event_id=event['event_id'], state=state, order_authority=False)
                    db.execute('UPDATE app_shadow_runs SET state=?,reason=?,checkpoint=?,updated_at=? WHERE owner=? AND workspace_id=? AND binding_id=? AND binding_revision=?',
                               (state, reason, encoded, now, *key))
                return outcome

            if self.clock() >= row['expires_at']:
                return save('EXPIRED', 'TTL_EXPIRED', verify_target=False)
            b = current_binding()
            target = target_view(self.bindings, db, b)
            if b['revision'] != row['binding_revision'] or b['definition_hash'] != row['definition_hash'] or target is None:
                return save('STOPPED', 'REVISION_CHANGED', verify_target=False)
            try:self._supported(b)
            except ShadowError:return save('STOPPED', 'BINDING_STOPPED', verify_target=False)
            elapsed = (self.monotonic()-captured)*1000
            if elapsed < 0 or abs((self.clock()-wall)*1000-elapsed)>POLICY['wall_jump_ms'] or abs((self.clock()-self.wall_anchor)-(self.monotonic()-self.mono_anchor))*1000>POLICY['wall_jump_ms']:
                checkpoint['reseed']=True;return save('WAITING_DATA','CLOCK_UNTRUSTED')
            c = age_binding_context(context, elapsed)
            result=evaluate_binding(b,owner=self.owner,workspace_id=run['workspace_id'],target=target,context=c,traceability=catalog())
            if result['state']!='EVALUATION_ELIGIBLE_NOT_ORDER_AUTHORITY':
                # The closing frame may precede the clock uncertainty bound by a
                # few milliseconds. Wait for proof, keeping the last evaluated bar.
                # Actual data/clock/source faults still require a fresh baseline.
                if set(result['reasons'])!={'CLOSED_TIME_UNPROVEN'}:checkpoint['reseed']=True
                return save('WAITING_DATA',','.join(result['reasons']) or 'NOT_ELIGIBLE')
            closed=[r for r in c['rows'] if r['closed']]
            latest=closed[-1]['time'];epoch=c['stream_epoch'];payload_hash=binding_hash(closed[-2:])
            seed=checkpoint.get('boot')!=boot or checkpoint.get('epoch')!=epoch or checkpoint.get('reseed')
            if seed:
                checkpoint.update(boot=boot,epoch=epoch,last_time=latest,payload_hash=payload_hash,reseed=False)
                return save('WATCHING','SEEDED_NO_HISTORICAL_SIGNAL')
            if latest==checkpoint['last_time']:
                if payload_hash!=checkpoint['payload_hash']:return save('STOPPED','SEMANTIC_PAYLOAD_CONFLICT')
                return dict(created=False,reason='NO_NEW_CLOSE',order_authority=False)
            if latest-checkpoint['last_time']!=INTERVALS[b['definition']['market']['interval']]//1000:
                checkpoint.update(last_time=latest,payload_hash=payload_hash)
                return save('WATCHING','RESYNC_NO_HISTORICAL_SIGNAL')
            checkpoint.update(last_time=latest,payload_hash=payload_hash)
            try:candidate=closed_candidate(b,c)
            except (ValueError,KeyError,TypeError,ArithmeticError):
                checkpoint['reseed']=True
                return save('WAITING_DATA','QUERY_UNAVAILABLE')
            if not candidate:return save('WATCHING','RULE_NOT_MATCHED')
            event_id=binding_hash(dict(profile=PROFILE,owner=self.owner,workspace=run['workspace_id'],binding_id=b['binding_id'],revision=b['revision'],definition_hash=b['definition_hash'],candle_time=latest,kind=candidate['kind']))
            event={**candidate,'schema':'shadow-domain-event/1','profile':PROFILE,'event_id':event_id,'created_at':self.clock(),'order_authority':False,'reason':dict(rule=b['definition']['rule'],level=candidate['level'],previous_level=candidate['previous_level'],closed_price=candidate['closed_price']),'evidence_hash':binding_hash(c)}
            return save('LATCHED', 'EXPLICIT_REBIND_REQUIRED', event=event,
                        evidence=dict(definition=b['definition'], context=c, eligibility=result))


class ShadowWorker:
    def __init__(self, service, hub):
        self.service,self.hub=service,hub
        self.missing={}
        self.stop=threading.Event();self.thread=None;self.feeds={};self.error=None;self.boot=uuid.uuid4().hex;self.lease=None

    def start(self):
        self.lease=execution_lock(Path(str(self.service.database)+'.shadow.lock'))
        try:self.lease.__enter__()
        except ValueError:
            self.lease=None;self.error='SHADOW_WORKER_ALREADY_RUNNING'
            return False
        self.thread=threading.Thread(target=self.run,name='demo-shadow',daemon=True)
        try:self.thread.start()
        except BaseException:self.lease.__exit__(None,None,None);raise
        return True

    def tick(self):
        self.error = None
        runs = []
        for run in self.service.runs():
            binding = self.service.bindings.show(run['workspace_id'], run['binding_id'])
            market = binding['definition']['market']
            runs.append((run, (market['symbol'], market['interval'])))
        wanted = dict.fromkeys(key for _, key in runs)
        from agentrader.shared.market_feed import required_subscriptions
        self.missing=required_subscriptions(self.hub,self.feeds,wanted,self.missing,self.service.clock())
        self.error=next((v['reason'] for v in self.missing.values()),None)
        snapshots = BindingContextBatch(self.hub, wall=self.service.clock, monotonic=self.service.monotonic)
        for run, key in runs:
            self.service.process(run, snapshots.get(*key) if key in self.feeds else None, self.boot)

    def run(self):
        try:
            while not self.stop.is_set():
                try:self.tick();self.service.heartbeat(self.error or 'RUNNING')
                except Exception:self.error='SHADOW_WORKER_ERROR';self.service.heartbeat(self.error)
                self.stop.wait(1)
        finally:
            for feed in self.feeds.values():self.hub.release(feed)
            self.feeds.clear()
            try:self.service.heartbeat('STOPPED')
            finally:self.lease.__exit__(None,None,None)

    def close(self):
        self.stop.set()
        if self.thread:self.thread.join(timeout=30)
