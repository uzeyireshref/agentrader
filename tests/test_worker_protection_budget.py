"""Worker/transport acceptance for the SINGLE protection budget boundary."""
from contextlib import closing, contextmanager
import io
import json
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import parse_qsl, urlsplit
from unittest.mock import Mock, patch

import pytest

from agentrader.application.bot_inbox import BotInbox
from agentrader.application.bot_worker import run_bot_worker
from agentrader.application.service import ApplicationService
from agentrader.application.settings import WebSettings
from agentrader.bot.risk import RiskLimits, number
from agentrader.bot.execution_runner import validate_before_send
from agentrader.shared.exchange import DemoExchange
from agentrader.shared.errors import ExchangeError
from agentrader.shared.execution_owner import initialize_authority
from agentrader.shared.state import StateStore
from agentrader.shared.transport import JsonTransport, remaining_budget

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_v2_runner as single_fixture


class LocalExchange(DemoExchange):
    # Use the short-window broker fixture, which has no fromId implementation.
    supports_trade_cursor = False


def worker_turn(database, broker, clock, phase, *, after_job=None, sleep=time.sleep, read_delay=14):
    folder = database.parent
    settings = WebSettings(application_database=folder/'app.db', execution_database=database,
                           market_database=folder/'market.db', owner='local:test',
                           token='x'*48, bot_enabled=True)
    with closing(StateStore(database)) as store:
        governor = Mock()
        transport = JsonTransport(governor=governor, sleep=lambda delay: clock.__setitem__(0, clock[0]+delay))
        exchange = LocalExchange(broker.config, store=store, transport=transport)
        original_perform = transport.perform

        exchange.get = broker.get
        exchange.sync_time = broker.sync_time
        attempts = []
        opens = []

        def request_wire(request, timeout):
            method, route = request.get_method(), urlsplit(request.full_url)
            if method == 'GET':
                if after_job:
                    after_job()
                clock[0] += min(read_delay, timeout)
                if timeout < read_delay:
                    raise TimeoutError('fixture read timeout')
                return io.BytesIO(b'{"serverTime":1700000000000}')
            params = {k:v for k,v in parse_qsl(route.query) if k not in ('timestamp','recvWindow','signature')}
            opens.append((method, route.path, params, clock[0]))
            response = broker.request(method, route.path, params)
            if phase == 'unknown':
                raise TimeoutError('fixture lost acknowledgement')
            return io.BytesIO(json.dumps(response).encode())

        exchange.opener = Mock(open=request_wire)
        exchange.public_query = lambda *_: transport.perform(exchange.opener,
            lambda: exchange._signed_request('GET', '/fapi/v1/time', None), 'GET', 'https://fixture.invalid')

        class Interrupted(BaseException):
            pass

        def perform(opener, factory, method, url, **options):
            if method != 'GET':
                attempts.append(method)
                if phase == 'expire':
                    clock[0] += remaining_budget(12)
                elif phase == 'interrupted':
                    raise Interrupted()
            return original_perform(opener, factory, method, url, **options)

        transport.perform = perform

        @contextmanager
        def factory(settings):
            from agentrader.application.bot_engine import BotEngine
            yield BotEngine(settings, exchange, store, RiskLimits())

        with patch('time.monotonic', side_effect=lambda:clock[0]):
            try:
                result = run_bot_worker(settings, execute=True, once=sleep is time.sleep,
                                        factory=factory, sleep=sleep)
            except Interrupted:
                assert phase == 'interrupted'
                result = None
        return result, attempts, opens


def seed(case, kind):
    if kind == 'target':
        def temporarily_unavailable(exchange, proposals, *args, **kwargs):
            if proposals[0]['params']['type'] == 'TAKE_PROFIT_MARKET':
                raise ExchangeError('fixture read unavailable', delivery_status='READ_FAILED', retryable=True)
            return validate_before_send(exchange, proposals, *args, **kwargs)

        case.authorize()
        with patch('agentrader.bot.execution_runner.validate_before_send', side_effect=temporarily_unavailable):
            opening = case.open()
        assert opening['state'] == 'MONITOR_BUDGET_DEFERRED'
        sid = opening['session_id']
    else:
        sid = case.break_even_plan()
        assert case.runner.manage(sid, True)['state'] == 'STOP_MOVED'
        session = case.store.active_session(sid)
        stop = session['stop_transitions'][-1]['proposal']['params']['clientAlgoId']
        if kind != 'timing':
            previous = case.x.algos[stop]
            previous.update(algoStatus='EXPIRED', updateTime=previous['updateTime'] + 1)
        if kind == 'exit':
            case.x.price = '79999'
    case.x.calls.clear()
    initialize_authority(case.path)
    return sid


def health(store, sid):
    row = store.db.execute('SELECT value FROM control WHERE name=?', ('runtime_health:'+sid,)).fetchone()
    return json.loads(row[0])['state'] if row else None


def latest_intent(store):
    return store.db.execute('SELECT * FROM intents ORDER BY rowid DESC LIMIT 1').fetchone()


@pytest.fixture
def position():
    case = single_fixture.V2RunnerTests()
    case.setUp()
    try:
        yield case
    finally:
        case.tearDown()


def test_binance_close_all_echo_keeps_both_protections_and_one_listing(position, monkeypatch):
    position.authorize()
    get, request = position.x.get, position.x.request
    reads = []

    def broker_get(path, params=None):
        reads.append((path, params))
        result = get(path, params)
        if path == '/fapi/v1/openAlgoOrders':
            # The detail and open-list endpoints can elide a derived bit independently.
            for row in result:
                row.pop('reduceOnly', None)
                row['actualQty'] = '0.0'
        if path == '/fapi/v1/algoOrder':
            result['actualPrice'] = '0.000000'
        return result

    def broker_request(method, path, params):
        response = request(method, path, params)
        if method == 'POST' and params.get('closePosition') == 'true':
            response.update(reduceOnly=True, quantity='0.0')
            position.x.algos[params['clientAlgoId']].update(response)
        return response

    monkeypatch.setattr(position.x, 'get', broker_get)
    monkeypatch.setattr(position.x, 'request', broker_request)
    opening = position.open()
    assert opening['state'] == 'MANAGING'
    assert sum(path == '/fapi/v1/order' for path, _ in reads) == 1
    assert [p['type'] for method, _, p in position.x.calls if method == 'POST'] == [
        'MARKET', 'STOP_MARKET', 'TAKE_PROFIT_MARKET',
    ]
    reads.clear()
    assert position.runner.manage(opening['session_id'], False)['state'] == 'MANAGING'
    assert sum(path == '/fapi/v1/openAlgoOrders' for path, _ in reads) == 1


@pytest.mark.parametrize('paired', [True, False])
def test_old_close_all_echo_conflict_needs_bound_ack_and_matching_current_views(position, monkeypatch, paired):
    from agentrader.bot import single_recovery

    position.authorize()
    request = position.x.request
    bind = single_recovery._bind_protection

    def broker_request(method, path, params):
        response = request(method, path, params)
        if method == 'POST' and params.get('closePosition') == 'true':
            response.update(reduceOnly=True, quantity='0')
            position.x.algos[params['clientAlgoId']].update(response)
        return response

    def old_bind(raw, params, previous):
        if raw.get('reduceOnly') is True and 'reduceOnly' not in params:
            raise ValueError('reduceOnly kayıtlı korumayla uyuşmuyor.')
        return bind(raw, params, previous)

    monkeypatch.setattr(position.x, 'request', broker_request)
    with monkeypatch.context() as old:
        old.setattr(single_recovery, '_bind_protection', old_bind)
        opening = position.open()
    assert opening['state'] == 'CRITICAL_UNPROTECTED'
    sid = opening['session_id']
    session = position.store.active_session(sid)
    sl = session['protections'][0]['params']['clientAlgoId']
    journal = position.runner._protection_journal(session)
    assert journal.order(sl)['unresolved']
    assert len(position.x.calls) == 2

    if not paired:
        get = position.x.get

        def wrong_listing(path, params=None):
            rows = get(path, params)
            if path == '/fapi/v1/openAlgoOrders':
                return [dict(row, triggerPrice='77000') for row in rows]
            return rows

        monkeypatch.setattr(position.x, 'get', wrong_listing)
    result = position.runner.manage(sid, True)
    assert result['state'] == ('MANAGING' if paired else 'CRITICAL_UNPROTECTED')
    assert journal.order(sl)['unresolved'] is not paired
    assert [params['type'] for method, _, params in position.x.calls if method == 'POST'] == (
        ['MARKET', 'STOP_MARKET', 'TAKE_PROFIT_MARKET'] if paired else ['MARKET', 'STOP_MARKET']
    )


def test_worker_finishes_first_stop_and_target_after_a_bounded_retry(position):
    from agentrader.shared.transport import RequestBudgetExpired

    position.authorize()
    position.x.mutation_sequence = 0

    def expire_initial_stop(exchange, proposals, *args, **kwargs):
        if proposals[0]['params']['type'] == 'STOP_MARKET':
            raise RequestBudgetExpired('GET')
        return validate_before_send(exchange, proposals, *args, **kwargs)

    with patch('agentrader.bot.execution_runner.validate_before_send', side_effect=expire_initial_stop):
        opening = position.open()
    assert opening['state'] == 'MONITOR_BUDGET_DEFERRED'
    sid = opening['session_id']
    initialize_authority(position.path)
    clock = [100.]
    original_get = position.x.get
    delayed = False

    def lagged_get(path, params=None):
        nonlocal delayed
        if path == '/fapi/v1/premiumIndex' and not delayed:
            delayed = True
            available = remaining_budget(60)
            clock[0] += min(14, available)
            if available <= 14:
                raise RequestBudgetExpired('GET')
        return original_get(path, params)

    with patch.object(position.x, 'get', side_effect=lagged_get):
        worker_turn(position.path, position.x, clock, 'healthy')

    assert delayed and clock[0] == 112.
    assert health(position.store, sid) == 'MONITOR_BUDGET_DEFERRED'
    assert [params['type'] for method, _, params in position.x.calls if method == 'POST'] == ['MARKET']
    syncs = []
    send = position.x.request

    def verify_before_first_protection(method, path, params):
        if params['type'] == 'STOP_MARKET':
            assert len(syncs) == 1
        return send(method, path, params)

    with (patch.object(position.x, 'sync_time', side_effect=lambda: syncs.append(True)),
          patch.object(position.x, 'request', side_effect=verify_before_first_protection)):
        worker_turn(position.path, position.x, clock, 'healthy')
    assert health(position.store, sid) == 'MANAGING'
    assert [params['type'] for method, _, params in position.x.calls if method == 'POST'] == [
        'MARKET', 'STOP_MARKET', 'TAKE_PROFIT_MARKET']
    assert position.store.halt_reason() is None


def test_worker_recovers_unsent_target_after_transient_read_in_first_stop_turn(position):
    from agentrader.bot.preflight_identity import preflight_fingerprint
    from agentrader.bot.v2_preflight import prepare_single
    from agentrader.shared.mutation_deadline import MutationDeadline

    plan_id = position.plan['plan_id']
    approval = position.service.create(position.plan, 'local:test')['authorization_token']
    plan = position.service.show(plan_id, 1)['plan']
    reviewed = prepare_single(plan, position.snap, position.runner.limits)

    def authorize(db):
        position.service.authorize(plan_id, 1, approval, 'approve', 'local:test', _db=db)

    opening = position.runner.open(plan_id, 1, execute=True,
                                   expected_preflight=preflight_fingerprint(reviewed),
                                   entry_deadline=MutationDeadline.from_duration(60),
                                   _authorize=authorize, defer_entry_management=True)
    assert opening['state'] == 'ENTRY_SUBMITTED'
    sid = opening['session_id']
    session = position.store.active_session(sid)
    stop_id, target_id = [p['params']['clientAlgoId'] for p in session['protections']]
    initialize_authority(position.path)
    clock = [100.]

    def temporary_read_failure(exchange, proposals, *args, **kwargs):
        if proposals[0]['params']['type'] == 'TAKE_PROFIT_MARKET':
            assert position.x.algos[stop_id]['algoStatus'] == 'NEW'
            raise ExchangeError('fixture read unavailable', delivery_status='READ_FAILED', retryable=True)
        return validate_before_send(exchange, proposals, *args, **kwargs)

    with patch('agentrader.bot.execution_runner.validate_before_send', side_effect=temporary_read_failure):
        for _ in range(4):
            worker_turn(position.path, position.x, clock, 'healthy')
            session = position.store.active_session(sid)
            assert session['protections'][1]['params']['clientAlgoId'] == target_id
            assert not session.get('restore_retired_protections')
            clock[0] += 1
    assert health(position.store, sid) == 'MONITOR_BUDGET_DEFERRED'
    assert position.store.halt_reason() is None
    assert position.store.db.execute('SELECT 1 FROM control WHERE name=?',
                                     ('bot_monitor_paused:' + sid,)).fetchone() is None
    assert position.runner.book.state(sid) == 'COMMITTED'
    assert position.store.intent(target_id) is None
    assert target_id not in position.x.algos

    clock[0] += 1
    worker_turn(position.path, position.x, clock, 'healthy')
    assert health(position.store, sid) == 'MANAGING'
    assert position.store.halt_reason() is None and position.store.intent(target_id)['state'] == 'NEW'
    assert position.x.algos[stop_id]['algoStatus'] == 'NEW'
    posted = [params for method, _, params in position.x.calls if method == 'POST']
    assert [params['type'] for params in posted] == ['MARKET', 'STOP_MARKET', 'TAKE_PROFIT_MARKET']
    assert posted[-1]['clientAlgoId'] == target_id


def test_first_protection_resumes_after_local_quota_before_background_reads(position):
    from agentrader.shared.errors import LocalRateLimit

    position.authorize()
    position.x.mutation_sequence = 0
    send = position.x.request

    def quota_at_stop(method, path, params):
        position.x.mutation_sequence += 1
        if params['type'] == 'STOP_MARKET':
            raise LocalRateLimit('fixture quota', http_status=429, delivery_status='NOT_SENT')
        return send(method, path, params)

    with patch.object(position.x, 'request', side_effect=quota_at_stop):
        opening = position.open()
    assert opening['state'] == 'MONITOR_BUDGET_DEFERRED'
    assert json.loads(latest_intent(position.store)['response'])['reason'] == LocalRateLimit.reason
    assert position.store.halt_reason() is None
    sid = opening['session_id']
    target_id = position.store.active_session(sid)['protections'][1]['params']['clientAlgoId']
    initialize_authority(position.path)
    settings = WebSettings(application_database=position.path.parent/'app.db',
                           execution_database=position.path, owner='local:test', token='x'*48, bot_enabled=True)
    ApplicationService(settings).initialize()
    inbox = BotInbox(settings)
    background = inbox.accept(dict(request_id='background', action='SNAPSHOT', payload={'symbol': 'BTCUSDT'}))
    original_get = position.x.get

    def quota_on_read(path, params=None):
        if path == '/fapi/v1/premiumIndex':
            raise LocalRateLimit('fixture quota', http_status=429, delivery_status='NOT_SENT')
        return original_get(path, params)

    clock = [100.]
    with patch.object(position.x, 'get', side_effect=quota_on_read):
        worker_turn(position.path, position.x, clock, 'healthy')
    assert health(position.store, sid) == 'MONITOR_BUDGET_DEFERRED'
    assert inbox.row(background['job_id'])['state'] == 'PENDING'
    assert position.store.halt_reason() is None
    assert [p['type'] for _, _, p in position.x.calls] == ['MARKET']
    clock[0] += 1
    worker_turn(position.path, position.x, clock, 'healthy')
    assert health(position.store, sid) == 'MANAGING'
    assert inbox.show(background['job_id'])['state'] == 'SUCCEEDED', inbox.show(background['job_id'])
    assert {(a['type'], a['algoStatus']) for a in position.x.algos.values()} == {
        ('STOP_MARKET', 'NEW'), ('TAKE_PROFIT_MARKET', 'NEW')}
    assert [p['type'] for _, _, p in position.x.calls] == ['MARKET', 'STOP_MARKET', 'TAKE_PROFIT_MARKET']
    assert position.x.calls[-1][2]['clientAlgoId'] == target_id
    assert position.runner.book.state(sid) == 'COMMITTED'


@pytest.mark.parametrize('kind,expected', [('stop','STOP_MARKET'),('target','TAKE_PROFIT_MARKET'),('exit','MARKET')])
def test_definite_pre_dispatch_budget_is_recovered_once(position, kind, expected):
    sid = seed(position, kind)
    original_halt = position.store.halt_reason()
    clock = [100.]
    _, attempts, opened = worker_turn(position.path, position.x, clock, 'expire')
    assert attempts == ['POST'] and not opened and not position.x.calls
    failed = latest_intent(position.store)
    assert failed['state'] == 'REJECTED'
    assert json.loads(failed['response']) == {
        'code':None, 'delivery_status':'NOT_SENT', 'reason':'REQUEST_BUDGET_PRE_DISPATCH'}
    assert health(position.store, sid) == 'MONITOR_BUDGET_DEFERRED'
    assert position.store.halt_reason() == original_halt
    assert position.runner.book.state(sid) == 'COMMITTED'
    clock[0] += 1
    worker_turn(position.path, position.x, clock, 'healthy')
    clock[0] += 1
    worker_turn(position.path, position.x, clock, 'healthy')
    posts = [params for method, _, params in position.x.calls if method == 'POST']
    assert [p['type'] for p in posts] == [expected]
    params = posts[0]
    assert params.get('clientAlgoId', params.get('newClientOrderId')) != failed['client_id']
    if kind in ('exit','stop'):
        assert params['reduceOnly'] == 'true' and params['quantity'] == '0.0004'
    assert position.store.intent(failed['client_id'])['response'] == failed['response']


@pytest.mark.parametrize('phase,broker_count', [('unknown',1),('interrupted',0),('contradiction',0),('quantity_changed',0)])
def test_uncertain_or_invalid_evidence_keeps_existing_barrier(position, phase, broker_count):
    sid = seed(position, 'stop')
    session = position.store.active_session(sid)
    old = session['stop_transitions'][-1]['proposal']['params']['clientAlgoId']
    clock = [100.]
    if phase == 'contradiction':
        position.x.algos[old]['quantity'] = '0.0001'
    elif phase == 'quantity_changed':
        worker_turn(position.path, position.x, clock, 'expire')
        position.x.amount *= 2
    worker_turn(position.path, position.x, clock, phase)
    if phase in ('unknown','interrupted'):
        assert latest_intent(position.store)['state'] == ('UNKNOWN' if phase=='unknown' else 'SUBMITTING')
    clock[0] += 1
    worker_turn(position.path, position.x, clock, 'healthy')
    assert health(position.store, sid) == 'SESSION_REVIEW_REQUIRED'
    assert len(position.x.calls) == broker_count
    assert position.runner.book.state(sid) == 'COMMITTED'


@pytest.mark.parametrize('partial', [False, True])
def test_fresh_owned_fill_changes_stop_repair(position, partial):
    sid = seed(position, 'stop')
    clock = [100.]
    worker_turn(position.path, position.x, clock, 'expire')
    failed = latest_intent(position.store)
    session = position.store.active_session(sid)
    target = session['protections'][1]['params']['clientAlgoId']
    position.x.partial = partial
    params = dict(symbol='BTCUSDT',side='SELL',type='MARKET',quantity=str(position.x.amount),
                  positionSide='BOTH',reduceOnly='true',newClientOrderId='target-child')
    child = position.x.request('POST','/fapi/v1/order',params)
    if partial:
        position.x.orders['target-child']['status'] = 'EXPIRED'
    target_order = position.x.algos[target]
    target_order.update(algoStatus='FINISHED', actualOrderId=str(child['orderId']), updateTime=target_order['updateTime'] + 1)
    position.x.calls.clear()
    clock[0] += 1
    worker_turn(position.path, position.x, clock, 'healthy')
    assert position.store.intent(failed['client_id'])['response'] == failed['response']
    if partial:
        assert health(position.store,sid) == 'STOP_MOVED'
        assert len(position.x.calls) == 1
        assert position.x.calls[0][2]['quantity'] == str(position.x.amount) == '0.0002'
        assert position.runner.book.state(sid) == 'COMMITTED'
    else:
        assert health(position.store,sid) == 'CLOSED'
        assert position.x.calls == []
        assert position.runner.book.state(sid) == 'RELEASED'


def test_slow_inbox_read_does_not_delay_required_stop(position):
    sid = seed(position, 'timing')
    session = position.store.active_session(sid)
    old = session['stop_transitions'][-1]['proposal']['params']['clientAlgoId']
    clock = [100.]
    settings = WebSettings(application_database=position.path.parent/'app.db',
                           execution_database=position.path, owner='local:test', token='x'*48, bot_enabled=True)
    ApplicationService(settings).initialize()
    BotInbox(settings).accept(dict(request_id='slow',action='READ_COMMAND',
        payload=dict(operation='PUBLIC_QUERY',scope={'market_wide':True},
                     parameters={'query':'SERVER_TIME','arguments':{}})))
    lost = []

    def lose_stop():
        if not lost:
            lost.append(clock[0])
            previous = position.x.algos[old]
            previous.update(algoStatus='EXPIRED', updateTime=previous['updateTime'] + 1)

    class EndOfFixture(BaseException):
        pass

    def interval(seconds):
        clock[0] += seconds
        assert clock[0] <= (lost[0] if lost else 100.) + 7, 'Stop repair did not complete within the simulated deadline'
        if position.x.calls:
            raise EndOfFixture()

    with pytest.raises(EndOfFixture):
        worker_turn(position.path, position.x, clock, 'healthy', after_job=lose_stop, sleep=interval)
    assert clock[0]-lost[0]-1 == 4
    assert health(position.store, sid) == 'STOP_MOVED'
    assert len(position.x.calls) == 1
    assert position.runner.book.state(sid) == 'COMMITTED'
    job, = BotInbox(settings).recent()
    assert job['result']['state'] == 'READ_FAILED'


def test_ordinary_inbox_read_finishes_while_protection_is_active(position):
    seed(position, 'timing')
    clock = [100.]
    settings = WebSettings(application_database=position.path.parent/'app.db',
                           execution_database=position.path, owner='local:test', token='x'*48, bot_enabled=True)
    ApplicationService(settings).initialize()
    inbox = BotInbox(settings)
    inbox.accept(dict(request_id='ordinary',action='READ_COMMAND',
        payload=dict(operation='PUBLIC_QUERY',scope={'market_wide':True},
                     parameters={'query':'SERVER_TIME','arguments':{}})))
    result, attempts, opened = worker_turn(position.path, position.x, clock, 'healthy', read_delay=.6)
    assert result['result']['state'] == 'APPLIED'
    assert result['result']['result']['data'] == {'serverTime':1700000000000}
    assert clock[0] == pytest.approx(100.6)
    assert attempts == opened == position.x.calls == []


def save_broker(path, broker):
    fields = ('orders','algos','trades','calls','price')
    path.write_text(json.dumps({key:getattr(broker,key) for key in fields} | {'amount':str(broker.amount)}))


def test_worker_process_kill_after_not_sent(tmp_path, position):
    sid = seed(position, 'stop')
    snapshot = tmp_path/'broker.json'
    save_broker(snapshot, position.x)
    argv = [sys.executable, __file__, str(position.path), str(tmp_path)]
    child = subprocess.Popen(argv+['expire'], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    ready = tmp_path/'ready'
    try:
        timeout = time.monotonic()+20
        while child.poll() is None and not ready.exists() and time.monotonic()<timeout:
            time.sleep(.02)
    finally:
        if child.poll() is None:
            child.kill()
        output = child.communicate(timeout=10)
    assert ready.exists(), output
    assert health(position.store, sid) == 'MONITOR_BUDGET_DEFERRED'
    failed = latest_intent(position.store)
    assert failed['state'] == 'REJECTED' and json.loads(failed['response'])['delivery_status'] == 'NOT_SENT'
    assert json.loads(snapshot.read_text())['calls'] == []
    for _ in range(2):
        child = subprocess.run(argv+['healthy'],capture_output=True,timeout=20)
        assert child.returncode == 0, child.stderr
        broker = json.loads(snapshot.read_text())
        (method, path, params), = broker['calls']
        assert (method, path, params['type']) == ('POST', '/fapi/v1/algoOrder', 'STOP_MARKET')
        assert params['clientAlgoId'] != failed['client_id']
        assert broker['algos'][params['clientAlgoId']]['algoStatus'] == 'NEW'
        assert params['reduceOnly'] == 'true' and params['quantity'] == broker['amount']
    assert position.store.intent(failed['client_id'])['response'] == failed['response']
    assert position.runner.book.state(sid) == 'COMMITTED'


if __name__ == '__main__':
    database, root = map(Path, sys.argv[1:3])
    phase = sys.argv[3]
    snapshot = root/'broker.json'
    broker = single_fixture.ExecutionExchange()
    for name,value in json.loads(snapshot.read_text()).items():
        setattr(broker,name,number(value) if name=='amount' else value)

    def hold(_):
        save_broker(snapshot,broker)
        (root/'ready').touch()
        while True:
            time.sleep(.05)

    worker_turn(database, broker, [100.], phase, sleep=hold if phase=='expire' else time.sleep)
    save_broker(snapshot,broker)
