import copy
import errno
import json
import subprocess
import sys
import threading
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from agentrader.api.app import create_app
from agentrader.application.bot_worker import process_bot_once
from agentrader.application.service import ApplicationService
from agentrader.application.settings import WebSettings
from agentrader.shared.error_records import ErrorAttempt, ErrorRecords, project_input
from agentrader.shared.errors import ExchangeError
import test_bot_terminal


TOKEN = 'DIAGNOSTIC_TEST_CREDENTIAL_0123456789'


def read_records(directory):
    return [json.loads(line) for file in sorted(directory.glob('errors.jsonl*'))
            for line in file.read_text(encoding='ascii').splitlines()]


@pytest.fixture
def sink(tmp_path):
    files = tmp_path / 'logs'
    files.mkdir(mode=0o700)
    result = ErrorRecords(files, version='0.1.0', commit='a' * 40)
    yield result
    result.close()


@pytest.fixture
def api(tmp_path, sink):
    settings = WebSettings(application_database=tmp_path/'app.db', execution_database=tmp_path/'exec.db',
                           market_database=tmp_path/'market.db', token=TOKEN, owner='diagnostic-test', bot_enabled=True)
    service = ApplicationService(settings)
    service.initialize()
    app = create_app(settings, service=service, market=SimpleNamespace(), hub=SimpleNamespace(), error_records=sink)
    return app, TestClient(app, base_url='http://127.0.0.1', raise_server_exceptions=False)


@pytest.fixture
def terminal():
    fixture = test_bot_terminal.BotTerminalTests()
    fixture.setUp()
    try:
        yield fixture
    finally:
        fixture.doCleanups()


def test_http_rejections_keep_separate_attempts_and_only_safe_fields(api, sink):
    _, client = api
    auth = {'Authorization': 'Bearer '+TOKEN}
    raw = {'request_id': str(uuid4()), 'action': 'SNAPSHOT', 'payload': {'symbol': 'BTCUSDT', 'secret': TOKEN}}
    for _ in range(2):
        r = client.post('/api/bot/jobs', headers=auth, json=raw)
        assert r.status_code == 422 and r.json() == {'error': {'code': 'INVALID_BOT_PAYLOAD'}}
    malformed = client.post('/api/bot/jobs', headers={**auth, 'Content-Type': 'application/json'},
                            content='{"payload":"'+TOKEN+'",')
    assert malformed.status_code == 422
    assert client.post('/api/bot/jobs', headers=auth, json={**raw, 'payload': {'symbol': 'BTCUSDT'}}).status_code == 202
    assert client.post('/api/bot/jobs', headers={**auth, 'X-Agentrader-Background': '1'}, json=raw).status_code == 422
    sink.close()
    rows = read_records(sink.path.parent)
    assert len(rows) == 3 and len({row['attempt_id'] for row in rows}) == 3
    assert TOKEN not in sink.path.read_text(encoding='ascii')
    assert rows[0]['input'] == {'payload': {'symbol': 'BTCUSDT'}}
    assert rows[2]['stage'] == 'http_decode' and rows[2]['error_code'] == 'INVALID_JSON'
    assert 'input' not in rows[2]


def test_batch_item_error_in_http_200_is_captured_at_the_real_route(api, sink):
    app, client = api
    def read_context(*args, **kwargs):
        return {'context_id': 'probe', 'server_utc': 'probe', 'market': {}, 'data_identity': {},
                'derived': {'readiness': {}}, 'indicators': {'revision': 0}}, {}
    app.state.chart_queries.context.read = read_context
    r = client.post('/api/workspaces/main/chart-queries', json={
        'schema_version': 'chart-query-request/1', 'context': {'symbol': 'BTCUSDT', 'interval': '1m'},
        'queries': [{'query_id': 'first', 'inputs': {'query_price': '12.001'}}],
    })
    assert r.status_code == 200 and r.json()['results'][0]['error']['code'] == 'INVALID_QUERY_FIELDS'
    sink.close()
    (row,) = read_records(sink.path.parent)
    assert row['http_status'] == 200 and row['items'][0]['code'] == 'INVALID_QUERY_FIELDS'
    assert row['input']['queries'] == [{'inputs': {'query_price': '12.001'}}]


def test_explicit_duplicate_result_reads_keep_independent_attempts(api, sink):
    _, client = api
    auth = {'Authorization': 'Bearer '+TOKEN}
    request = {'request_id': str(uuid4()), 'action': 'PREVIEW_PLAN', 'payload': {'draft': {}}}
    accepted = client.post('/api/bot/jobs', headers=auth, json=request).json()
    from agentrader.application.bot_inbox import BotInbox
    inbox = BotInbox(api[0].state.service.settings)
    job = inbox.claim()
    inbox.finish(job['job_id'], error='INVALID_TERMINAL_DRAFT', claimed_at=job['updated_at'])
    path = '/api/bot/jobs/'+accepted['job_id']
    assert client.get(path, headers=auth).json()['state'] == 'FAILED'
    ids = [str(uuid4()), str(uuid4())]
    for attempt in ids:
        assert client.get(path, headers={**auth, 'X-Agentrader-User-Attempt': attempt}).status_code == 200
    sink.close()
    rows = read_records(sink.path.parent)
    assert [row['attempt_id'] for row in rows] == ids
    assert {row['job_id'] for row in rows} == {accepted['job_id']}


def test_form_intake_requires_paired_browser_and_same_origin(api, sink):
    _, client = api
    payload = {'attempt_id': str(uuid4()), 'action': 'PLAN_PREVIEW', 'reason': 'FORM_INVALID',
               'input': {'execution': {'leverage': '0', 'margin': 'ISOLATED', 'token': TOKEN}}}
    origin = {'Origin': 'http://127.0.0.1'}
    path = '/api/diagnostics/client-errors'
    assert client.post(path, headers=origin, json=payload).status_code == 401
    assert client.post(path, headers={**origin, 'Authorization': 'Bearer '+TOKEN}, json=payload).status_code == 403
    assert client.post('/api/session', headers={**origin, 'Authorization': 'Bearer '+TOKEN}).status_code == 200
    assert client.post(path, json=payload).status_code == 403
    assert client.post(path, headers={'Origin': 'https://other.test'}, json=payload).status_code == 403
    assert client.post(path, headers=origin, json={**payload, 'action': 'RAW_DATA'}).status_code == 422
    assert client.post(path, headers=origin, json=payload).status_code == 204
    sink.close()
    (row,) = read_records(sink.path.parent)
    assert row['attempt_id'] == payload['attempt_id'] and row['source'] == 'browser'
    assert row['input'] == {'execution': {'leverage': '0', 'margin': 'ISOLATED'}}
    assert TOKEN not in sink.path.read_text(encoding='ascii')


@pytest.mark.parametrize('kind', ['SINGLE', 'GRID', 'NEUTRAL'])
def test_real_preflight_mismatch_preserves_compared_values_without_sending(terminal, sink, kind):
    draft, snapshot = terminal.plan_fixture()
    draft['execution']['leverage'] = '020'
    snapshot['settings'].update(leverage=5, marginType='ISOLATED')
    snapshot['settings_source'] = 'BINANCE_USDM_SYMBOL_CONFIG'
    if kind != 'SINGLE':
        draft.update(kind=kind, stop='76000', target='84000',
                     grid={'lower':'78000','upper':'82000','intervals':'4','spacing':'ARITHMETIC',
                           'budget':'80','sizing':'NOTIONAL','upperStop':'85000','longPercent':'50'})
    if kind == 'NEUTRAL':
        draft['execution']['positionMode'] = 'hedge'
        snapshot['position_mode'] = 'hedge'
    original = terminal.job('PREVIEW_PLAN', {'draft': draft})
    with patch('agentrader.bot.execution_runner.collect_flat_snapshot', side_effect=lambda *a, **k: copy.deepcopy(snapshot)):
        result = process_bot_once(terminal.inbox, factory=terminal.factory, error_records=sink)
    assert result['state'] == 'FAILED' and result['result']['diagnostic']['reason'] == 'ACCOUNT_SETTINGS_MISMATCH', result
    assert terminal.x.calls == [] and not terminal.store.sessions()
    sink.close()
    (row,) = read_records(sink.path.parent)
    assert row['job_id'] == original['job_id'] and row['category'] == 'account_configuration'
    assert row['input']['draft']['execution']['leverage'] == '020'
    assert row['input']['draft']['execution']['margin'] == 'CROSSED'
    assert row['normalized']['leverage'] == 20 and row['normalized']['margin_mode'] == 'CROSSED'
    assert row['observed']['leverage'] == 5 and row['observed']['marginType'] == 'ISOLATED'
    assert row['observed']['observed_at'] == snapshot['observed_at']
    assert 0 <= row['observed']['age_seconds'] <= row['observed']['max_age_seconds']
    assert row['observation_source'] == 'BINANCE_USDM_SYMBOL_CONFIG'
    assert row['message_key'] == 'ACCOUNT_SETTINGS_MISMATCH' and row['stage'] == 'preflight'


def test_second_single_preflight_logs_the_compared_prices_and_quantities(terminal, sink):
    draft, snapshot = terminal.plan_fixture()
    draft['amount'] = '800'
    terminal.job('PREVIEW_PLAN', {'draft': draft})
    preview = terminal.process()
    assert preview['state'] == 'SUCCEEDED'
    approved = preview['result']['data']['preflight']['quantity']
    later = copy.deepcopy(snapshot)
    later['mark']['markPrice'] = '80100'
    for price_filter in later['symbol_info']['filters']:
        if price_filter['filterType'] in ('LOT_SIZE', 'MARKET_LOT_SIZE'):
            price_filter.update(minQty='0.001', stepSize='0.001')
    consent = terminal.consent(preview)
    with patch('agentrader.bot.single_runner.SingleRunner._snapshot', side_effect=[snapshot, later]):
        result = process_bot_once(terminal.inbox, execute=True, factory=terminal.factory, error_records=sink)
    assert result['result']['state'] == 'NOT_SENT' and terminal.x.calls == []
    sink.close()
    row, = read_records(sink.path.parent)
    assert row['job_id'] == consent['job_id'] and row['error_code'] == 'ENTRY_PRICE_DEFERRED'
    assert row['approved_preflight'] == {'price': '80000', 'reference_price': '80000', 'quantity': approved}
    assert row['second_preflight'] == {'price': '80100', 'quantity': '0.009'}
    assert approved != row['second_preflight']['quantity']


def test_worker_keeps_delivery_semantics_and_never_records_exception_text(terminal, sink):
    terminal.job('READ_COMMAND', {'operation':'GET_MARK_PRICE','scope':{'symbol':'BTCUSDT'},'parameters':{}})
    with patch.object(terminal.engine, 'perform', side_effect=ExchangeError(TOKEN, -1007, 503, delivery_status='UNKNOWN')):
        result = process_bot_once(terminal.inbox, factory=terminal.factory, error_records=sink)
    assert result['state'] == 'FAILED' and result['result']['diagnostic']['delivery_status'] == 'UNKNOWN'
    terminal.job('CONTEXT', {}, 'exception')
    with patch.object(terminal.engine, 'perform', side_effect=RuntimeError(TOKEN)):
        process_bot_once(terminal.inbox, factory=terminal.factory, error_records=sink)
    terminal.job('RECONCILE', {'command_id': 'cmd-'+'a'*40}, 'partial')
    with patch.object(terminal.engine, 'perform', return_value={'state':'FINAL_WITH_ERRORS'}):
        result = process_bot_once(terminal.inbox, factory=terminal.factory, error_records=sink)
    assert result['state'] == 'SUCCEEDED'
    sink.close()
    unknown, unexpected, partial = read_records(sink.path.parent)
    assert unknown['outcome'] == 'indeterminate' and unknown['exchange'] == {
        'code': -1007, 'http_status': 503, 'delivery_status': 'UNKNOWN'}
    assert unexpected['exception'] == 'RuntimeError' and unexpected['frames']
    assert partial['outcome'] == 'partial_failure' and partial['job_state'] == 'SUCCEEDED'
    assert TOKEN not in sink.path.read_text(encoding='ascii')


def test_local_rate_limit_and_broker_429_have_distinct_diagnostics(api, terminal, sink, tmp_path):
    from agentrader.application.bot_inbox import BotInbox
    from agentrader.shared.rate_budget import reserve
    from agentrader.shared.transport import RequestGovernor

    app, client = api
    inbox = BotInbox(app.state.service.settings)
    auth = {'Authorization': 'Bearer '+TOKEN}
    governor = RequestGovernor(tmp_path/'rate.db', clock=lambda: 120)
    charge = ('demo', 'REQUEST_WEIGHT', 60, 1, 1)
    reserve(governor, [charge])

    def broker_rate_limit(*_):
        raise ExchangeError(TOKEN, http_status=429, delivery_status='REJECTED')

    for perform, delivery, reason in (
        (lambda *_: reserve(governor, [charge]), 'NOT_SENT', 'LOCAL_RATE_LIMIT'),
        (broker_rate_limit, 'REJECTED', None),
    ):
        response = client.post('/api/bot/jobs', headers=auth, json={
            'request_id': str(uuid4()), 'action': 'PREVIEW_PLAN', 'payload': {'draft': {}},
        })
        assert response.status_code == 202
        with patch.object(terminal.engine, 'perform', side_effect=perform) as action:
            result = process_bot_once(inbox, factory=terminal.factory, error_records=sink)
        assert action.call_count == 1
        assert result['state'] == 'FAILED' and result['error_code'] == 'BOT_EXCHANGE_UNAVAILABLE'
        assert result['result']['diagnostic']['delivery_status'] == delivery
        assert result['result']['diagnostic'].get('reason') == reason
        assert client.get('/api/bot/jobs/'+response.json()['job_id'], headers={
            **auth, 'X-Agentrader-User-Attempt': str(uuid4()),
        }).status_code == 200

    assert not terminal.x.calls and not terminal.store.sessions()
    sink.close()
    rows = read_records(sink.path.parent)
    assert [(row['category'], row['outcome'], row['error_code']) for row in rows] == [
        ('local_rate_limit', 'not_sent', 'LOCAL_RATE_LIMIT'),
        ('local_rate_limit', 'not_sent', 'LOCAL_RATE_LIMIT'),
        ('external_service', 'rejected', 'BOT_EXCHANGE_UNAVAILABLE'),
        ('external_service', 'rejected', 'BOT_EXCHANGE_UNAVAILABLE'),
    ]
    assert TOKEN not in sink.path.read_text(encoding='ascii')


def test_projection_discards_untyped_or_secret_values_recursively():
    user = {'draft': {'token': TOKEN, 'name': TOKEN, 'notes': TOKEN, 'symbol': 'BTCUSDT',
                     'execution': {'leverage': '1.000', 'signature': TOKEN},
                     'targets': [{'price': '33.01', 'value': '12345'}, {'price': 'https://example.test/'+TOKEN}]} }
    assert project_input(user, ('12345', TOKEN)) == {
        'draft': {'symbol': 'BTCUSDT', 'execution': {'leverage': '1.000'}, 'targets': [{'price': '33.01'}]}}


def test_reusing_a_credential_as_a_well_formed_attempt_id_cannot_persist_it(tmp_path):
    credential = str(uuid4())
    sink = ErrorRecords(tmp_path, secrets=(credential,))
    attempt = ErrorAttempt(sink, 'PLAN_PREVIEW', 'client_validation', 'browser', attempt_id=credential)
    attempt.failure('FORM_INVALID', outcome='rejected')
    attempt.emit()
    sink.close()
    (row,) = read_records(tmp_path)
    assert row['attempt_id'] != credential
    assert credential not in sink.path.read_text(encoding='ascii')


def test_writer_reports_pressure_and_failure_without_raising(tmp_path, caplog, monkeypatch):
    sink = ErrorRecords(tmp_path, queue_size=1)
    entered, release = threading.Event(), threading.Event()
    def unavailable(line):
        entered.set()
        assert release.wait(5)
        raise OSError(errno.ENOSPC, TOKEN)
    monkeypatch.setattr(sink, '_append', unavailable)
    try:
        sink.submit({'test': 1})
        assert entered.wait(1)
        sink.submit({'test': 2})
        sink.submit({'test': 3})
    finally:
        release.set()
        sink.close()
    assert 'QUEUE_FULL=1' in caplog.text and 'WRITE_FAILED=' in caplog.text
    assert TOKEN not in caplog.text


def test_worker_outcome_and_broker_calls_are_unchanged_when_diagnostic_storage_fails(terminal, sink, caplog, monkeypatch):
    def unavailable(line):
        raise PermissionError(errno.EACCES, TOKEN)
    monkeypatch.setattr(sink, '_append', unavailable)
    results = []
    for instance, error_records in enumerate((None, sink)):
        terminal.job('RECONCILE', {'command_id':'cmd-'+'a'*40}, f'write-fault-{instance}')
        with patch.object(terminal.engine, 'perform', return_value={'state':'UNKNOWN','automatic_resend':False}) as perform:
            result = process_bot_once(terminal.inbox, factory=terminal.factory, error_records=error_records)
        assert perform.call_count == 1
        results.append((result['state'], result['result']))
    sink.close()
    assert results[0] == results[1] == ('SUCCEEDED', {'state': 'UNKNOWN', 'automatic_resend': False})
    assert not terminal.x.calls and not terminal.store.sessions()
    assert 'WRITE_FAILED=1' in caplog.text and TOKEN not in caplog.text


def test_serial_rollover_and_new_process_reuse_diagnostics_directory(tmp_path):
    directory = tmp_path / 'logs'
    directory.mkdir(mode=0o700)
    script = '''import sys
from agentrader.shared.error_records import ErrorAttempt, ErrorRecords
sink = ErrorRecords(sys.argv[1], file_bytes=1024, commit=sys.argv[2])
for n in range(int(sys.argv[3])):
    attempt = ErrorAttempt(sink, 'TEST_REJECT', 'test', 'test')
    attempt.failure('TEST_REJECT', category='validation', outcome='rejected')
    attempt.emit()
sink.close(timeout=10)
'''
    first = [sys.executable, '-B', '-c', script, str(directory), 'a'*40, '15']
    second = [sys.executable, '-B', '-c', script, str(directory), 'b'*40, '1']
    subprocess.run(first, check=True)
    with (directory/'errors.jsonl').open('ab') as file:
        file.write(b'{incomplete')
    subprocess.run(second, check=True)
    rows = read_records(directory)
    files = list(directory.glob('errors.jsonl*'))
    assert len(files) == 4 and all(file.stat().st_size <= 1024 for file in files)
    assert {row['release']['commit'] for row in rows} == {'a'*40, 'b'*40}
    assert len({row['event_id'] for row in rows}) == len(rows)


def test_two_processes_write_complete_distinct_lines(tmp_path):
    directory = tmp_path / 'concurrent'
    directory.mkdir(mode=0o700)
    script = '''import sys
from agentrader.shared.error_records import ErrorRecords
sink = ErrorRecords(sys.argv[1])
for index in range(40):
    sink.submit({'ordinal': index, 'producer': sys.argv[2]})
sink.close(timeout=10)
'''
    args = [sys.executable, '-B', '-c', script, str(directory)]
    with subprocess.Popen(args+['a']) as left, subprocess.Popen(args+['b']) as right:
        assert left.wait(15) == 0 and right.wait(15) == 0
    rows = read_records(directory)
    assert {(row['producer'], row['ordinal']) for row in rows} == {(p, n) for p in 'ab' for n in range(40)}
    if sys.platform != 'win32':
        assert (directory/'errors.jsonl').stat().st_mode & 0o777 == 0o600


def test_failed_broker_read_records_only_route_timing_and_phase(sink):
    import io
    from unittest.mock import Mock
    from agentrader.shared.config import Config
    from agentrader.shared.exchange import DemoExchange
    from agentrader.shared.transport import JsonTransport, request_budget

    exchange = DemoExchange(Config(TOKEN, TOKEN), transport=JsonTransport(Mock()))
    exchange.opener = Mock()
    exchange.opener.open.return_value = io.BytesIO(TOKEN.encode())
    with request_budget(2), pytest.raises(ExchangeError) as caught:
        exchange.get('/fapi/v1/algoOrder', {'clientAlgoId': TOKEN})
    attempt = ErrorAttempt(sink, 'MONITOR', 'worker', __name__)
    attempt.record_exception(caught.value, 'MONITOR_FAILED')
    attempt.emit()
    sink.close()
    record, = read_records(sink.path.parent)
    request = record['broker_request']
    assert (request['method'], request['route'], request['phase']) == ('GET', '/fapi/v1/algoOrder', 'decode')
    assert request['request_attempt'] == 1 and request['retryable'] is False
    assert 0 <= request['budget_ms'] <= 2000 and request['elapsed_ms'] >= 0
    assert record['exchange']['delivery_status'] == 'READ_FAILED'
    assert TOKEN not in json.dumps(record)
