"""Normal authenticated HTTP -> inbox -> real runner, isolated fake exchange only."""
from dataclasses import replace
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
        return dict(review_id=job['job_id'],review_digest=result['review_digest'],
                    account_ref=result['account_ref'],execute_demo=True)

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
        self.assertEqual(self.client.get('/api/bot/jobs?summary=true').status_code,200)

    def test_running_confirmation_on_restart_is_never_automatically_replayed(self):
        consent = self.preview()
        job = self.submit('CONFIRM',consent,'confirm')
        self.fixture.inbox.claim()
        self.fixture.inbox.recover()
        self.assertEqual(self.client.get('/api/bot/jobs/'+job['job_id']).json()['state'],'NEEDS_REVIEW')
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

    def test_authenticated_preview_and_consent_cannot_enable_readonly_worker(self):
        consent = self.preview()
        self.submit('CONFIRM',consent,'confirm')
        self.assertEqual(self.process()['error_code'],'BOT_WORKER_READ_ONLY')
        self.assertEqual(self.fixture.x.calls,[])
