"""Terminal job lifecycle through authenticated HTTP and the real worker."""
from contextlib import closing
import sqlite3
import time
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest

from agentrader.api.app import create_app
from agentrader.application.bot_inbox import BotInbox
from agentrader.application.bot_worker import run_bot_worker
from agentrader.shared.errors import ExchangeError
from test_backend_worker_recovery import EndTurns, terminal, worker


def submit(case, request_id, action, payload):
    client = TestClient(create_app(case.settings), base_url='http://localhost')
    response = client.post('/api/bot/jobs', headers={'Authorization': 'Bearer '+case.settings.token},
                           json=dict(request_id=request_id, action=action, payload=payload))
    assert response.status_code == 202
    assert response.json()['state'] == 'PENDING'
    return response.json()['job_id']


def draft_for(kind):
    draft = dict(kind=kind, symbol='BTCUSDT', side='Long', entry='80000', stop='76000',
                 target='84000', amount='80', orderType='MARKET')
    if kind != 'SINGLE':
        draft['grid'] = dict(lower='78000', upper='82000', intervals='4', spacing='ARITHMETIC',
                             sizing='NOTIONAL', budget='80', upperStop='84000', longPercent='50')
    return draft


@pytest.mark.parametrize(('state', 'age', 'other_age', 'foreign', 'delayed'), [
    ('PENDING', 29.999, 31, False, False),
    ('PENDING', 30, 31, False, False),
    ('PENDING', 30.001, 0, False, True),
    ('RUNNING', 29.999, 31, False, False),
    ('RUNNING', 30, 31, False, False),
    ('RUNNING', 30.001, 0, False, True),
    ('RUNNING', 31, 31, True, False),
    ('SUCCEEDED', 31, 31, False, False),
])
def test_queue_delay_uses_owner_state_and_strict_deadline(terminal, state, age, other_age, foreign, delayed):
    now = 1000
    settings = terminal.settings
    created, updated = (other_age, age) if state == 'RUNNING' else (age, other_age)
    with closing(sqlite3.connect(settings.application_database)) as db, db:
        db.execute("""INSERT INTO app_bot_jobs
            (job_id,owner,action,payload,payload_hash,state,created_at,updated_at)
            VALUES ('probe',?,'CONTEXT','{}','hash',?,?,?)""",
            ('foreign' if foreign else settings.owner, state, now-created, now-updated))
    assert BotInbox(settings, clock=lambda: now).queue_delayed() is delayed


@pytest.mark.parametrize('action', ['SAVE_PLAN', 'PREVIEW_PLAN', 'PREVIEW_PLAN_AUTHORIZATION', 'ANALYZE_PLAN'])
def test_invalid_grid_has_owned_terminal_result_and_no_stale_barrier(terminal, action):
    case = terminal
    jid = submit(case, 'malformed-grid', action, {'draft': dict(draft_for('GRID'), grid=['invalid-shape'])})
    followup = None

    def between_turns(_):
        nonlocal followup
        verdict = case.inbox.show(jid)
        assert verdict['state'] == 'FAILED' and verdict['error_code'] == 'INVALID_GRID_INTERVALS'
        assert verdict['timing']['finished_at'] is not None
        assert verdict['result']['diagnostic']['correlation_id'] == jid
        assert case.store.db.execute('SELECT count(*) FROM plan_versions').fetchone()[0] == 0
        assert case.x.calls == []
        assert not BotInbox(case.settings, clock=lambda: time.time()+31).queue_delayed()
        assert case.inbox.status()['execution_enabled']
        if followup is None:
            followup = submit(case, 'healthy-after-rejection', 'CONTEXT', {})
        else:
            assert case.inbox.show(followup)['state'] == 'SUCCEEDED'
            raise EndTurns()

    with patch.object(case.engine, 'perform', wraps=case.engine.perform) as perform:
        worker(case, between_turns)
    assert [call.args[1]['job_id'] for call in perform.call_args_list] == [jid, followup]


@pytest.mark.parametrize('kind', ['SINGLE', 'GRID', 'NEUTRAL'])
def test_valid_drafts_still_persist_via_worker(terminal, kind):
    case = terminal
    jid = submit(case, 'valid-plan', 'SAVE_PLAN', {'draft': draft_for(kind)})
    row = run_bot_worker(case.settings, execute=True, once=True, factory=case.factory)
    expected = 'NEUTRAL_GRID' if kind == 'NEUTRAL' else kind
    assert row['job_id'] == jid and row['state'] == 'SUCCEEDED', row
    assert row['result']['plan']['execution']['strategy'] == expected
    assert case.store.db.execute('SELECT count(*) FROM plan_versions').fetchone()[0] == 1
    assert not case.x.calls


@pytest.mark.parametrize('shape', [{'source':['bad']}, {'options':['bad'], 'orderType':'LIMIT'},
                                   {'trailing':['bad']}, {'targets':['bad']}, {'kind':['SINGLE']}])
def test_malformed_nested_draft_gets_durable_validation_result(terminal, shape):
    case = terminal
    jid = submit(case, 'bad-nested', 'PREVIEW_PLAN', {'draft': draft_for('SINGLE') | shape})
    row = run_bot_worker(case.settings, execute=True, once=True, factory=case.factory)
    assert row['job_id'] == jid and row['state'] == 'FAILED'
    assert row['error_code'] in ('INVALID_TERMINAL_DRAFT', 'INVALID_PLAN_KIND')
    assert not case.x.calls and case.store.db.execute('SELECT count(*) FROM plan_versions').fetchone()[0] == 0


def test_unexpected_read_failure_uses_completion_retry_without_replaying(terminal):
    case = terminal
    jid = submit(case, 'read-failure', 'CONTEXT', {})
    calls = []
    states = []
    original = case.engine.perform
    with closing(sqlite3.connect(case.settings.application_database)) as writer:
        def perform(inbox, job, execute):
            calls.append(job['job_id'])
            if job['job_id'] == jid:
                assert inbox.show(jid)['state'] == 'RUNNING'
                writer.execute('BEGIN IMMEDIATE')
                raise RuntimeError('synthetic read failure')
            return original(inbox, job, execute)

        def between_turns(_):
            current = case.inbox.show(jid)
            states.append(current['state'])
            if len(states) == 2:
                writer.rollback()
            if len(states) == 3:
                assert current['error_code'] == 'BOT_JOB_UNAVAILABLE'
                assert current['timing']['finished_at'] is not None
                raise EndTurns()

        with patch.object(case.engine, 'perform', side_effect=perform):
            worker(case, between_turns)

    assert states == ['RUNNING','RUNNING','FAILED'] and calls == [jid]
    assert not case.x.calls
    assert not BotInbox(case.settings, clock=lambda: time.time()+31).queue_delayed()


@pytest.mark.parametrize('error_type', [RuntimeError, ValueError])
def test_unclassified_confirm_error_preserves_unknown_and_requires_review(terminal, error_type):
    case = terminal
    review = case.preview()
    approved = review['result']
    jid = submit(case, 'uncertain-job', 'CONFIRM', dict(review_id=review['job_id'],
                 review_digest=approved['review_digest'], account_ref=approved['account_ref'], execute_demo=True))
    command_id = approved['payload']['command_id']
    perform = case.engine.perform

    def lost_response(*args):
        case.x.calls.append(args)
        raise ExchangeError('synthetic lost acknowledgment', delivery_status='UNKNOWN')

    def no_report(*args, **kwargs):
        assert perform(*args, **kwargs)['state'] == 'UNKNOWN'
        raise error_type('execution report not available')

    if error_type is RuntimeError:
        case.x.request = lost_response
    else:
        send = case.x.request
        read = case.x.get

        def unavailable_after_write(path, params=None):
            if case.x.calls and path.endswith('symbolConfig'):
                raise ExchangeError('readback unavailable', delivery_status='READ_FAILED')
            return read(path, params)

        def accepted_without_ack(*args):
            send(*args)
            raise ExchangeError('lost acknowledgment', delivery_status='UNKNOWN')

        case.x.get = unavailable_after_write
        case.x.request = accepted_without_ack
    with patch.object(case.engine, 'perform', side_effect=no_report):
        outcome = run_bot_worker(case.settings, execute=True, once=True, factory=case.factory)
    assert outcome['job_id'] == jid and outcome['state'] == 'NEEDS_REVIEW'
    assert not outcome['automatic_resend']
    assert len(case.x.calls) == 1 and case.engine.commands.show(command_id)['state'] == 'UNKNOWN'
    assert not case.inbox.status()['execution_enabled']
    assert 'FINANCIAL_DELIVERY_UNCERTAIN' in case.inbox.status()['readiness']['reasons']
    assert run_bot_worker(case.settings, execute=True, once=True, factory=case.factory) is None
    assert len(case.x.calls) == 1
    assert case.x.leverage == (10 if error_type is RuntimeError else 20)
    assert case.inbox.show(jid)['state'] == 'NEEDS_REVIEW'
