"""Normal authenticated HTTP -> inbox -> real runner, isolated fake exchange only."""
from dataclasses import replace
from decimal import Decimal
import sys
from pathlib import Path
import unittest
from unittest.mock import Mock

from fastapi.testclient import TestClient
from agentrader.api.app import create_app
from agentrader.application.bot_worker import process_bot_once
# The shared fixtures use sibling imports, as in unittest discovery with -s tests.
if __package__:
    sys.path.append(str(Path(__file__).resolve().parent))
import test_bot_terminal as terminal_fixture


class BetaFlowTests(unittest.TestCase):
    def setUp(self):
        self.fixture = terminal_fixture.BotTerminalTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.settings = replace(self.fixture.settings, public_origin='https://beta.example.com')
        self.client = self.enterContext(TestClient(create_app(self.settings, market=Mock(), hub=Mock()),
                                                   base_url=self.settings.public_origin))
        self.assertEqual(self.client.post('/api/session', headers={
            'Authorization':'Bearer '+self.settings.token}).status_code, 200)

    def submit(self, action, payload, rid):
        response = self.client.post('/api/bot/jobs', json=dict(request_id=rid,action=action,payload=payload))
        self.assertIn(response.status_code,(200,202),response.text)
        return response.json()

    def process(self, execute=False):
        return process_bot_once(self.fixture.inbox, execute=execute, factory=self.fixture.factory)

    def preview(self):
        draft, _ = self.fixture.plan_fixture()
        job = self.submit('PREVIEW_PLAN', {'draft':draft}, 'preview')
        self.assertEqual(self.process()['state'],'SUCCEEDED')
        value = self.client.get('/api/bot/jobs/'+job['job_id']).json()
        self.assertEqual(self.fixture.x.calls,[])
        result = value['result']
        self.reviewed_quantity = Decimal(result['data']['preflight']['entry']['params']['quantity'])
        # 80 USDT / (80000 * 1.005), rounded down to the 0.0001 lot step.
        self.assertEqual(self.reviewed_quantity, Decimal('.0009'))
        return dict(review_id=job['job_id'],review_digest=result['review_digest'],
                    account_ref=result['account_ref'],execute_demo=True)

    def confirmation_summary(self, jid):
        response = self.client.get('/api/bot/jobs?summary=true')
        self.assertEqual(response.status_code, 200)
        row, = [r for r in response.json()['jobs'] if r['action'] == 'CONFIRM']
        self.assertEqual(row['job_id'], jid)
        self.assertFalse(row['automatic_resend'])
        self.assertFalse(row['result_loaded'])
        self.assertIsNone(row['result'])
        return row

    def assert_single_fill(self):
        entry, = self.fixture.x.orders.values()
        self.assertEqual((entry['symbol'], entry['side'], entry['status']), ('BTCUSDT', 'BUY', 'FILLED'))
        self.assertEqual(Decimal(entry['executedQty']), self.reviewed_quantity)
        self.assertEqual(self.fixture.x.amount, self.reviewed_quantity)
        return entry['clientOrderId']

    def test_preview_confirm_duplicate_reconnect_and_summary_follow_real_runner(self):
        consent = self.preview()
        lookup = '/api/bot/reviews/' + consent['review_id'] + '/confirmation'
        self.assertEqual(self.client.get(lookup).status_code, 404)
        first = self.submit('CONFIRM',consent,'confirm')
        self.assertEqual(self.client.get(lookup).json()['job_id'], first['job_id'])
        outcome = self.process(True)
        self.assertEqual(outcome['state'],'SUCCEEDED',outcome)
        self.assertTrue(self.fixture.store.sessions())
        count = len(self.fixture.x.calls)
        second = self.submit('CONFIRM',consent,'second-tab')
        self.assertEqual(first['job_id'],second['job_id'])
        self.assertIsNone(self.process(True))
        self.assertEqual(len(self.fixture.x.calls),count)
        self.client.delete('/api/session')
        self.assertEqual(self.client.get('/api/bot/jobs').status_code,401)
        self.client.post('/api/session',headers={'Authorization':'Bearer '+self.settings.token})
        job = self.client.get('/api/bot/jobs/'+first['job_id']).json()
        self.assertEqual(job['state'],'SUCCEEDED')
        self.assertEqual(len(self.fixture.x.calls),count)
        self.assertEqual(self.confirmation_summary(first['job_id'])['state'], 'SUCCEEDED')
        self.assertEqual(job['result']['state'], 'MANAGING')
        self.assertCountEqual([a['type'] for a in self.fixture.x.algos.values()],
                              ['STOP_MARKET', 'TAKE_PROFIT_MARKET'])
        session, = self.fixture.store.sessions()
        self.assertEqual(session['entry_id'], self.assert_single_fill())

    def test_worker_waits_for_each_acknowledged_protection_without_resending(self):
        from agentrader.application.bot_worker import run_bot_worker
        from agentrader.application.worker_readiness import WorkerReadiness
        from agentrader.shared.errors import ExchangeError
        import time

        consent = self.preview()
        f = self.fixture
        read, misses = f.x.get, {}

        def delayed(path, params=None):
            row = read(path, params)
            if path.endswith('/algoOrder'):
                keys = misses.setdefault(row['clientAlgoId'], [])
                if len(keys) < 2:
                    keys.append(next(iter(params)))
                    raise ExchangeError('not indexed', -2013, 400, delivery_status='READ_FAILED')
            return row

        f.x.get = delayed
        self.submit('CONFIRM', consent, 'confirm')
        for pending in (1, 2, 0):
            run_bot_worker(f.settings, execute=True, once=True, factory=f.factory)
            self.assert_single_fill()
            self.assertFalse(f.store.halt_reason())
            blockers = WorkerReadiness().financial_blockers(f.engine, time.time())
            self.assertEqual(blockers, ['PROTECTION_REQUIRED'] if pending else [])
            self.assertEqual(len(misses), pending or 2)
        self.assertEqual(f.store.sessions()[0]['status'], 'PROTECTED')
        posts = [p for m, path, p in f.x.calls if m == 'POST' and path.endswith('/algoOrder')]
        self.assertEqual([p['type'] for p in posts], ['STOP_MARKET', 'TAKE_PROFIT_MARKET'])
        for p in posts:
            self.assertEqual(misses[p['clientAlgoId']], ['clientAlgoId', 'algoId'])

    def test_running_confirmation_on_restart_is_never_automatically_replayed(self):
        consent = self.preview()
        job = self.submit('CONFIRM',consent,'confirm')
        self.fixture.inbox.claim()
        self.fixture.inbox.recover()
        self.assertEqual(self.client.get('/api/bot/jobs/'+job['job_id']).json()['state'],'NEEDS_REVIEW')
        self.assertEqual(self.confirmation_summary(job['job_id'])['state'], 'NEEDS_REVIEW')
        self.assertFalse(self.fixture.store.intents())
        self.assertFalse(self.fixture.store.sessions())
        self.assertIsNone(self.process(True))
        self.assertEqual(self.fixture.x.calls,[])

    def test_lost_exchange_response_does_not_become_second_http_order(self):
        consent = self.preview()
        job = self.submit('CONFIRM',consent,'confirm')
        self.fixture.x.timeout = True
        self.process(True)
        entry_calls = lambda: [c for c in self.fixture.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/order']
        self.assertEqual(len(entry_calls()),1)
        self.submit('CONFIRM',consent,'retry-after-timeout')
        self.assertIsNone(self.process(True))
        self.assertEqual(len(entry_calls()),1)
        value = self.client.get('/api/bot/jobs/'+job['job_id']).json()
        self.assertEqual(value['state'],'NEEDS_REVIEW')
        self.assertEqual(value['result']['diagnostic']['delivery_status'],'UNKNOWN')
        row = self.confirmation_summary(job['job_id'])
        entry_id = self.assert_single_fill()
        self.assertEqual(self.fixture.store.intent(entry_id)['state'], 'UNKNOWN')
        self.assertEqual((row['state'], row['delivery_status']), ('NEEDS_REVIEW', 'UNKNOWN'))

    def test_authenticated_preview_and_consent_cannot_enable_readonly_worker(self):
        consent = self.preview()
        self.submit('CONFIRM',consent,'confirm')
        self.assertEqual(self.process()['error_code'],'BOT_WORKER_READ_ONLY')
        self.assertIsNone(self.process(True))
        self.assertEqual(self.fixture.store.intents(), [])
        self.assertEqual(self.fixture.store.sessions(), [])
        self.assertEqual(self.fixture.x.calls,[])
