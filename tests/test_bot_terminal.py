import json
import sqlite3
import tempfile
import time
import unittest
import copy
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager,closing
from pathlib import Path
from unittest.mock import patch

from agentrader.application.settings import WebSettings
from agentrader.application.service import ApplicationService
from agentrader.application.bot_inbox import BotInbox,BotError,checksum
from agentrader.application.bot_engine import BotEngine,make_plan,verified_store
from agentrader.application.bot_worker import process_bot_once
from agentrader.bot.risk import RiskLimits
from agentrader.shared.state import StateStore
from test_exchange_commands import CommandExchange
from helpers.clock import stable_wall_clock


class BotTerminalTests(unittest.TestCase):

    def test_revoked_cookie_cannot_receive_inflight_bot_reads_or_submit_a_command(self):
        from threading import Event
        from fastapi.testclient import TestClient
        from agentrader.api.app import create_app
        from agentrader.api.session import COOKIE

        client = TestClient(create_app(self.settings), base_url='http://127.0.0.1')
        bearer = {'Authorization': 'Bearer ' + self.settings.token}
        paired = client.post('/api/session', headers=bearer)
        self.assertEqual(paired.status_code, 200)
        cookie = {'Cookie': f'{COOKIE}={paired.cookies[COOKIE]}'}
        job = self.job('CONTEXT', {}, 'session-read')
        self.process()
        path = '/api/bot/jobs/' + job['job_id']
        entered, snapshot_entered, release = Event(), Event(), Event()
        show = BotInbox.show
        cached_snapshot = BotInbox.cached_snapshot

        def held_show(inbox, job_id):
            result = show(inbox, job_id)
            entered.set()
            if not release.wait(8):
                raise AssertionError('Read fixture was not released')
            return result

        def held_snapshot(inbox, symbol):
            result = cached_snapshot(inbox, symbol)
            snapshot_entered.set()
            if not release.wait(8):
                raise AssertionError('Snapshot fixture was not released')
            return result

        with (patch.object(BotInbox, 'show', held_show),
              patch.object(BotInbox, 'cached_snapshot', held_snapshot),
              ThreadPoolExecutor(max_workers=2) as pool):
            read = pool.submit(client.get, path, headers=cookie)
            snapshot = pool.submit(client.get, '/api/bot/snapshot?symbol=BTCUSDT', headers=cookie)
            try:
                self.assertTrue(entered.wait(5))
                self.assertTrue(snapshot_entered.wait(5))
                self.assertEqual(client.delete('/api/session', headers=cookie).status_code, 200)
            finally:
                release.set()
            for pending in (read, snapshot):
                response = pending.result(timeout=5)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json(), {'error': {'code': 'UNAUTHORIZED'}})
                self.assertEqual(response.headers['Cache-Control'], 'no-store')

        self.assertEqual(client.get(path, headers=cookie).status_code, 401)
        response = client.post('/api/bot/jobs', headers=cookie, json={
            'request_id': 'revoked-confirm', 'action': 'CONFIRM',
            'payload': {'review_id': job['job_id'], 'review_digest': 'a' * 64,
                        'account_ref': 'b' * 64, 'execute_demo': True},
        })
        self.assertEqual(response.status_code, 401)
        self.assertEqual([item['job_id'] for item in self.inbox.recent()], [job['job_id']])
        self.assertEqual(self.x.calls, [])
        self.assertEqual(client.get(path, headers=bearer).status_code, 200)
        new_session = client.post('/api/session', headers=bearer)
        self.assertNotEqual(new_session.cookies[COOKIE], paired.cookies[COOKIE])
        self.assertEqual(client.get(path).status_code, 200)
        self.assertEqual(client.get(path, headers=cookie).status_code, 401)

    def test_terminal_work_is_bound_to_the_authenticated_browser_session(self):
        from fastapi.testclient import TestClient
        from agentrader.api.app import create_app
        from agentrader.api.session import COOKIE

        client = TestClient(create_app(self.settings), base_url='http://127.0.0.1')
        bearer = {'Authorization': 'Bearer ' + self.settings.token}
        previous = client.post('/api/session', headers=bearer)
        previous_cookie = {'Cookie': f'{COOKIE}={previous.cookies[COOKIE]}'}
        previous_owner = previous.json()['session_owner']
        self.assertRegex(previous_owner, r'^[0-9a-f]{64}$')
        self.assertNotIn(previous_owner, previous.cookies[COOKIE])
        self.assertEqual(client.get('/api/session').json()['session_owner'], previous_owner)
        self.assertNotIn('session_owner', client.get('/api/session', headers=bearer).json())

        current = client.post('/api/session', headers=bearer)
        current_owner = current.json()['session_owner']
        self.assertNotEqual(current_owner, previous_owner)
        self.assertEqual(client.get('/api/session').json()['session_owner'], current_owner)
        owner_header = 'X-Agentrader-Session-Owner'
        status_path = '/api/bot/status'
        self.assertEqual(client.get(status_path, headers={owner_header: current_owner}).status_code, 200)
        self.assertEqual(client.get(status_path, headers=previous_cookie | {owner_header: previous_owner}).status_code, 200)

        stale_headers = {owner_header: previous_owner}
        response = client.get(status_path, headers=stale_headers)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json(), {'error': {'code': 'SESSION_CHANGED'}})
        response = client.post('/api/bot/jobs', headers=stale_headers, json={
            'request_id': 'stale-owner-confirm', 'action': 'CONFIRM',
            'payload': {'review_id': 'missing-review', 'review_digest': 'a' * 64,
                        'account_ref': 'b' * 64, 'execute_demo': True},
        })
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json(), {'error': {'code': 'SESSION_CHANGED'}})
        self.assertEqual(self.inbox.recent(), [])
        self.assertEqual(self.x.calls, [])

        self.assertEqual(client.delete('/api/session', headers=previous_cookie).status_code, 200)
        revoked_headers = previous_cookie | stale_headers
        self.assertNotIn('session_owner', client.get('/api/session', headers=revoked_headers).json())
        self.assertEqual(client.get(status_path, headers=revoked_headers).status_code, 401)
        self.assertEqual(client.post('/api/session', headers=revoked_headers).status_code, 401)
        anonymous = TestClient(client.app, base_url='http://127.0.0.1')
        self.assertEqual(anonymous.get(status_path, headers=stale_headers).status_code, 401)
        self.assertEqual(anonymous.get(status_path, headers=bearer).status_code, 200)

    def test_summary_keeps_preflight_reason(self):
        row = self.job('PREVIEW_PLAN', {'draft': self.plan_fixture()[0]})
        self.assertEqual(self.inbox.claim()['job_id'], row['job_id'])
        self.inbox.finish(row['job_id'], {'diagnostic': {'category': 'PREFLIGHT', 'reason': 'PRICE_DRIFT_EXCEEDED'}},
                          error='BOT_VALIDATION_OR_PREFLIGHT_REJECTED')
        summary = self.inbox.recent(summary=True)[0]
        self.assertEqual(summary['preflight_reason'], 'PRICE_DRIFT_EXCEEDED')
        self.assertIsNone(summary['result'])

    def test_job_summary_projects_only_verified_exchange_delivery(self):
        deliveries = ('UNKNOWN', 'NOT_SENT', 'REJECTED', 'READ_FAILED')
        for delivery in deliveries:
            row = self.job('CONTEXT', {}, delivery)
            self.assertEqual(self.inbox.claim()['job_id'], row['job_id'])
            self.inbox.finish(row['job_id'], {'diagnostic': {'category': 'EXCHANGE',
                              'delivery_status': delivery}}, error='BOT_EXCHANGE_UNAVAILABLE')
        rows = {row['job_id']: row for row in self.inbox.recent(summary=True)}
        self.assertEqual({row['delivery_status'] for row in rows.values()}, set(deliveries))
        self.assertTrue(all(row['result'] is None and not row['result_loaded']
                            and not row['automatic_resend'] for row in rows.values()))
        corrupted = next(jid for jid, row in rows.items() if row['delivery_status'] == 'UNKNOWN')
        with closing(sqlite3.connect(self.settings.application_database)) as db, db:
            db.execute("UPDATE app_bot_jobs SET result_hash='invalid' WHERE job_id=?", (corrupted,))
        after = next(row for row in self.inbox.recent(summary=True) if row['job_id'] == corrupted)
        self.assertIsNone(after['delivery_status'])
        with self.assertRaises(BotError):
            self.inbox.show(corrupted)

    def test_command_summary_does_not_copy_large_result_and_detail_is_local(self):
        p=self.preview();command_id=p['result']['payload']['command_id']
        large={'payload':'audit-large-result-'*50000}
        with self.store.db:self.store.db.execute('UPDATE exchange_commands SET result=? WHERE command_id=?',(json.dumps(large),command_id))
        summary=self.engine.commands.list(summary=True)['commands'][0]
        self.assertIsNone(summary['result']);self.assertFalse(summary['result_loaded'])
        self.assertLess(len(json.dumps(summary)),5000)
        self.job('COMMAND_DETAIL',{'command_id':command_id},'detail')
        detail=self.process();self.assertEqual(detail['result']['result'],large)
        self.assertEqual(self.x.calls,[])

    def test_recent_plans_uses_one_expiration_scan(self):
        draft,snap=self.plan_fixture()
        for i in range(20):self.engine.save_plan(draft,'audit-plan-'+str(i))
        statements=[];self.store.db.set_trace_callback(statements.append)
        plans=self.engine.plans.recent();self.store.db.set_trace_callback(None)
        self.assertEqual(len(plans),20)
        self.assertLess(sum(s.startswith('SELECT') for s in statements),100)
        self.assertTrue(all('token_hash' not in p and 'body' not in p for p in plans))
    def setUp(self):
        self.enterContext(stable_wall_clock())
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.settings=WebSettings(application_database=self.root/'app.db',execution_database=self.root/'exec.db',market_database=self.root/'market.db',token='a'*40,owner='owner',bot_enabled=True)
        ApplicationService(self.settings).initialize();self.inbox=BotInbox(self.settings)
        self.store=StateStore(self.settings.execution_database);self.addCleanup(self.store.close)
        self.x=CommandExchange();self.engine=BotEngine(self.settings,self.x,self.store,RiskLimits())

    @contextmanager
    def factory(self,settings):yield self.engine

    def job(self,action,payload,rid='one'):
        return self.inbox.accept(dict(request_id=rid,action=action,payload=payload))

    def process(self,execute=False):return process_bot_once(self.inbox,execute=execute,factory=self.factory)

    def preview(self):
        self.job('PREVIEW_COMMAND',dict(operation='SET_LEVERAGE',scope={'symbol':'BTCUSDT'},parameters={'leverage':20}))
        result=self.process();self.assertEqual(result['state'],'SUCCEEDED');return result

    def consent(self,p,rid='consent',**changes):
        r=p['result'];payload=dict(review_id=p['job_id'],review_digest=r['review_digest'],account_ref=r['account_ref'],execute_demo=True);payload.update(changes)
        return self.job('CONFIRM',payload,rid)

    def test_protection_defers_account_read_without_starving_it(self):
        self.inbox.clock=lambda:100
        reading=self.job('SNAPSHOT',{'symbol':'BTCUSDT'},'reading')
        self.assertIsNone(self.inbox.claim(defer_background_reads=True))
        self.inbox.clock=lambda:102
        first=self.job('SAVE_PLAN',{'draft':{}},'first')
        self.assertEqual(self.inbox.claim(defer_background_reads=True)['job_id'],first['job_id'])
        self.assertEqual(self.inbox.claim(defer_background_reads=True)['job_id'],reading['job_id'])

    def test_user_jobs_precede_background_reads_and_keep_submission_order(self):
        self.inbox.clock=lambda:100
        reading=self.job('SNAPSHOT',{'symbol':'BTCUSDT'},'reading')
        self.inbox.clock=lambda:101
        first=self.job('SAVE_PLAN',{'draft':{}},'first')
        self.inbox.clock=lambda:102
        second=self.job('PREVIEW_PLAN',{'draft':{}},'second')
        self.assertEqual(self.inbox.claim()['job_id'],first['job_id'])
        self.assertEqual(self.inbox.claim()['job_id'],second['job_id'])
        self.assertEqual(self.inbox.claim()['job_id'],reading['job_id'])

    def test_invalid_pending_jobs_are_rejected_without_blocking_next_job(self):
        self.inbox.clock = lambda: 100
        corrupt = [self.job('CONTEXT', {}, rid) for rid in ('malformed', 'hash', 'schema')]
        self.inbox.clock = lambda: 101
        valid = self.job('CONTEXT', {}, 'next')
        bad_schema = {'unexpected': True}
        with closing(sqlite3.connect(self.settings.application_database)) as db, db:
            db.execute("UPDATE app_bot_jobs SET payload='{' WHERE job_id=?", (corrupt[0]['job_id'],))
            db.execute("UPDATE app_bot_jobs SET payload_hash='bad' WHERE job_id=?", (corrupt[1]['job_id'],))
            db.execute('UPDATE app_bot_jobs SET payload=?,payload_hash=? WHERE job_id=?',
                       (json.dumps(bad_schema), checksum(['owner', 'CONTEXT', bad_schema]), corrupt[2]['job_id']))
        self.assertEqual(self.process()['job_id'], valid['job_id'])
        self.assertEqual(self.inbox.status()['queue']['running'], 0)
        self.assertEqual({row['job_id'] for row in self.inbox.recent() if row['state'] == 'FAILED'},
                         {row['job_id'] for row in corrupt})
        for bad in corrupt:
            rejected = self.inbox.show(bad['job_id'])
            self.assertEqual(rejected['error_code'], 'BOT_QUEUED_JOB_INTEGRITY')
            self.assertIsNone(rejected['result'])
            self.assertFalse(rejected['automatic_resend'])
            self.assertNotIn('timing', rejected)
            with self.assertRaisesRegex(BotError, 'INTEGRITY'):
                self.inbox.row(bad['job_id'])
        with closing(sqlite3.connect(self.settings.application_database)) as db:
            raw = db.execute('SELECT payload FROM app_bot_jobs WHERE job_id=?', (corrupt[0]['job_id'],)).fetchone()
            self.assertEqual(raw[0], '{')
        self.assertEqual(self.x.calls, [])

    def test_claim_rolls_back_when_timing_cannot_be_saved(self):
        queued = self.job('CONTEXT', {})
        with closing(sqlite3.connect(self.settings.application_database)) as db, db:
            db.execute("""CREATE TRIGGER fail_timing BEFORE INSERT ON app_bot_job_timing
                          BEGIN SELECT RAISE(ABORT, 'simulated timing write failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.inbox.claim()
        self.assertEqual(self.inbox.show(queued['job_id'])['state'], 'PENDING')
        self.assertEqual(self.inbox.status()['queue']['running'], 0)
        with closing(sqlite3.connect(self.settings.application_database)) as db, db:
            db.execute('DROP TRIGGER fail_timing')
        self.inbox.clock = lambda: 175
        claimed = self.inbox.claim()
        self.assertEqual((claimed['job_id'], claimed['state'], claimed['updated_at']),
                         (queued['job_id'], 'RUNNING', 175))
        self.assertEqual(self.inbox.show(queued['job_id'])['timing']['started_at'], 175)

    def test_pending_confirmation_with_prior_timing_requires_review(self):
        consent = self.consent(self.preview())
        self.inbox.claim()
        with closing(sqlite3.connect(self.settings.application_database)) as db, db:
            db.execute("UPDATE app_bot_jobs SET state='PENDING' WHERE job_id=?", (consent['job_id'],))
        self.assertIsNone(self.process(True))
        row = self.inbox.show(consent['job_id'])
        self.assertEqual((row['state'], row['error_code']), ('NEEDS_REVIEW', 'BOT_QUEUED_JOB_INTEGRITY'))
        self.assertIsNotNone(row['timing']['finished_at'])
        self.assertEqual(self.x.calls, [])

    def test_two_claimers_cannot_claim_the_same_job(self):
        queued = self.job('CONTEXT', {})
        with ThreadPoolExecutor(2) as workers:
            claims = [workers.submit(self.inbox.claim) for _ in range(2)]
            claimed = [job for task in claims if (job := task.result(timeout=5)) is not None]
        self.assertEqual([job['job_id'] for job in claimed], [queued['job_id']])
        with closing(sqlite3.connect(self.settings.application_database)) as db:
            rows = db.execute('SELECT job_id FROM app_bot_job_timing').fetchall()
        self.assertEqual(rows, [(queued['job_id'],)])

    def test_read_capacity_reserves_space_for_user_jobs(self):
        self.job('SNAPSHOT',{'symbol':'BTCUSDT'},'read1')
        self.job('ANALYZE_PLAN',{'draft':{}},'read2')
        with self.assertRaisesRegex(BotError,'BOT_READ_QUEUE_BUSY'):
            self.job('SNAPSHOT',{'symbol':'ETHUSDT'},'read3')
        self.assertEqual(self.job('SAVE_PLAN',{'draft':{}},'save')['state'],'PENDING')

    def test_retention_keeps_failures_pending_and_user_records(self):
        self.inbox.clock=lambda:100
        old=self.job('SNAPSHOT',{'symbol':'BTCUSDT'},'old')
        self.inbox.claim()
        self.inbox.finish(old['job_id'],result={'state':'READY'})
        failed=self.job('ANALYZE_PLAN',{'draft':{}},'failed')
        self.inbox.claim()
        self.inbox.finish(failed['job_id'],error='BAD_INPUT')
        saved=self.job('SAVE_PLAN',{'draft':{}},'saved')
        self.inbox.claim()
        self.inbox.finish(saved['job_id'],result={'state':'SAVED'})
        pending=self.job('SNAPSHOT',{'symbol':'ETHUSDT'},'pending')
        self.inbox.clock=lambda:700000
        self.assertEqual(self.inbox.prune_readings(),1)
        for job in (failed,saved,pending):
            self.assertEqual(self.inbox.show(job['job_id'])['job_id'],job['job_id'])
        with self.assertRaisesRegex(BotError,'BOT_JOB_NOT_FOUND'):
            self.inbox.show(old['job_id'])
        self.assertEqual(self.inbox.prune_readings(),0)

    def test_prepare_and_context_never_mutate_exchange(self):
        self.preview();self.assertEqual(self.x.calls,[])
        self.job('CONTEXT',{},'context');result=self.process()['result'];self.assertEqual(result['environment'],'demo');self.assertNotIn('EXECUTE_V1_PLAN',result['operations'])

    def test_same_request_id_changed_payload_conflicts(self):
        self.job('CONTEXT',{})
        with self.assertRaisesRegex(BotError,'CONFLICT'):self.job('SNAPSHOT',{'symbol':'BTCUSDT'})

    def test_consent_is_unique_per_review_across_browser_request_ids(self):
        p=self.preview();first=self.consent(p);result=self.process(True)
        self.assertEqual(result['state'],'SUCCEEDED');self.assertEqual(result['result']['state'],'APPLIED')
        second=self.consent(p,'second-tab');self.assertEqual(first['job_id'],second['job_id']);self.assertTrue(second['duplicate']);self.assertEqual(len(self.x.calls),1)
        self.assertIsNone(self.process(True))
        self.assertEqual(self.x.leverage, 20)
        self.assertEqual(self.x.calls, [('POST', '/fapi/v1/leverage', {'symbol':'BTCUSDT','leverage':20})])

    def test_read_only_worker_cannot_execute_even_authenticated_consent(self):
        p=self.preview();self.consent(p);r=self.process();self.assertEqual(r['error_code'],'BOT_WORKER_READ_ONLY');self.assertEqual(self.x.calls,[])
        self.assertIsNotNone(self.store.db.execute(
            'SELECT 1 FROM terminal_review_receipts WHERE job_id=?',(p['job_id'],)).fetchone())

    def test_logout_preserves_queued_consent_and_financial_state(self):
        from agentrader.api.app import create_app
        from fastapi.testclient import TestClient
        preview=self.preview()
        consent=self.consent(preview)
        self.store.reserve('uncertain','/fapi/v1/order',{})
        self.store.update('uncertain','UNKNOWN')
        self.store.reserve('in-flight','/fapi/v1/order',{})
        from agentrader.bot.reservations import ReservationBook
        ReservationBook(self.store,self.engine.account_ref)
        with self.store.db:
            self.store.db.execute("INSERT INTO risk_reservations VALUES('fixture','account','{}','digest','COMMITTED')")
        self.store.db.execute('PRAGMA wal_checkpoint(FULL)')
        before=self.store.path.read_bytes()
        with TestClient(create_app(self.settings),base_url='http://127.0.0.1') as browser:
            self.assertEqual(browser.post('/api/session',headers={'Authorization':'Bearer '+self.settings.token}).status_code,200)
            self.assertEqual(browser.delete('/api/session').status_code,200)
        self.store.db.execute('PRAGMA wal_checkpoint(FULL)')
        self.assertEqual(self.store.path.read_bytes(),before)
        self.assertEqual(self.inbox.show(consent['job_id'])['state'],'PENDING')
        self.assertEqual(self.x.calls,[])

    def test_wrong_digest_or_account_scope_cannot_execute(self):
        for field in ('review_digest', 'account_ref'):
            with self.subTest(field=field):
                self.job('PREVIEW_COMMAND', dict(operation='SET_LEVERAGE', scope={'symbol':'BTCUSDT'},
                                                 parameters={'leverage':20}), 'preview-' + field)
                preview = self.process()
                self.assertEqual(preview['state'], 'SUCCEEDED')
                self.consent(preview, 'confirm-' + field, **{field: 'b' * 64})
                result = self.process(True)
                self.assertEqual((result['state'], result['error_code']), ('FAILED', 'REVIEW_SCOPE_CHANGED'))
                self.assertEqual(self.x.calls, [])

    def test_expired_review_does_not_execute(self):
        p=self.preview();self.consent(p);self.engine.clock=lambda:p['result']['expires_at']+1
        self.assertEqual(self.process(True)['error_code'],'REVIEW_EXPIRED_OR_RISK_CHANGED');self.assertEqual(self.x.calls,[])

    def test_key_change_does_not_adopt_unknown_delivery(self):
        from agentrader.shared.config import Config
        preview = self.preview()
        old_account = self.engine.account_ref
        self.store.reserve('pending-key-switch', '/fapi/v1/order', {'client': 'original'})
        self.store.update('pending-key-switch', 'UNKNOWN', {})
        self.x.config = Config('replacement-key', 'fixture')
        self.engine = BotEngine(self.settings, self.x, self.store, RiskLimits())
        self.assertNotEqual(old_account, self.engine.account_ref)
        self.consent(preview)
        self.assertEqual(self.process(True)['error_code'], 'REVIEW_SCOPE_CHANGED')
        self.assertEqual(self.store.intent('pending-key-switch')['state'], 'UNKNOWN')
        self.assertEqual(preview['result']['account_ref'], old_account)
        self.assertEqual(self.x.calls, [])

    def test_shared_preview_without_private_receipt_cannot_dispatch(self):
        preview = self.preview()
        with self.store.db:
            self.store.db.execute('DELETE FROM terminal_review_receipts')
        self.consent(preview)
        self.assertEqual(self.process(True)['error_code'], 'REVIEW_NOT_OUTSTANDING')
        self.assertEqual(self.x.calls, [])

    def test_confirm_consumes_worker_receipt_once(self):
        preview = self.preview()
        consent = self.consent(preview)
        result = self.process(True)
        self.assertEqual(result['state'], 'SUCCEEDED')
        self.assertEqual(result['result']['state'], 'APPLIED')
        self.assertEqual(self.x.leverage, 20)
        calls = list(self.x.calls)
        with self.assertRaisesRegex(BotError, 'REVIEW_NOT_OUTSTANDING'):
            self.engine.confirm(self.inbox, json.loads(self.inbox.row(consent['job_id'])['payload']), True)
        self.assertEqual(self.x.calls, calls)

    def test_restart_never_replays_a_running_confirmation(self):
        p=self.preview();c=self.consent(p);self.inbox.claim();self.inbox.recover()
        self.assertEqual(self.inbox.show(c['job_id'])['state'],'NEEDS_REVIEW');self.assertIsNone(self.process(True));self.assertEqual(self.x.calls,[])

    def test_read_command_rejects_write_operation(self):
        self.job('READ_COMMAND',dict(operation='SET_LEVERAGE',scope={'symbol':'BTCUSDT'},parameters={'leverage':20}))
        self.assertEqual(self.process()['error_code'],'READ_ONLY_OPERATION_REQUIRED');self.assertEqual(self.x.calls,[])

    def plan_fixture(self, *, fresh_reads=False):
        from test_v2_runner import ExecutionExchange
        from test_v2_preflight import snapshot
        self.x=ExecutionExchange();self.engine=BotEngine(self.settings,self.x,self.store,RiskLimits())
        def observe(data):
            now = time.time()
            data.update(observed_at=now, finished_at=now, now_ms=int(now*1000))
            data['mark']['time'] = data['now_ms']
            return data

        snap = observe(snapshot())

        def collect(*args, **kwargs):
            data = copy.deepcopy(snap)
            return observe(data) if fresh_reads else data

        self.enterContext(patch('agentrader.bot.execution_runner.collect_flat_snapshot', side_effect=collect))
        self.enterContext(patch('agentrader.application.bot_analytics.collect_snapshot', side_effect=collect))
        return dict(symbol='BTCUSDT',kind='SINGLE',side='Long',entry='80000',stop='78000',target='84000',amount='80',orderType='MARKET',execution=dict(leverage='20',margin='CROSSED',positionMode='one-way',condition='IMMEDIATE',trigger='80000',driftBps='50')),snap

    def test_delayed_preview_uses_a_new_read_but_rejects_an_old_snapshot(self):
        draft, old = self.plan_fixture(fresh_reads=True)
        draft['orderType'] = 'LIMIT'
        clock = time.time
        with patch.object(time, 'time', lambda: clock() + self.engine.limits.max_age_seconds + 2):
            self.job('PREVIEW_PLAN', dict(draft=draft))
            self.assertEqual(self.process()['state'], 'SUCCEEDED')
            with patch('agentrader.bot.execution_runner.collect_flat_snapshot', return_value=old):
                self.job('PREVIEW_PLAN', dict(draft=draft), 'stale')
                rejected = self.process()
                self.assertEqual(rejected['state'], 'FAILED')
                self.assertEqual(rejected['error_code'], 'BOT_VALIDATION_OR_PREFLIGHT_REJECTED')
                self.assertEqual(rejected['result']['diagnostic']['reason'], 'SNAPSHOT_STALE')
        self.assertFalse(self.x.calls)

    def test_optional_web_protections_survive_preview_and_worker_monitoring(self):
        from types import SimpleNamespace
        from agentrader.application.bot_worker import monitor

        draft, snap = self.plan_fixture()
        draft.update(stopEnabled=False, targetEnabled=False, stop='unused', target='unused')
        draft['execution']['margin'] = 'ISOLATED'
        snap['settings'].update(marginType='ISOLATED', isAutoAddMargin=False)
        self.x.symbol_settings = snap['settings']
        self.job('PREVIEW_PLAN', {'draft': draft})
        preview = self.process()
        self.assertEqual(preview['state'], 'SUCCEEDED', preview)
        self.assertEqual(self.x.calls, [])
        self.assertIsNone(preview['result']['data']['plan']['stop'])
        self.assertEqual(preview['result']['data']['plan']['targets'], [])
        self.assertEqual(preview['result']['data']['preflight']['protections'], [])

        self.consent(preview)
        readiness = SimpleNamespace(admit=lambda *args, **options: None)
        confirmed = process_bot_once(self.inbox, execute=True, factory=self.factory, readiness=readiness)
        self.assertEqual(confirmed['state'], 'SUCCEEDED', confirmed)
        self.assertTrue(monitor(self.engine, {}))
        sid = confirmed['result']['session_id']
        self.assertEqual(self.store.active_session(sid)['status'], 'MANAGING_WITHOUT_STOP')
        self.assertEqual([p['type'] for method, _, p in self.x.calls if method == 'POST'], ['MARKET'])

    def test_single_rejection_before_reservation_is_unsent(self):
        from agentrader.bot.account_ownership import PositionQuantityMismatch
        self.job('PREVIEW_PLAN', {'draft': self.plan_fixture()[0]})
        self.consent(self.process())
        with patch('agentrader.bot.single_runner.SingleRunner._snapshot', side_effect=PositionQuantityMismatch()):
            job = self.process(True)
        summary = next(j for j in self.inbox.recent(summary=True) if j['job_id']==job['job_id'])
        self.assertEqual((job['state'],summary['result_state'],summary['preflight_reason']),
                         ('SUCCEEDED','NOT_SENT','POSITION_QUANTITY_MISMATCH'))
        self.assertFalse(self.x.calls or self.store.sessions() or self.store.halt_reason())

    def test_plan_preview_consent_opens_existing_runner_once(self):
        with patch.object(self.store, 'intents', side_effect=AssertionError('full scan')):
            self._confirm_single_from_two_tabs()

    def _confirm_single_from_two_tabs(self):
        draft,_=self.plan_fixture();self.job('PREVIEW_PLAN',{'draft':draft});p=self.process()
        self.assertEqual(p['state'],'SUCCEEDED',p);self.assertEqual(self.x.calls,[])
        self.assertNotIn('authorization_token',json.dumps(p));self.assertNotIn('token_hash',json.dumps(p))
        self.consent(p);result=self.process(True);self.assertEqual(result['state'],'SUCCEEDED',result)
        summary = next(x for x in self.inbox.recent(summary=True) if x['job_id'] == result['job_id'])
        self.assertEqual(summary['receipt_session_id'], result['result']['session_id'])
        # process() has no worker admission gate. It manages this fill synchronously.
        self.assertEqual(result['result']['state'], 'MANAGING')
        session, = self.store.sessions()
        self.assertEqual(session['id'], summary['receipt_session_id'])
        entry, = self.x.orders.values()
        self.assertEqual(entry['clientOrderId'], session['entry_id'])
        self.assertEqual(entry['status'], 'FILLED')
        self.assertGreater(self.x.amount, 0)
        self.assertEqual([p['type'] for m, _, p in self.x.calls if m == 'POST'],
                         ['MARKET', 'STOP_MARKET', 'TAKE_PROFIT_MARKET'])
        self.assertEqual(session['status'], 'PROTECTED')
        writes = list(self.x.calls)
        self.consent(p, 'other-tab')
        self.assertIsNone(self.process(True))
        self.assertEqual(self.x.calls, writes)
        self.assertEqual(self.store.sessions(), [session])

    def test_reviewed_market_confirmation_leaves_protection_to_the_monitor_turn(self):
        from types import SimpleNamespace
        from agentrader.application.bot_worker import monitor

        draft, _ = self.plan_fixture()
        self.job('PREVIEW_PLAN', {'draft': draft})
        self.consent(self.process())

        readiness = SimpleNamespace(admit=lambda *args, **options: None)
        confirmation = process_bot_once(self.inbox, execute=True, factory=self.factory, readiness=readiness)
        self.assertEqual(confirmation['state'], 'SUCCEEDED', confirmation)
        self.assertEqual(confirmation['result']['state'], 'ENTRY_SUBMITTED')
        self.assertEqual([p['type'] for method, _, p in self.x.calls if method == 'POST'], ['MARKET'])
        session_id = confirmation['result']['session_id']
        session = self.store.active_session(session_id)
        self.assertEqual(self.store.intent(session['entry_id'])['state'], 'FILLED')

        from agentrader.bot.single_runner import SingleRunner
        with patch.object(self.store, 'intents', side_effect=AssertionError('full scan')):
            self.assertTrue(monitor(self.engine, {}))
        self.assertEqual([p['type'] for method, _, p in self.x.calls if method == 'POST'], [
            'MARKET', 'STOP_MARKET', 'TAKE_PROFIT_MARKET',
        ])
        current = self.store.active_session(session_id)
        self.assertEqual(current['status'], 'PROTECTED')
        self.assertCountEqual([a['clientAlgoId'] for a in self.x.get('/fapi/v1/openAlgoOrders')],
                              [p['params']['clientAlgoId'] for p in current['protections']])
        self.assertEqual(SingleRunner(self.engine.plans, self.x, self.engine.limits).book.state(session_id),
                         'COMMITTED')
        self.assertIsNone(self.store.halt_reason())

    def test_web_single_cycle_closes_within_review_even_when_broker_takes_over_24_seconds(self):
        from fastapi.testclient import TestClient
        from agentrader.api.app import create_app
        from agentrader.application.bot_worker import run_bot_worker
        from agentrader.bot import position_commands
        from agentrader.shared.transport import RequestBudgetExpired, remaining_budget

        draft, snap = self.plan_fixture()
        draft['execution']['positionMode'] = snap['position_mode'] = 'hedge'
        self.x.hedge = True
        get, send, run_position = self.x.get, self.x.request, position_commands.run
        in_close = close_sent = False
        dispatch_time = None
        before_dispatch, after_dispatch = iter((4, 5, 4, 4)), iter((6, 6, 5))
        # Whole-second delays must remain exact across floating-point exponent boundaries.
        mono = float(round(time.monotonic()))

        def broker_get(path, params=None):
            nonlocal mono
            if in_close:
                delay = next(after_dispatch if close_sent else before_dispatch, 0)
                available = remaining_budget(15)
                mono += min(delay, available)
                if available <= delay:
                    raise RequestBudgetExpired('GET')
            result = get(path, params)
            if path == '/fapi/v1/algoOrder' and result['algoStatus'] == 'NEW':
                result['actualPrice'] = '0.000000'
            elif path == '/fapi/v1/openAlgoOrders':
                for order in result:
                    order['actualQty'] = '0.0'
            return result

        def broker_send(method, path, params):
            nonlocal close_sent, dispatch_time
            result = send(method, path, params)
            if in_close and method == 'POST' and path == '/fapi/v1/order':
                close_sent = True
                dispatch_time = mono
            return result

        def position_run(commands, body, **options):
            nonlocal in_close
            in_close = True
            try:
                return run_position(commands, body, **options)
            finally:
                in_close = False

        def worker_turn():
            with patch('time.monotonic', lambda: mono):
                return run_bot_worker(self.settings, once=True, execute=True, factory=self.factory)

        with (patch.object(self.x, 'get', side_effect=broker_get),
              patch.object(self.x, 'request', side_effect=broker_send),
              patch.object(position_commands, 'run', side_effect=position_run),
              TestClient(create_app(self.settings), base_url='http://127.0.0.1') as client):
            headers = {'Authorization': 'Bearer ' + self.settings.token}

            def terminal_job(action, payload, request_id):
                reply = client.post('/api/bot/jobs', headers=headers,
                                    json=dict(action=action, payload=payload, request_id=request_id))
                self.assertEqual(reply.status_code, 202, reply.text)
                job_id = reply.json()['job_id']
                self.assertEqual(worker_turn()['job_id'], job_id)
                status = client.get('/api/bot/jobs/' + job_id, headers=headers)
                self.assertEqual(status.status_code, 200, status.text)
                row = status.json()
                self.assertEqual((row['job_id'], row['action']), (job_id, action))
                self.assertEqual(row['state'], 'SUCCEEDED', row)
                return row

            def confirm(review, request_id):
                return terminal_job('CONFIRM', dict(review_id=review['job_id'],
                    review_digest=review['result']['review_digest'], account_ref=review['result']['account_ref'],
                    execute_demo=True), request_id)

            opened = confirm(terminal_job('PREVIEW_PLAN', {'draft': draft}, 'open-preview'), 'open-confirm')
            self.assertEqual(opened['result']['state'], 'ENTRY_SUBMITTED')
            session_id = opened['result']['session_id']
            active = self.store.active_session(session_id)
            self.assertEqual(active['status'], 'PROTECTED')
            worker_turn()
            health = self.store.db.execute('SELECT value FROM control WHERE name=?',
                                           ('runtime_health:' + session_id,)).fetchone()
            self.assertEqual(json.loads(health[0])['state'], 'MANAGING')
            params = dict(operation='CLOSE_POSITION', scope={'symbol': 'BTCUSDT'},
                          parameters={'session_id': session_id})
            close_review = terminal_job('PREVIEW_COMMAND', params, 'close-preview')
            close_started = mono
            result = confirm(close_review, 'close-confirm')

        self.assertEqual(result['result']['state'], 'APPLIED', result)
        self.assertEqual(result['result']['result']['phase'], 'FULL_FILL')
        self.assertEqual(dispatch_time - close_started, 17)
        self.assertEqual(mono - close_started, 34)
        self.assertEqual(self.x.amount, 0)
        self.assertEqual([(method, params['type']) for method, _, params in self.x.calls if method == 'POST'], [
            ('POST', 'MARKET'), ('POST', 'STOP_MARKET'), ('POST', 'TAKE_PROFIT_MARKET'), ('POST', 'MARKET'),
        ])
        self.assertEqual({order['algoStatus'] for order in self.x.algos.values()}, {'CANCELED'})
        self.assertIsNone(self.store.active_session(session_id))
        self.assertEqual(self.store.db.execute('SELECT state FROM plan_versions WHERE session_id=?',
                                               (session_id,)).fetchone()[0], 'CLOSED')
        self.assertEqual(self.store.db.execute('SELECT state FROM risk_reservations WHERE reservation_id=?',
                                               (session_id,)).fetchone()[0], 'RELEASED')

    def test_idle_single_confirmation_can_finish_two_slow_snapshots(self):
        from agentrader.application.bot_worker import run_bot_worker
        from agentrader.shared.transport import remaining_budget, RequestBudgetExpired

        draft, snap = self.plan_fixture()
        self.job('PREVIEW_PLAN', {'draft': draft})
        preview = self.process()
        self.assertEqual(preview['state'], 'SUCCEEDED', preview)
        self.consent(preview)
        mono = time.monotonic()
        snapshots = 0

        def slow_snapshot(*args, **kwargs):
            nonlocal mono, snapshots
            mono += 8
            snapshots += 1
            if remaining_budget(24) <= 0:
                raise RequestBudgetExpired('GET')
            return copy.deepcopy(snap)

        with (patch('time.monotonic', lambda: mono),
              patch('agentrader.application.bot_worker.monitor', return_value=True),
              patch('agentrader.bot.execution_runner.collect_flat_snapshot', side_effect=slow_snapshot)):
            result = run_bot_worker(self.settings, once=True, execute=True, factory=self.factory)

        self.assertEqual(result['state'], 'SUCCEEDED', result)
        self.assertEqual(snapshots, 2)
        session, = self.store.sessions()
        self.assertEqual(session['id'], result['result']['session_id'])
        self.assertEqual(result['result']['state'], 'ENTRY_SUBMITTED')
        self.assertEqual([p['type'] for method, _, p in self.x.calls if method == 'POST'], ['MARKET'])
        self.assertGreater(self.x.amount, 0)

    def test_terminal_child_monitor_budget_requires_single_session_without_timer(self):
        from agentrader.application.bot_worker import monitor
        from agentrader.shared.transport import remaining_budget

        draft, _ = self.plan_fixture()
        self.job('PREVIEW_PLAN', {'draft': draft})
        self.consent(self.process())
        self.process(True)
        def sample(engine, timers, records, sessions, first_session, *, terminal_read, verified_at, inventory):
            self.assertEqual(inventory, 'account')
            return terminal_read, remaining_budget(60)
        with patch('agentrader.application.bot_worker._monitor_sessions', side_effect=sample):
            self.assertFalse(monitor(self.engine,{})[0])
            order = dict(verified='FINISHED', child_id=7, child_pending=False, unresolved=False)
            with patch('agentrader.bot.single_evidence.read_session_evidence',
                       return_value=(4,dict(orders={'stop':order}))):
                enabled, budget = monitor(self.engine,{})
                self.assertTrue(enabled)
                self.assertGreater(budget, 40)
                enabled, budget = monitor(self.engine,{'timer'},inventory='managed')
                self.assertFalse(enabled)
                self.assertLessEqual(budget, 12)
                order['child_pending'] = True
                self.assertFalse(monitor(self.engine,{})[0])

    def test_resume_waits_for_stop_child_and_renews_only_on_the_next_worker_turn(self):
        from agentrader.bot.single_runner import SingleRunner
        draft, _ = self.plan_fixture()
        self.job('PREVIEW_PLAN', {'draft': draft})
        self.consent(self.process())
        sid = self.process(True)['result']['session_id']
        runner = SingleRunner(self.engine.plans, self.x, self.engine.limits)
        runner.manage(sid, True)
        stop = next(a for a in self.x.algos.values() if a['type']=='STOP_MARKET')
        stop.update(algoStatus='FINISHED', actualOrderId=50, updateTime=stop['updateTime']+1)
        paused = 'bot_monitor_paused:'+sid
        with self.store.db:
            self.store.db.execute('INSERT INTO control VALUES (?,?)', (paused,'true'))
        self.store.halt('V2 yönetim kontrolü başarısız; oturum uzlaştırılmalı.')
        before = list(self.x.calls)
        amount = self.x.amount
        def resume(key):
            self.job('PREVIEW_CONTROL', dict(session_id=sid, kind='RESUME_MONITOR', close_position=False), key)
            self.consent(self.process(), key+'-confirm')
            return self.process(True)
        self.assertNotEqual(resume('missing-child')['state'], 'SUCCEEDED')
        self.assertIsNotNone(self.store.db.execute('SELECT 1 FROM control WHERE name=?',(paused,)).fetchone())
        self.assertEqual(self.x.calls, before)
        self.x.orders['child'] = dict(clientOrderId='child', orderId=50, symbol=stop['symbol'],
            positionSide=stop['positionSide'], side='SELL', type='MARKET', status='EXPIRED',
            origQty=str(amount), executedQty='0', avgPrice='0', updateTime=stop['updateTime'])
        result = resume('terminal-child')
        self.assertEqual(result['state'], 'SUCCEEDED', result.get('error_code'))
        self.assertEqual(result['result']['state'], 'MONITOR_RESUMED')
        self.assertFalse(result['result']['entry_halt_cleared'])
        self.assertIsNotNone(self.store.halt_reason())
        self.assertEqual(self.x.calls, before)
        self.assertEqual(runner.manage(sid, True)['status'], 'protected')
        self.assertEqual(self.x.amount, amount)
        self.assertEqual(runner.book.state(sid), 'COMMITTED')
        self.assertEqual(len(self.x.calls), len(before)+1)
        self.assertEqual(self.x.calls[-1][2]['type'], 'STOP_MARKET')

    def test_terminal_single_web_reconciliation_without_pause(self):
        from agentrader.bot.single_runner import SingleRunner
        draft, _ = self.plan_fixture()
        self.job('PREVIEW_PLAN', {'draft': draft})
        self.consent(self.process())
        sid = self.process(True)['result']['session_id']
        session = self.store.active_session(sid)
        runner = SingleRunner(self.engine.plans, self.x, self.engine.limits)
        runner.manage(sid, True)
        stop, target = [self.x.algos[p['params']['clientAlgoId']] for p in session['protections']]
        acks = {r['clientAlgoId']: json.loads(self.store.intent(r['clientAlgoId'])['response'])
                for r in (stop,target)}
        child = self.x.request('POST', '/fapi/v1/order', dict(symbol='BTCUSDT', type='MARKET',
            side='SELL', quantity=str(self.x.amount), positionSide=stop['positionSide'],
            reduceOnly='true', newClientOrderId='native-child'))
        stop.update(algoStatus='FINISHED', actualOrderId=child['orderId'], updateTime=200)
        target.update(algoStatus='EXPIRED', actualOrderId='', updateTime=201)
        self.store.halt('V2 yönetim kontrolü başarısız; oturum uzlaştırılmalı.')
        before = list(self.x.calls)
        self.job('PREVIEW_CONTROL', dict(session_id=sid, kind='RESUME_MONITOR', close_position=False), 'closed-review')
        self.consent(self.process(), 'closed-consent')
        job = self.process(True)
        self.assertEqual(job['state'], 'SUCCEEDED', job.get('error_code'))
        self.assertEqual(job['result']['state'], 'SESSION_CLOSED')
        self.assertFalse(job['result']['entry_halt_cleared'])
        self.assertIsNotNone(self.store.halt_reason())
        self.assertEqual(self.x.calls, before)
        self.assertEqual(runner.book.state(sid), 'RELEASED')
        self.assertIsNone(self.store.db.execute('SELECT 1 FROM control WHERE name=?',
                                               ('terminal_recovery_halt:'+sid,)).fetchone())

        # Pre-fix sessions kept both original broker acknowledgements after closing.
        for cid, ack in acks.items():
            self.store.update(cid, 'NEW', ack)
        control = dict(session_id=sid, kind='RESUME_MONITOR', close_position=False)
        self.job('PREVIEW_CONTROL', control, 'legacy-stale')
        stale = self.process()
        self.consent(stale, 'legacy-stale-confirm')
        self.store.update(target['clientAlgoId'], 'EXPIRED', target)
        failed = self.process(True)
        self.assertEqual(failed['error_code'], 'REVIEW_SCOPE_CHANGED')
        self.assertEqual(self.store.intent(stop['clientAlgoId'])['state'], 'NEW')
        self.store.update(target['clientAlgoId'], 'NEW', acks[target['clientAlgoId']])
        self.job('PREVIEW_CONTROL', control, 'legacy-preview')
        review = self.process()
        self.assertEqual(review['state'], 'SUCCEEDED', review)
        self.consent(review, 'legacy-confirm')
        result = self.process(True)
        self.assertEqual(result['state'], 'SUCCEEDED', result)
        self.assertEqual(result['result']['state'], 'SINGLE_DELIVERIES_RECONCILED')
        self.assertFalse(result['result']['entry_halt_cleared'])
        self.assertTrue(self.store.halt_reason())
        self.assertEqual(self.x.calls, before)
        for row in (stop, target):
            self.assertEqual(self.store.intent(row['clientAlgoId'])['state'], row['algoStatus'])
        self.job('PREVIEW_CONTROL', control, 'legacy-repeat')
        self.assertEqual(self.process()['error_code'], 'SESSION_NOT_ACTIVE')

    def test_terminal_recovery_halt_needs_matching_generation_and_confirmed_flat_account(self):
        draft,_=self.plan_fixture()
        self.job('PREVIEW_PLAN',{'draft':draft})
        self.consent(self.process())
        sid=self.process(True)['result']['session_id']
        session=self.store.active_session(sid)
        session.update(active=False,status='CLOSED')
        self.store.save_session(session)
        db=self.store.db
        halt='V2 yönetim kontrolü başarısız; oturum uzlaştırılmalı.'
        self.store.halt(halt)
        with db:
            db.execute("UPDATE risk_reservations SET state='RELEASED' WHERE reservation_id=?",(sid,))
            db.execute("UPDATE intents SET state='FILLED'")
            db.execute("INSERT INTO control SELECT ?,CAST(rowid AS TEXT) FROM control WHERE name='halt'",
                       ('terminal_recovery_halt:'+sid,))
        control=dict(session_id=sid,kind='RESUME_MONITOR',close_position=False)
        self.job('PREVIEW_CONTROL',control,'terminal-control')
        review=self.process()
        self.assertEqual(review['result']['data']['state'],'CLOSED')
        self.assertEqual(self.store.halt_reason(),halt)
        self.consent(review,'terminal-confirm')
        with patch('agentrader.bot.v2_preflight.read_many',return_value=([],[],[])):
            result=self.process(True)
        self.assertTrue(result['result']['entry_halt_cleared'],result.get('error_code'))
        self.assertIsNone(self.store.halt_reason())
        self.job('PREVIEW_CONTROL',control,'terminal-repeat')
        self.assertEqual(self.process()['error_code'],'SESSION_NOT_ACTIVE')

    def test_control_review_expiring_during_session_validation_cannot_revoke_entry(self):
        draft,_=self.plan_fixture()
        self.job('PREVIEW_PLAN',{'draft':draft})
        self.consent(self.process())
        sid=self.process(True)['result']['session_id']
        session=self.store.active_session(sid)
        self.job('PREVIEW_CONTROL',{'session_id':sid,'kind':'HALT_ENTRY','close_position':False},'control')
        review=self.process()
        self.consent(review,'control-consent')
        expires=review['result']['expires_at']
        owned=self.engine.owned_session
        wall=[expires-1]

        def validate_then_expire(session_id):
            result=owned(session_id)
            wall[0]=expires
            return result

        with (patch.object(self.engine,'clock',side_effect=lambda:wall[0]),
              patch.object(self.engine,'owned_session',side_effect=validate_then_expire)):
            result=self.process(True)
        self.assertEqual(result['error_code'],'REVIEW_EXPIRED_OR_RISK_CHANGED')
        self.assertIsNone(self.store.db.execute('SELECT value FROM control WHERE name=?',
                                                ('entry_revoked:'+session['entry_id'],)).fetchone())

    def prepare_pending_entry_halt(self):
        draft,_=self.plan_fixture()
        draft['orderType']='LIMIT'
        self.x.limit_pending=True
        self.job('PREVIEW_PLAN',{'draft':draft})
        self.consent(self.process())
        sid=self.process(True)['result']['session_id']
        session=self.store.active_session(sid)
        entry=session['entry_id']
        self.job('PREVIEW_CONTROL',{'session_id':sid,'kind':'HALT_ENTRY','close_position':False},'control')
        review=self.process()
        self.consent(review,'control-consent')
        return sid,entry,review['result']['expires_at']

    def test_halt_entry_expiring_at_sql_write_rolls_back_before_monitor(self):
        from agentrader.bot.single_runner import SingleRunner

        sid,entry,expires=self.prepare_pending_entry_halt()
        wall=[expires-1]
        writes=[]

        def expire_at_write(sql):
            if sql.startswith('INSERT OR REPLACE INTO control') and 'entry_revoked:' in sql:
                writes.append(sql)
                wall[0]=expires

        before=list(self.x.calls)
        self.store.db.set_trace_callback(expire_at_write)
        try:
            with patch.object(self.engine,'clock',side_effect=lambda:wall[0]):
                result=self.process(True)
        finally:
            self.store.db.set_trace_callback(None)
        self.assertTrue(writes)
        self.assertEqual(self.x.calls,before)
        runner=SingleRunner(self.engine.plans,self.x,self.engine.limits)
        observed=runner.manage(sid,True)
        self.assertEqual(self.x.calls,before)
        self.assertEqual(observed['state'],'ENTRY_PENDING')
        self.assertEqual(result['error_code'],'REVIEW_EXPIRED_OR_RISK_CHANGED')
        self.assertIsNone(self.store.db.execute('SELECT value FROM control WHERE name=?',('entry_revoked:'+entry,)).fetchone())

    def test_halt_entry_committed_while_valid_can_complete_after_review_expiry(self):
        from agentrader.bot.single_runner import SingleRunner

        sid,entry,expires=self.prepare_pending_entry_halt()
        before=list(self.x.calls)
        with patch.object(self.engine,'clock',return_value=expires-1):
            result=self.process(True)
        self.assertEqual(result['state'],'SUCCEEDED')
        self.assertEqual(self.x.calls,before)
        self.assertIsNotNone(self.store.db.execute('SELECT value FROM control WHERE name=?',('entry_revoked:'+entry,)).fetchone())
        runner=SingleRunner(self.engine.plans,self.x,self.engine.limits)
        with patch.object(self.engine,'clock',return_value=expires+1):
            self.assertEqual(runner.manage(sid,True)['state'],'CLOSED')
        self.assertEqual([call[0] for call in self.x.calls[len(before):]],['DELETE'])

    def test_expired_resume_review_keeps_the_monitor_pause(self):
        from agentrader.shared.runtime import monitor_session

        draft,_=self.plan_fixture()
        self.job('PREVIEW_PLAN',{'draft':draft})
        self.consent(self.process())
        sid=self.process(True)['result']['session_id']
        paused='bot_monitor_paused:'+sid
        with self.store.db:
            self.store.db.execute('INSERT INTO control VALUES (?,?)',(paused,'true'))
        self.job('PREVIEW_CONTROL',{'session_id':sid,'kind':'RESUME_MONITOR','close_position':False},'resume')
        review=self.process()
        self.consent(review,'resume-consent')
        expires=review['result']['expires_at']
        wall=[expires-1]

        def read_baseline(*args,**kwargs):
            result=next(monitor_session(*args,**kwargs))
            wall[0]=expires
            yield result

        with (patch.object(self.engine,'clock',side_effect=lambda:wall[0]),
              patch('agentrader.shared.runtime.monitor_session',side_effect=read_baseline)):
            result=self.process(True)
        self.assertEqual(result['error_code'],'REVIEW_EXPIRED_OR_RISK_CHANGED')
        self.assertIsNotNone(self.store.db.execute('SELECT value FROM control WHERE name=?',(paused,)).fetchone())

    def test_resume_monitor_after_legacy_unlinked_cancel_reconciliation(self):
        from dataclasses import replace
        from agentrader.application.operations import operation_status
        from agentrader.bot.risk import number
        from test_position_commands import SourceCancellationTests

        fixture=SourceCancellationTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        source=fixture.fixture
        session=fixture.session
        entry=source.x.orders[fixture.entry]
        entry.update(executedQty='0.0003',status='PARTIALLY_FILLED',avgPrice='80000')
        source.x.amounts[session['symbol']]=number('.0003')
        source.x.trades.append(dict(symbol=session['symbol'],id=1,orderId=entry['orderId'],
                                    time=int(time.time()*1000),side='BUY',positionSide='BOTH',qty='.0003'))
        algos = {}
        for protection in session['protections']:
            fixture.runner._post(session, protection, owned_amount=number('.0003'))
            cid = protection['params']['clientAlgoId']
            algos[cid] = fixture.runner._review_protection(session, protection, source.x.algos[cid])
            fixture.runner._protection_journal(session).classify(number('.0003'), algos)
        prepared=source.commands.prepare(fixture.request)
        source.x.lost_ids.add(fixture.entry)
        self.assertEqual(source.commands.apply(prepared['command_id'],prepared['digest'],execute=True)['state'],'UNKNOWN')
        with source.store.db:
            source.store.db.execute('DELETE FROM position_source_cancellations WHERE command_id=?',(prepared['command_id'],))
            source.store.db.execute("UPDATE exchange_commands SET state='NOT_SENT' WHERE command_id=?",(prepared['command_id'],))
            source.store.db.execute("DELETE FROM control WHERE name LIKE 'cancel_account:%'")
            source.store.db.execute('INSERT OR REPLACE INTO control VALUES (?,?)',('bot_monitor_paused:'+session['id'],'true'))
        settings=replace(self.settings,execution_database=source.path,owner=source.owner)
        self.x=source.x
        self.engine=BotEngine(settings,self.x,source.store,RiskLimits())
        self.inbox.settings=settings
        def status():
            return operation_status(source.path,source.owner,governor_database=self.root/'rate.db')
        before=list(self.x.calls)
        self.assertGreater(status()['unresolved_record_count'],0)
        self.job('PREVIEW_CONTROL',{'session_id':session['id'],'kind':'RESUME_MONITOR','close_position':False},'blocked-preview')
        self.consent(self.process(),'blocked-consent')
        self.assertEqual(self.process(True)['error_code'],'MONITOR_UNCERTAIN_MUTATION')
        self.assertIsNotNone(source.store.db.execute('SELECT 1 FROM control WHERE name=?',('bot_monitor_paused:'+session['id'],)).fetchone())
        self.job('RECONCILE',{'command_id':prepared['command_id']},'reconcile')
        result=self.process()
        self.assertEqual(result['state'],'SUCCEEDED',result)
        self.assertEqual(result['result']['state'],'NOT_SENT')
        self.assertEqual(status()['unresolved_record_count'],0)
        self.job('PREVIEW_CONTROL',{'session_id':session['id'],'kind':'RESUME_MONITOR','close_position':False},'resume-preview')
        self.consent(self.process(),'resume-consent')
        result=self.process(True)
        self.assertEqual(result['state'],'SUCCEEDED',result)
        self.assertEqual(result['result']['state'],'MONITOR_RESUMED')
        self.assertIsNone(source.store.db.execute('SELECT 1 FROM control WHERE name=?',('bot_monitor_paused:'+session['id'],)).fetchone())
        self.assertEqual(source.x.amounts[session['symbol']],number('.0003'))
        self.assertEqual(sum(a['algoStatus']=='NEW' for a in source.x.algos.values()),2)
        self.assertEqual(fixture.runner.book.state(session['id']),'COMMITTED')
        self.assertEqual(self.x.calls,before)

    def test_grid_seed_read_failure_reports_claim_and_reviews_unsent_halt(self):
        from agentrader.application.bot_worker import monitor
        from agentrader.bot.grid_runner import GRID_OPEN_HALT
        from agentrader.shared.transport import RequestBudgetExpired
        from test_grid_runner import GridExchange
        from test_grid_plan import limits

        draft, snap = self.plan_fixture()
        draft.update(kind='GRID', entry='75725', stop='74000', target='80000',
                     grid=dict(lower='73000', upper='78000', intervals='4',
                               spacing='ARITHMETIC', budget='300', sizing='NOTIONAL'))
        snap['mark']['markPrice'] = draft['entry']
        self.x = GridExchange()
        self.engine = BotEngine(self.settings, self.x, self.store, limits())
        with patch('agentrader.bot.execution_runner.collect_flat_snapshot', return_value=snap):
            self.job('PREVIEW_PLAN', {'draft':draft})
            preview = self.process()
            self.assertEqual(preview['state'], 'SUCCEEDED', preview)
            self.consent(preview)
            with patch('agentrader.bot.execution_runner.validate_before_send', side_effect=RequestBudgetExpired('GET')):
                job = self.process(True)
            session, = self.store.sessions()
            sid = session['id']
            self.assertEqual(job['state'], 'NEEDS_REVIEW', job)
            self.assertEqual(job['result']['session_id'], sid)
            self.assertEqual(job['result']['diagnostic']['delivery_status'], 'READ_FAILED')
            self.assertEqual(json.loads(self.store.intent(session['entry_id'])['response'])['delivery_status'], 'NOT_SENT')
            self.assertEqual(self.store.halt_reason(), GRID_OPEN_HALT + ' ' + sid)
            monitor(self.engine,{})
        self.assertFalse(self.store.active_session(sid))
        control = dict(session_id=sid, kind='REVIEW_ENTRY_HALT', close_position=False)
        cid = session['entry_id']
        original = json.loads(self.store.intent(cid)['response'])
        for state, evidence in [('UNKNOWN', original), ('REJECTED', {'status':'REJECTED','executedQty':'0'}),
                                ('REJECTED', original | {'broker_observed':True})]:
            with self.subTest(state=state, evidence=evidence):
                self.store.update(cid, state, evidence)
                self.job('PREVIEW_CONTROL', control, 'negative-' + str(len(evidence)) + state)
                self.assertNotEqual(self.process()['state'], 'SUCCEEDED')
                self.assertEqual(self.store.halt_reason(), GRID_OPEN_HALT + ' ' + sid)
        self.store.update(cid, 'REJECTED', original)
        self.job('PREVIEW_CONTROL', control, 'scoped-review')
        scoped = self.process()
        self.assertEqual(scoped['state'], 'SUCCEEDED', scoped)
        self.store.halt(GRID_OPEN_HALT)
        self.consent(scoped, 'stale-scoped')
        self.assertNotEqual(self.process(True)['state'], 'SUCCEEDED')
        params = session['orders'][0]['proposal']['params']
        self.store.update(cid, 'REJECTED', params | dict(clientOrderId=cid, origQty=params['quantity'],
                                                         executedQty='0', status='REJECTED'))
        get = self.x.get
        orders = [{'clientOrderId':cid}]
        def history(path, params=None):
            if path == '/fapi/v1/allOrders':
                return list(orders)
            return get(path, params)
        with patch.object(self.x, 'get', side_effect=history):
            self.job('PREVIEW_CONTROL', control, 'legacy-visible')
            self.assertNotEqual(self.process()['state'], 'SUCCEEDED')
            orders.clear()
            self.job('PREVIEW_CONTROL', control, 'legacy-review')
            legacy = self.process()
            self.assertEqual(legacy['state'], 'SUCCEEDED', legacy)
            self.assertEqual(legacy['result']['data']['recovery']['deliveries'][cid],
                             'LEGACY_REJECTED_NO_BROKER_ACTIVITY')
            self.consent(legacy, 'legacy-consent')
            self.assertEqual(self.process(True)['result']['state'], 'ENTRY_HALT_CLEARED')
        self.assertIsNone(self.store.halt_reason())
        self.assertEqual(self.x.calls, [])

    def test_one_reviewed_close_finishes_previously_paused_grid(self):
        from dataclasses import replace
        from agentrader.application.bot_worker import monitor
        from test_grid_runner import GridRunnerTests

        fixture=GridRunnerTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        sid=fixture.start()
        cids=[p['params']['clientAlgoId'] for p in fixture.store.active_session(sid)['protections']]
        acks={cid:dict(fixture.store.intent(cid)) for cid in cids if fixture.store.intent(cid)}
        self.assertTrue(cids)
        self.assertCountEqual(acks, cids)
        self.engine=BotEngine(replace(self.settings,owner=fixture.service.owner),fixture.x,fixture.store,fixture.runner.limits)
        fixture.store.halt('operator entry halt')
        with fixture.store.db:
            fixture.store.db.execute('INSERT INTO control VALUES(?,?)', ('bot_monitor_paused:'+sid,'true'))
        self.job('PREVIEW_CONTROL',{'session_id':sid,'kind':'STOP_GRID','close_position':True},'stop-grid')
        self.consent(self.process(),'stop-grid-consent')
        result=self.process(True)
        self.assertEqual(result['result']['state'],'GRID_CLOSE_SUBMITTED')
        monitor(self.engine,{})
        self.assertFalse(fixture.store.active_session(sid))
        self.assertEqual(fixture.runner.book.state(sid),'RELEASED')
        self.assertTrue(fixture.store.halt_reason())
        for cid,ack in acks.items():
            fixture.store.update(cid,'NEW',json.loads(ack['response']))
        control=dict(session_id=sid,kind='RESUME_MONITOR',close_position=False)
        self.job('PREVIEW_CONTROL',control,'grid-terminal')
        review=self.process()
        self.assertEqual(set(review['result']['data']['deliveries']),set(acks))
        self.assertTrue(all(fixture.store.intent(cid)['state']=='NEW' for cid in acks))
        writes=list(fixture.x.calls)
        self.consent(review,'grid-terminal-consent')
        completed=self.process(True)
        self.assertEqual(completed['result'].get('state'),'GRID_DELIVERIES_RECONCILED',completed.get('error_code'))
        self.assertTrue(fixture.store.halt_reason())
        self.assertEqual(writes,fixture.x.calls)
        self.assertTrue(all(fixture.store.intent(cid)['state'] in ('EXPIRED','CANCELED') for cid in acks))

        recovery=dict(session_id=sid,kind='REVIEW_ENTRY_HALT',close_position=False)
        self.job('PREVIEW_CONTROL',recovery,'operator-halt')
        self.assertNotEqual(self.process()['state'],'SUCCEEDED')
        reason='V2 yönetim kontrolü başarısız; oturum uzlaştırılmalı.'
        fixture.store.halt(reason)
        self.job('PREVIEW_CONTROL',recovery,'closed-grid-halt')
        review=self.process()
        self.assertEqual(review['state'],'SUCCEEDED',review.get('error_code'))
        fixture.store.halt(reason)
        self.consent(review,'stale-halt-consent')
        self.assertNotEqual(self.process(True)['state'],'SUCCEEDED')
        self.assertEqual(fixture.store.halt_reason(),reason)
        self.job('PREVIEW_CONTROL',recovery,'new-halt')
        self.consent(self.process(),'new-halt-consent')
        completed=self.process(True)
        self.assertEqual(completed['result']['state'],'ENTRY_HALT_CLEARED')
        self.assertIsNone(fixture.store.halt_reason())
        self.assertEqual(writes,fixture.x.calls)

    def test_halted_paused_grid_withdraws_only_owned_openers(self):
        from dataclasses import replace
        from agentrader.application.bot_worker import monitor
        from test_grid_runner import GridRunnerTests

        fixture=GridRunnerTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        sid=fixture.start()
        engine=BotEngine(replace(self.settings,owner=fixture.service.owner),fixture.x,fixture.store,fixture.runner.limits)
        s=fixture.store.active_session(sid)
        ids={r['proposal']['params']['newClientOrderId'] for r in s['orders'] if r['kind']=='OPEN'}
        self.assertTrue(ids)
        fixture.store.halt('test halt')
        with fixture.store.db:
            fixture.store.db.execute('INSERT INTO control VALUES(?,?)',('bot_monitor_paused:'+sid,'true'))
        before=len(fixture.x.calls)
        monitor(engine,{})
        writes=fixture.x.calls[before:]
        self.assertEqual(len(writes),len(ids))
        self.assertEqual({p['orderId'] for m,path,p in writes if m=='DELETE' and path=='/fapi/v1/order'},
                         {fixture.x.orders[c]['orderId'] for c in ids})
        for cid in ids:self.assertEqual(fixture.x.orders[cid]['status'],'CANCELED')
        monitor(engine,{})
        self.assertEqual(fixture.x.calls[before:],writes)
        self.assertEqual(fixture.store.halt_reason(),'test halt')
        self.assertEqual(fixture.runner.book.state(sid),'COMMITTED')

    def test_expired_stop_grid_review_cannot_persist_a_close_decision(self):
        from dataclasses import replace
        from test_grid_runner import GridRunnerTests
        from agentrader.bot.grid_runner import GridRunner

        fixture=GridRunnerTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        sid=fixture.start()
        self.engine=BotEngine(replace(self.settings,owner=fixture.service.owner),fixture.x,fixture.store,fixture.runner.limits)
        self.job('PREVIEW_CONTROL',{'session_id':sid,'kind':'STOP_GRID','close_position':True},'stop-grid')
        review=self.process()
        self.consent(review,'stop-grid-consent')
        expires=review['result']['expires_at']
        wall=[expires-1]
        original=GridRunner._session
        before=copy.deepcopy(fixture.x.calls)

        def validate_then_expire(runner,session_id):
            result=original(runner,session_id)
            wall[0]=expires
            return result

        with (patch.object(self.engine,'clock',side_effect=lambda:wall[0]),
              patch.object(GridRunner,'_session',validate_then_expire)):
            result=self.process(True)
        self.assertEqual(result['error_code'],'REVIEW_EXPIRED_OR_RISK_CHANGED')
        self.assertEqual(fixture.store.active_session(sid)['phase'],'ACTIVE')
        self.assertEqual(fixture.x.calls,before)

    def test_live_analysis_uses_actual_compiler_and_cannot_authorize_or_create_a_plan(self):
        draft,snap=self.plan_fixture();before=copy.deepcopy(draft)
        self.job('ANALYZE_PLAN',{'draft':draft},'analytics');first=self.process()
        self.assertEqual(first['state'],'SUCCEEDED',first)
        r=first['result'];self.assertEqual(r['mark_price'],'80000')
        self.assertEqual((r['account_leverage'],r['account_margin'],r['account_position_mode']),(20,'CROSSED','one-way'))
        self.assertFalse(r['execution_authorized']);self.assertFalse(r['order_sent'])
        self.assertNotIn('review_digest',r)
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM plan_versions').fetchone()[0],0)
        snap['mark']['markPrice']='80100'
        with patch.object(self.inbox,'clock',return_value=time.time()+6):
            self.job('ANALYZE_PLAN',{'draft':draft},'analytics-changed');second=self.process()['result']
        self.assertEqual(second['mark_price'],'80100')
        self.assertNotEqual(r['target_gross'],second['target_gross'])
        self.assertEqual(draft,before);self.assertEqual(self.x.calls,[]);self.assertEqual(self.store.sessions(),[])
        self.job('CONFIRM',dict(review_id=first['job_id'],review_digest='a'*64,account_ref=self.engine.account_ref,execute_demo=True),'analytics-consent')
        self.assertEqual(self.process(True)['error_code'],'REVIEW_NOT_READY')
        self.assertEqual(self.x.calls,[])

    def test_short_geometric_grid_without_a_price_step_returns_no_estimate(self):
        draft, snap = self.plan_fixture()
        draft.update(kind='GRID', side='Short', stop='85000', target='70000',
                     grid=dict(lower='78000', upper='82000', intervals='4',
                               spacing='GEOMETRIC', budget='80', sizing='NOTIONAL'))
        filters = snap['symbol_info']['filters']
        next(rule for rule in filters if rule['filterType'] == 'PRICE_FILTER')['tickSize'] = '0'
        self.job('ANALYZE_PLAN', {'draft': draft})
        job = self.process()
        self.assertEqual(job['state'], 'SUCCEEDED', job)
        self.assertTrue(job['result']['estimate_unavailable'])
        self.assertIn('PRICE_FILTER_REJECTED', job['result']['constraints'])
        self.assertFalse(job['result']['order_sent'])

    def test_calculator_keeps_numbers_for_reported_small_grid_and_warns_about_execution(self):
        from decimal import Decimal
        draft,snap=self.plan_fixture()
        draft.update(kind='GRID',entry='63500',stop='61000',target='140000',grid=dict(lower='63000',upper='74000',intervals='4',spacing='GEOMETRIC',budget='10',sizing='NOTIONAL',upperStop='',longPercent='50'))
        draft['execution'].update(leverage='10',margin='ISOLATED')
        snap['mark']['markPrice']='65000'
        before=copy.deepcopy(snap)
        self.job('ANALYZE_PLAN',{'draft':draft},'small-grid-scenario');job=self.process()
        self.assertEqual(job['state'],'SUCCEEDED',job)
        result=job['result'];self.assertEqual(result['state'],'SCENARIO')
        self.assertTrue(result['theoretical']);self.assertEqual(Decimal(result['initial_margin']),1)
        self.assertEqual(Decimal(result['rounded_quantity']),0)
        self.assertGreater(Decimal(result['theoretical_quantity']),0)
        self.assertIn('GRID_BUDGET_TOO_SMALL',result['constraints']);self.assertIn('ACCOUNT_SETTINGS_MISMATCH',result['constraints'])
        self.assertIn('PRICE_DRIFT_EXCEEDED',result['constraints'])
        self.assertFalse(result['execution_authorized']);self.assertEqual(snap,before)
        self.job('PREVIEW_PLAN',{'draft':draft},'small-grid-actual-preflight')
        with patch('agentrader.bot.execution_runner.collect_flat_snapshot',return_value=copy.deepcopy(snap)):
            self.assertEqual(self.process()['state'],'FAILED')
        self.assertEqual(self.x.calls,[]);self.assertEqual(self.store.sessions(),[])

    def test_market_review_survives_in_range_mark_moving_across_lot_boundary(self):
        draft, snap = self.plan_fixture()
        draft['amount'] = '80.5'
        self.job('PREVIEW_PLAN', {'draft': draft})
        preview = self.process()
        self.assertEqual(preview['state'], 'SUCCEEDED', preview)
        reviewed = preview['result']['data']['preflight']['entry']['params']['quantity']
        final = copy.deepcopy(snap)
        final['mark']['markPrice'] = '80100'
        self.consent(preview)
        with patch('agentrader.bot.single_runner.SingleRunner._snapshot', side_effect=[snap, final]):
            result = self.process(True)
        self.assertEqual(result['state'], 'SUCCEEDED', result)
        self.assertEqual(result['result']['state'], 'MANAGING')
        self.assertEqual([params['type'] for method, _, params in self.x.calls if method == 'POST'],
                         ['MARKET', 'STOP_MARKET', 'TAKE_PROFIT_MARKET'])
        self.assertEqual(self.x.calls[0][2]['quantity'], reviewed)
        self.consent(preview, 'market-second-tab')
        self.assertIsNone(self.process(True))
        self.assertEqual(len(self.x.calls), 3)

    def test_late_market_price_rejection_reports_no_send_and_retires_without_halt(self):
        draft, snap = self.plan_fixture()
        self.job('PREVIEW_PLAN', {'draft': draft})
        preview = self.process()
        self.assertEqual(preview['state'], 'SUCCEEDED', preview)
        changed = copy.deepcopy(snap)
        changed['mark']['markPrice'] = '81000'
        self.consent(preview)
        with patch('agentrader.bot.single_runner.SingleRunner._snapshot', side_effect=[snap, changed]):
            result = self.process(True)
        self.assertEqual(result['state'], 'SUCCEEDED', result)
        self.assertEqual(result['result']['state'], 'NOT_SENT')
        self.assertEqual(result['result']['reason'], 'PRICE_DRIFT_EXCEEDED')
        session, = self.store.sessions()
        intent = self.store.intent(session['entry_id'])
        self.assertEqual(json.loads(intent['response'])['delivery_status'], 'NOT_SENT')
        self.assertIsNone(self.store.halt_reason())
        self.assertEqual(self.x.calls, [])
        from agentrader.bot.single_runner import SingleRunner

        runner = SingleRunner(self.engine.plans, self.x, self.engine.limits)
        self.assertNotEqual(runner.book.state(session['id']), 'RELEASED')
        self.assertEqual(runner.manage(session['id'], False)['state'], 'CLOSED')
        self.assertEqual(runner.book.state(session['id']), 'RELEASED')

    def test_unchanged_limit_order_survives_in_tolerance_mark_valuation_change(self):
        draft,snap=self.plan_fixture();draft['orderType']='LIMIT'
        self.job('PREVIEW_PLAN',{'draft':draft});p=self.process()
        self.assertEqual(p['state'],'SUCCEEDED',p)
        snap['mark']['markPrice']='80100';self.consent(p)
        from types import SimpleNamespace
        result=process_bot_once(self.inbox,execute=True,factory=self.factory,readiness=SimpleNamespace(admit=lambda *a,**kw: None))
        self.assertEqual(result['state'],'SUCCEEDED',result)
        self.assertEqual(result['result']['state'], 'ENTRY_SUBMITTED')
        self.assertTrue(self.x.calls)
        self.assertEqual([p['type'] for method, _, p in self.x.calls if method == 'POST'], ['LIMIT'])
        entry, = self.x.orders.values()
        self.assertEqual(entry['price'], draft['entry'])
        self.assertEqual(entry['status'], 'FILLED')
        self.consent(p, 'second-tab')
        self.assertIsNone(self.process(True))

    def test_new_post_only_review_preserves_exact_limit_through_confirm(self):
        self.check_resting_limit({'tif':'GTX'}, 'GTX')

    def test_default_limit_preserves_exact_price_through_confirm(self):
        from agentrader.application.bot_worker import monitor
        cid = self.check_resting_limit(None, 'GTC')
        monitor(self.engine, {})
        self.job('PREVIEW_COMMAND', dict(operation='CANCEL_SELECTED_ORDERS', scope={'symbol':'BTCUSDT'},
            parameters=dict(include_foreign=False, targets=[dict(namespace='NORMAL', client_id=cid)])), 'cancel-preview')
        self.consent(self.process(), 'cancel-limit')
        self.assertEqual(self.process(True)['result']['state'], 'APPLIED')
        monitor(self.engine, {})
        self.assertEqual(self.x.orders[cid]['status'], 'CANCELED')
        plan, = self.engine.snapshot('BTCUSDT')['plans']
        self.assertEqual(plan['canceled_entry']['reason'], 'OPERATOR')

    def check_resting_limit(self, options, tif):
        from types import SimpleNamespace
        draft, snap = self.plan_fixture()
        self.x.limit_pending = True
        draft.update(orderType='LIMIT', entry='79000')
        if options:
            draft['options'] = options
        self.job('PREVIEW_PLAN', {'draft':draft})
        p = self.process()
        self.assertEqual(p['state'], 'SUCCEEDED', p)
        self.consent(p)
        result = process_bot_once(self.inbox, execute=True, factory=self.factory,
                                  readiness=SimpleNamespace(admit=lambda *a,**kw: None))
        self.assertEqual(result['state'], 'SUCCEEDED', result)
        order, = [p for method, _, p in self.x.calls if method == 'POST']
        self.assertEqual((order['timeInForce'],order['price']), (tif,'79000'))
        resting, = self.x.orders.values()
        self.assertEqual((resting['status'], resting['clientOrderId']), ('NEW', order['newClientOrderId']))
        self.assertEqual(self.x.amount, 0)
        self.assertEqual(self.store.intent(resting['clientOrderId'])['state'], 'NEW')
        return resting['clientOrderId']

    def test_single_session_write_failure_leaves_no_approval_or_symbol_lock(self):
        draft, _ = self.plan_fixture()
        self.job('PREVIEW_PLAN', {'draft':draft})
        review = self.process()
        plan_id = review['result']['payload']['plan_id']
        self.consent(review)
        create = self.store.create_session
        observed = []

        def fail_after_insert(session, *, _db):
            create(session, _db=_db)
            observed.append((_db.in_transaction,self.engine.plans.row(_db,plan_id,1)['state']))
            raise ValueError('synthetic opening failure')

        with patch.object(self.store,'create_session',side_effect=fail_after_insert) as insert:
            result = self.process(True)
        insert.assert_called_once()
        self.assertEqual(observed,[(True,'EXECUTING')])
        self.assertEqual(result['state'],'NEEDS_REVIEW')
        self.assertEqual(self.engine.plans.show(plan_id,1)['state'],'PENDING_APPROVAL')
        self.assertEqual(self.x.calls,[])
        self.assertEqual(self.store.sessions(),[])
        for table in ('plan_slots','plan_actions','risk_reservations'):
            self.assertFalse(self.store.db.execute(f'SELECT 1 FROM {table}').fetchone())

    def test_final_runner_snapshot_cannot_change_reviewed_quantity_before_post(self):
        draft,snap=self.plan_fixture();draft['amount']='800'
        self.job('PREVIEW_PLAN',{'draft':draft});p=self.process()
        self.assertEqual(p['state'],'SUCCEEDED',p)
        changed = copy.deepcopy(snap)
        for f in changed['symbol_info']['filters']:
            if f['filterType'] in ('LOT_SIZE', 'MARKET_LOT_SIZE'):
                f.update(minQty='0.001', stepSize='0.001')
        self.consent(p)
        with patch('agentrader.bot.single_runner.SingleRunner._snapshot',return_value=changed):
            result=self.process(True)
        self.assertEqual(result['error_code'],'PLAN_PREFLIGHT_CHANGED',result)
        self.assertEqual(self.x.calls,[])
        self.assertEqual(self.store.sessions(),[])
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM plan_slots').fetchone()[0],0)

    def test_copied_mark_tick_rejection_is_specific_and_aligned_limit_can_be_reviewed(self):
        draft,snap=self.plan_fixture()
        draft.update(orderType='LIMIT',entry='80000.73876812')
        self.job('PREVIEW_PLAN',{'draft':draft},'off-tick-limit')
        rejected=self.process()
        self.assertEqual(rejected['result']['diagnostic']['reason'],'PRICE_FILTER_REJECTED')
        self.job('ANALYZE_PLAN',{'draft':draft},'off-tick-analysis')
        self.assertIn('PRICE_FILTER_REJECTED',self.process()['result']['constraints'])
        draft['entry']='80000.7'
        self.job('PREVIEW_PLAN',{'draft':draft},'aligned-limit')
        self.assertEqual(self.process()['state'],'SUCCEEDED')
        self.assertEqual(self.x.calls,[])
        self.assertEqual(self.store.sessions(),[])

    def test_preflight_reasons_follow_real_account_and_risk_rejections_without_posts(self):
        from dataclasses import replace
        from decimal import Decimal
        cases = [
            ('ACCOUNT_MODE_MISMATCH', lambda s: s.update(position_mode='hedge'), None),
            ('ACCOUNT_SETTINGS_MISMATCH', lambda s: s['settings'].update(leverage=5), None),
            ('SNAPSHOT_STALE', lambda s: s.update(observed_at=1), None),
            ('SYMBOL_NOT_TRADING', lambda s: s['symbol_info'].update(status='BREAK'), None),
            ('ORDER_TYPE_UNSUPPORTED', lambda s: s['symbol_info'].update(orderTypes=[]), None),
            ('SYMBOL_FILTERS_UNVERIFIED', lambda s: s['symbol_info'].update(filters=[]), None),
            ('CONTRACT_UNSUPPORTED', lambda s: s['symbol_info'].update(quoteAsset='USDC'), None),
            ('SNAPSHOT_STALE', lambda s: s['mark'].update(symbol='OTHER'), None),
            ('BRACKETS_UNVERIFIED', lambda s: s.update(brackets=[]), None),
            ('BRACKET_LIMIT', lambda s: s['brackets'][0].update(initialLeverage=1), None),
            ('COLLATERAL_INSUFFICIENT', lambda s: s.update(collateral='0.001'), None),
            ('DAILY_LOSS_LIMIT', lambda s: s.update(daily_loss='99999'), RiskLimits(max_daily_loss=Decimal('25'))),
            ('NOTIONAL_LIMIT', lambda s: None, replace(RiskLimits(),max_notional=Decimal('1'))),
        ]
        for index,(reason,change,limits) in enumerate(cases):
            with self.subTest(reason=reason):
                draft,snap=self.plan_fixture();change(snap)
                if limits:self.engine.limits=limits
                self.job('PREVIEW_PLAN',{'draft':draft},'rejection-'+str(index))
                result=self.process()
                self.assertEqual(result['state'],'FAILED',result)
                self.assertEqual(result['error_code'],'BOT_VALIDATION_OR_PREFLIGHT_REJECTED')
                self.assertEqual(result['result']['diagnostic'],dict(category='PREFLIGHT',reason=reason,correlation_id=result['job_id']))
                self.assertEqual(self.x.calls,[])
                self.assertEqual(self.store.sessions(),[])

    def test_monitor_slack_is_only_for_reads_and_reviewed_single_entries(self):
        from agentrader.application.bot_worker import active_job_budget
        def budget(action='PREVIEW_PLAN', **kwargs):
            options = dict(slack=10, ready=True, protecting=False, timers={}, timer_budget=None)
            return active_job_budget(action, **(options | kwargs))
        for action in ('SNAPSHOT', 'ANALYZE_PLAN', 'PREVIEW_PLAN', 'PREVIEW_PLAN_AUTHORIZATION'):
            self.assertEqual(budget(action), 8)
        self.assertEqual(budget(slack=4.5), 4.5)
        for action in ('CONFIRM', 'RECONCILE', 'PREVIEW_COMMAND'):
            self.assertEqual(budget(action), 3)
        self.assertEqual(budget('CONFIRM',single_review=True,slack=6),6)
        self.assertEqual(budget('CONFIRM',single_review=True,protecting=True),3)
        self.assertEqual(budget('CONFIRM',single_review=True,ready=False),3)
        self.assertEqual(budget('CONFIRM',single_review=True,timers={'timer':1}),3)
        self.assertEqual(budget(protecting=True), 3)
        self.assertEqual(budget(ready=False), 3)
        self.assertEqual(budget(timers={'timer':1}, timer_budget=1.5), 1.5)

    def test_preview_explains_expired_read_budget_without_sending_orders(self):
        from agentrader.shared.transport import RequestBudgetExpired
        draft, _ = self.plan_fixture()
        self.job('PREVIEW_PLAN', {'draft': draft}, 'preview-read-budget')
        with patch.object(self.engine, 'perform', side_effect=RequestBudgetExpired('GET')):
            result = self.process()
        diagnostic = result['result']['diagnostic']
        self.assertEqual(diagnostic['reason'], 'READ_BUDGET_EXPIRED')
        self.assertEqual(diagnostic['delivery_status'], 'READ_FAILED')
        self.assertEqual(self.x.calls, [])

    def test_rejection_diagnostics_never_expose_exception_text_or_relabel_confirmations(self):
        from agentrader.bot.preflight_errors import PreflightRejection
        draft,_=self.plan_fixture()
        for index,exc in enumerate((ValueError('secret-account-details'),PreflightRejection('ACCOUNT_MODE_MISMATCH','secret-account-details'))):
            self.job('PREVIEW_PLAN',{'draft':draft},'private-'+str(index))
            with patch.object(self.engine,'perform',side_effect=exc):result=self.process()
            self.assertNotIn('secret-account-details',json.dumps(result))
            if type(exc) is ValueError:self.assertNotIn('reason',result['result']['diagnostic'])
        review=self.preview();self.consent(review,'confirm-private')
        with patch.object(self.engine,'perform',side_effect=PreflightRejection('DAILY_LOSS_LIMIT','private')):result=self.process(True)
        self.assertEqual(result['state'],'NEEDS_REVIEW')
        self.assertEqual(result['result']['diagnostic']['reason'],'DAILY_LOSS_LIMIT')
        self.assertNotIn('private',json.dumps(result['result']))
        self.assertIsNone(result['result'].get('delivery_status'))
        self.assertEqual(self.x.calls,[])

    def test_saved_plan_is_pending_without_account_reads_or_authority(self):
        draft,_=self.plan_fixture();self.job('SAVE_PLAN',{'draft':draft});r=self.process()
        self.assertEqual(r['state'],'SUCCEEDED',r);self.assertEqual(r['result']['state'],'PENDING_APPROVAL')
        self.assertEqual(self.x.calls,[]);self.assertEqual(self.store.sessions(),[])
        self.assertNotIn('authorization_token',json.dumps(r))

    def test_batch_plan_authorization_does_not_open_or_send(self):
        draft,_=self.plan_fixture();self.job('PREVIEW_PLAN_AUTHORIZATION',{'draft':draft});p=self.process()
        self.assertEqual(p['state'],'SUCCEEDED',p);self.assertTrue(p['result']['payload']['authorize_only'])
        self.consent(p);r=self.process(True)
        self.assertEqual(r['state'],'SUCCEEDED',r);self.assertEqual(r['result']['state'],'AUTHORIZED')
        self.assertFalse(r['result']['order_sent']);self.assertEqual(self.x.calls,[]);self.assertEqual(self.store.sessions(),[])

    def test_worker_once_marks_itself_stopped_and_does_not_execute_by_default(self):
        from agentrader.application.bot_worker import run_bot_worker
        from agentrader.shared.locking import execution_lock
        self.job('CONTEXT',{})
        with patch('agentrader.application.bot_worker.execution_lock',side_effect=lambda path=None:execution_lock(path or self.root/'runtime.lock')):
            result=run_bot_worker(self.settings,once=True,factory=self.factory)
        self.assertEqual(result['state'],'SUCCEEDED');self.assertFalse(self.inbox.status()['execution_enabled'])
        self.assertEqual(self.inbox.status()['worker'],'NOT_READY');self.assertEqual(self.x.calls,[])

    def test_snapshot_returns_projected_account_and_never_places_orders(self):
        from test_v2_preflight import SnapshotExchange
        x=SnapshotExchange();x.config=self.x.config
        x.data['/fapi/v3/account']['apiKey']='must-not-leak'
        self.engine=BotEngine(self.settings,x,self.store,RiskLimits())
        self.job('SNAPSHOT',{'symbol':'BTCUSDT'});r=self.process()
        self.assertEqual(r['state'],'SUCCEEDED',r);self.assertNotIn('must-not-leak',json.dumps(r))
        self.assertEqual(r['result']['positions'],[]);self.assertFalse(r['result']['atomic_snapshot'])
        self.assertEqual(r['result']['symbol'], 'BTCUSDT')
        self.assertFalse(self.store.intents())
        self.assertFalse(self.store.sessions())

    def test_snapshot_mark_and_position_metrics_use_verified_exchange_fields(self):
        from test_v2_preflight import SnapshotExchange
        x=SnapshotExchange();x.config=self.x.config
        x.data['/fapi/v3/positionRisk']=[dict(symbol='BTCUSDT',positionAmt='1',positionSide='LONG',markPrice='100',liquidationPrice='80',positionInitialMargin='50',unRealizedProfit='20')]
        self.engine=BotEngine(self.settings,x,self.store,RiskLimits(),clock=lambda:1000)
        self.job('SNAPSHOT',{'symbol':'BTCUSDT'},'fresh-mark');r=self.process()['result']
        self.assertEqual(r['mark']['price'],'80000')
        p=r['positions'][0]
        self.assertEqual(p['liquidationPrice'],'80');self.assertEqual(p['analytics']['roe_percent'],'40.0')
        self.assertEqual(p['analytics']['liquidation_distance_percent'],'20.0')
        x.data['/fapi/v1/premiumIndex']['time']=1
        self.job('SNAPSHOT',{'symbol':'BTCUSDT'},'old-mark');r=self.process()['result']
        self.assertIsNone(r['mark'])
        self.assertEqual(r['positions'][0]['liquidationPrice'],'80')

    def test_inbox_rejects_bad_schema_or_non_explicit_consent(self):
        for action,p in [('POST',{}),('SNAPSHOT',{'symbol':'BTCUSDT','url':'https://bad'}),('CONFIRM',{'review_id':'job-'+'a'*40,'review_digest':'b'*64,'account_ref':'c'*64,'execute_demo':False})]:
            with self.subTest(action=action),self.assertRaises(BotError):self.job(action,p)

    def test_legacy_store_is_not_silently_rebound(self):
        path=self.root/'legacy.db'
        with closing(sqlite3.connect(path)) as db,db:db.execute('CREATE TABLE control(name TEXT,value TEXT)')
        before=path.read_bytes()
        with self.assertRaisesRegex(BotError,'UNVERIFIED'):verified_store(path)
        self.assertEqual(path.read_bytes(),before)

    def test_result_integrity_is_checked_before_show_or_consent(self):
        p=self.preview()
        with closing(sqlite3.connect(self.settings.application_database)) as db,db:db.execute("UPDATE app_bot_jobs SET result='{}' WHERE job_id=?",(p['job_id'],))
        with self.assertRaisesRegex(BotError,'INTEGRITY'):self.inbox.show(p['job_id'])
        self.consent(p)
        failed = self.process(True)
        self.assertEqual((failed['state'], failed['error_code']), ('FAILED', 'BOT_RESULT_INTEGRITY'))
        self.assertEqual(self.x.calls, [])
        self.assertEqual(self.inbox.status()['queue']['pending'], 0)

    def test_http_requires_user_auth_and_only_queues_without_loading_credentials(self):
        from fastapi.testclient import TestClient
        from agentrader.api.app import create_app
        with patch('agentrader.shared.config.Config.load',side_effect=AssertionError('HTTP credential load')):
            with TestClient(create_app(self.settings),base_url='http://127.0.0.1') as client:
                self.assertEqual(client.get('/api/bot/status').status_code,401)
                headers={'Authorization':'Bearer '+'a'*40}
                self.assertEqual(client.get('/api/bot/status',headers=headers).status_code,200)
                r=client.post('/api/bot/jobs',headers=headers,json=dict(request_id='http-one',action='CONTEXT',payload={}))
                self.assertEqual(r.status_code,202);self.assertEqual(r.json()['state'],'PENDING')
                self.assertEqual(client.post('/api/bot/jobs',headers=headers|{'Origin':'http://evil.invalid'},json={}).status_code,403)

    def test_local_auto_login_requires_explicit_mode_loopback_and_same_origin(self):
        from dataclasses import replace
        from fastapi.testclient import TestClient
        from agentrader.api.app import create_app
        settings=replace(self.settings,local_auto_login=True)
        with TestClient(create_app(settings),base_url='http://127.0.0.1',client=('127.0.0.1',50123)) as client:
            self.assertTrue(client.get('/api/session').json()['local_auto_login'])
            self.assertEqual(client.post('/api/session').status_code,401)
            headers={'Sec-Fetch-Site':'same-origin','X-Agentrader-Local-Session':'1'}
            self.assertEqual(client.post('/api/session',headers=headers|{'Origin':'http://evil.invalid'}).status_code,403)
            self.assertEqual(client.post('/api/session',headers=headers).status_code,200)
            self.assertEqual(client.get('/api/bot/status').status_code,200)


class TerminalPlanCompilerTests(unittest.TestCase):
    def draft(self):return dict(symbol='BTCUSDT',side='Long',kind='SINGLE',entry='90000',stop='88000',target='94000',amount='100')

    def test_budget_and_target_shares_remain_decimal(self):
        d=self.draft();d['targets']=[dict(price='94000',percent='33.3'),dict(price='95000',percent='66.7')]
        p=make_plan(d,'id',time.time());self.assertEqual(p['sizing'],dict(kind='NOTIONAL',amount='100',currency='USDT'));self.assertEqual(p['targets'][0]['fraction'],'0.333')
        self.assertEqual(p['targets'][1]['fraction'], '0.667')

    def test_reviewed_entry_window(self):
        from datetime import datetime
        for kind in ('SINGLE', 'GRID', 'NEUTRAL'):
            draft = self.draft() | {'kind': kind}
            if kind != 'SINGLE':
                draft['grid'] = dict(lower='89000', upper='91000', upperStop='92000',
                                     intervals='4', spacing='ARITHMETIC', sizing='NOTIONAL',
                                     budget='220', longPercent='50')
            for selection, seconds in (({}, 300), ({'entryWindowMinutes': 5}, 300),
                                       ({'entryWindowMinutes': 60}, 3600)):
                with self.subTest(kind=kind, selection=selection):
                    plan = make_plan(draft | selection, 'fixed', 2000000000)
                    elapsed = datetime.fromisoformat(plan['expires_at']) - datetime.fromisoformat(plan['created_at'])
                    self.assertEqual(elapsed.total_seconds(), seconds)
            for invalid in (0, 6, 61, True, '60', 60.0, None):
                with self.assertRaisesRegex(BotError, 'INVALID_ENTRY_WINDOW'):
                    make_plan(draft | {'entryWindowMinutes': invalid}, 'fixed', 2000000000)

    def test_created_time_never_rounds_into_the_future_on_an_unchanged_clock(self):
        from datetime import datetime
        now=2000000000.1234567
        p=make_plan(self.draft(),'fixed-clock',now)
        self.assertLessEqual(datetime.fromisoformat(p['created_at']).timestamp(),now)
        self.assertGreater(datetime.fromisoformat(p['expires_at']).timestamp(),now+299)

    def test_price_match_retains_reference_but_is_an_explicit_order_option(self):
        d=self.draft();d['options']=dict(tif='IOC',stp='',priceMatch='QUEUE',expires='')
        p=make_plan(d,'id',time.time());self.assertEqual(p['entry']['order_options']['price_match'],'QUEUE')
        self.assertEqual(p['entry']['reference_price'], d['entry'])
        self.assertEqual(p['entry']['order_options']['time_in_force'], 'IOC')

    def test_gtd_requires_utc_epoch_not_server_local_time(self):
        d=self.draft();d['options']=dict(tif='GTD',stp='',expires='2099-01-01T00:00')
        with self.assertRaisesRegex(BotError,'GTD_UTC'):make_plan(d,'id',time.time())
        d['options']['expires_ms'] = 4070908800000
        plan = make_plan(d, 'id', time.time())
        self.assertEqual(plan['entry']['order_options']['good_till_date'], 4070908800000)
