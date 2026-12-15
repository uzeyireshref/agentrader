"""Worker-owned result recovery and readiness fault isolation at the inbox boundary."""
from contextlib import closing
import json
import sqlite3
import time
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from agentrader.api.app import create_app
from agentrader.application.bot_engine import BotEngine
from agentrader.application.bot_inbox import BotInbox, READINESS_STORAGE_UNAVAILABLE
from agentrader.application.bot_worker import run_bot_worker
from agentrader.shared.errors import ExchangeError
import test_bot_terminal as terminal_fixtures
from test_cancel_scope_commands import CancelExchange


class EndTurns(Exception):
    pass


@pytest.fixture
def terminal():
    case = terminal_fixtures.BotTerminalTests()
    case.setUp()
    try:
        yield case
    finally:
        case.doCleanups()


def worker(case, sleep, **kwargs):
    with pytest.raises(EndTurns):
        run_bot_worker(case.settings, execute=True, factory=case.factory, sleep=sleep, **kwargs)


@pytest.mark.parametrize('delivery', ['APPLIED', 'REJECTED', 'UNKNOWN'])
def test_result_write_recovery_never_replays_confirmed_job(terminal, delivery):
    case = terminal
    reviewed = case.preview()
    jid = case.consent(reviewed)['job_id']
    followup = case.job('CONTEXT', {}, 'another')['job_id']
    command = reviewed['result']['payload']['command_id']
    case.x.reject = delivery == 'REJECTED'
    if delivery == 'UNKNOWN':
        def lose_response(*request):
            case.x.calls.append(request)
            raise ExchangeError('synthetic lost acknowledgment', delivery_status='UNKNOWN')
        case.x.request = lose_response

    observed = []
    original = case.engine.perform
    with closing(sqlite3.connect(case.settings.application_database)) as writer:
        def perform(inbox, job, execute):
            result = original(inbox, job, execute)
            if job['job_id'] == jid:
                assert result['state'] == delivery
                assert inbox.show(jid)['state'] == 'RUNNING'
                writer.execute('BEGIN IMMEDIATE')
            return result

        def between_turns(_):
            observed.append((case.inbox.show(jid)['state'], case.inbox.show(followup)['state']))
            assert len(case.x.calls) == 1
            if len(observed) == 2:
                # Two bounded attempts, including the next owner turn, failed.
                writer.rollback()
            if len(observed) == 4:
                raise EndTurns()

        with patch.object(case.engine, 'perform', side_effect=perform) as calls:
            worker(case, between_turns)
            assert [entry.args[1]['job_id'] for entry in calls.call_args_list] == [jid, followup]

    assert observed == [('RUNNING', 'PENDING'), ('RUNNING', 'PENDING'),
                        ('SUCCEEDED', 'PENDING'), ('SUCCEEDED', 'SUCCEEDED')]
    done = case.inbox.show(jid)
    assert done['result']['state'] == delivery and not done['automatic_resend']
    assert done['timing']['finished_at'] is not None
    assert case.engine.commands.show(command)['state'] == delivery
    with closing(sqlite3.connect(case.settings.application_database)) as db:
        assert db.execute('SELECT result_state FROM app_bot_job_outcomes WHERE job_id=?', (jid,)).fetchall() == [(delivery,)]
    restarted = run_bot_worker(case.settings, execute=True, once=True, factory=case.factory)
    assert restarted is None and len(case.x.calls) == 1
    assert case.inbox.show(jid) == done
    assert case.x.leverage == (20 if delivery == 'APPLIED' else 10)
    assert case.x.calls == [('POST', '/fapi/v1/leverage', {'symbol': 'BTCUSDT', 'leverage': 20})]
    if delivery == 'UNKNOWN':
        assert 'FINANCIAL_DELIVERY_UNCERTAIN' in case.inbox.status()['readiness']['reasons']


def test_running_age_cannot_transfer_ownership_or_override_restart(terminal):
    inbox = terminal.inbox
    jid = terminal.job('CONTEXT', {}, 'claim')['job_id']
    claim = inbox.claim()
    assert claim['job_id'] == jid
    later = BotInbox(terminal.settings, clock=lambda: time.time()+40)
    assert later.queue_delayed() and inbox.claim() is None
    assert inbox.finish(jid, result={'stale': True}, claimed_at=claim['updated_at']+1)['state'] == 'RUNNING'
    run_bot_worker(terminal.settings, once=True, factory=terminal.factory)
    interrupted = inbox.show(jid)
    assert interrupted['state'] == 'NEEDS_REVIEW' and interrupted['error_code'] == 'WORKER_INTERRUPTED'
    assert inbox.finish(jid, result={'stale': True}, claimed_at=claim['updated_at']) == interrupted


@pytest.mark.parametrize('independent_blocker', [None, 'HALT', 'UNKNOWN'])
def test_only_readiness_write_fault_isolated_from_jobs(terminal, independent_blocker):
    case = terminal
    ready_review = case.preview()
    # Claim ties are resolved by job ID. Give the primer its own queue time
    # so the readiness fault is installed before the financial job is claimed.
    queued_at = time.time()
    with patch.object(case.inbox, 'clock', side_effect=(queued_at - .003, queued_at - .002, queued_at - .001)):
        case.job('CONTEXT', {}, 'proof-primer')
        risk_job = case.consent(ready_review)['job_id']
        read_job = case.job('CONTEXT', {}, 'safe-reading')['job_id']
    ticks = 0
    proof = None
    health = []
    sql = """CREATE TRIGGER readiness_failure BEFORE INSERT ON control
             WHEN NEW.name='worker_readiness' BEGIN SELECT RAISE(ABORT,'fixture'); END"""
    # Seed an authentic old proof from a normal execute worker turn, before
    # triggering the fault on consecutive turns of the same service.
    def between_turns(_):
        nonlocal ticks, proof
        ticks += 1
        status = case.inbox.status()
        health.append(status)
        if ticks == 1:
            assert status['execution_enabled']
            proof = case.store.db.execute("SELECT value FROM control WHERE name='worker_readiness'").fetchone()[0]
            with case.store.db:
                case.store.db.execute(sql)
        if ticks in (2, 3):
            assert status['error_code'] == READINESS_STORAGE_UNAVAILABLE
            assert status['readiness']['live'] and status['readiness']['progressing']
            assert not status['execution_enabled'] and status['protection_enabled']
            assert case.store.db.execute("SELECT value FROM control WHERE name='worker_readiness'").fetchone()[0] == proof
            assert not case.x.calls
        if ticks == 3:
            assert case.inbox.show(read_job)['state'] == 'SUCCEEDED'
            with case.store.db:
                case.store.db.execute('DROP TRIGGER readiness_failure')
            if independent_blocker == 'HALT':
                case.store.halt('manual safety stop')
            if independent_blocker == 'UNKNOWN':
                case.store.reserve('pending-financial', '/fapi/v1/order', {})
                case.store.update('pending-financial', 'UNKNOWN')
        if ticks == 4:
            raise EndTurns()
    worker(case, between_turns)
    failed = case.inbox.show(risk_job)
    assert failed['state'] == 'FAILED' and failed['error_code'] == READINESS_STORAGE_UNAVAILABLE
    assert health[-1]['error_code'] is None
    assert health[-1]['execution_enabled'] is (independent_blocker is None)
    assert case.x.calls == []
    if independent_blocker == 'HALT':
        assert case.store.halt_reason() == 'manual safety stop'
    if independent_blocker == 'UNKNOWN':
        assert case.store.intent('pending-financial')['state'] == 'UNKNOWN'


def test_general_persistence_fault_does_not_claim_jobs(terminal):
    case = terminal
    jid = case.job('CONTEXT', {}, 'safe-reading')['job_id']
    with case.store.db:
        case.store.db.execute('ALTER TABLE managed_sessions RENAME TO unavailable_sessions')
    try:
        with patch.object(case.engine, 'perform', wraps=case.engine.perform) as perform:
            assert run_bot_worker(case.settings, execute=True, once=True, factory=case.factory) is None
            perform.assert_not_called()
        assert case.inbox.show(jid)['state'] == 'PENDING'
        assert case.inbox.status()['error_code'] == 'BOT_MONITOR_UNAVAILABLE'
    finally:
        with case.store.db:
            case.store.db.execute('ALTER TABLE unavailable_sessions RENAME TO managed_sessions')
    assert run_bot_worker(case.settings, execute=True, once=True, factory=case.factory)['state'] == 'SUCCEEDED'


def test_readiness_fault_does_not_gate_existing_risk_reduction(terminal):
    case = terminal
    case.x = CancelExchange()
    case.x.add_normal('manual')
    case.engine = BotEngine(case.settings, case.x, case.store, case.engine.limits)
    case.job('PREVIEW_COMMAND', {'operation': 'CANCEL_SELECTED_ORDERS', 'scope': {'symbol': 'BTCUSDT'},
                                 'parameters': {'include_foreign': True, 'targets': [
                                     {'namespace': 'NORMAL', 'client_id': 'manual'}]}}, 'protective-review')
    review = case.process()
    assert review['state'] == 'SUCCEEDED'
    jid = case.consent(review)['job_id']
    with case.store.db:
        case.store.db.execute("""CREATE TRIGGER readiness_failure BEFORE INSERT ON control
            WHEN NEW.name='worker_readiness' BEGIN SELECT RAISE(ABORT,'fixture'); END""")
    with patch.object(case.engine.commands, 'apply', wraps=case.engine.commands.apply) as apply:
        result = run_bot_worker(case.settings, execute=True, once=True, factory=case.factory)
    assert result['job_id'] == jid and result['state'] == 'SUCCEEDED'
    apply.assert_called_once()
    assert result['result']['state'] == 'APPLIED'
    assert len([call for call in case.x.calls if call[0] == 'DELETE']) == 1
    assert case.x.orders['manual']['status'] == 'CANCELED'
    assert case.inbox.show(jid)['result']['state'] == 'APPLIED'


def test_numeric_overflow_is_rejected_without_queue_side_effects(terminal):
    client = TestClient(create_app(terminal.settings), base_url='http://localhost', raise_server_exceptions=False)
    headers = {'Authorization': 'Bearer ' + terminal.settings.token, 'content-type': 'application/json'}
    bad = client.post('/api/bot/jobs', headers=headers,
                      content='{"request_id":"invalid","action":"ANALYZE_PLAN","payload":{"draft":{"entry":1e309}}}')
    assert bad.status_code == 422 and bad.json()['error']['code'] == 'INVALID_BOT_PAYLOAD'
    assert terminal.inbox.recent() == []
    good = client.post('/api/bot/jobs', headers=headers, content=json.dumps({
        'request_id': 'valid', 'action': 'ANALYZE_PLAN', 'payload': {'draft': {'entry': '1.0000000000000001'}}}))
    assert good.status_code == 202 and good.json()['state'] == 'PENDING'


def test_domain_commit_without_a_result_is_reviewable_without_replay(terminal):
    case = terminal
    review = case.preview()
    jid = case.consent(review)['job_id']
    command = review['result']['payload']['command_id']
    original = case.engine.perform

    def lose_result(*args):
        assert original(*args)['state'] == 'APPLIED'
        raise sqlite3.OperationalError('synthetic post-domain local failure')

    with patch.object(case.engine, 'perform', side_effect=lose_result):
        outcome = run_bot_worker(case.settings, execute=True, once=True, factory=case.factory)
    assert outcome['job_id'] == jid and outcome['state'] == 'NEEDS_REVIEW'
    assert outcome['error_code'] == 'BOT_STORAGE_UNAVAILABLE'
    assert case.engine.commands.show(command)['state'] == 'APPLIED'
    assert run_bot_worker(case.settings, execute=True, once=True, factory=case.factory) is None
    assert len(case.x.calls) == 1
    assert case.x.leverage == 20
    assert not case.inbox.show(jid)['automatic_resend']
