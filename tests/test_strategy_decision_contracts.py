"""Strategy price decisions against a synthetic broker and independent expectations."""
import json
import time
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from agentrader.application.bot_worker import monitor
from agentrader.application.worker_readiness import WorkerReadiness
from agentrader.bot.plans import PlanService
from agentrader.bot.strategy_market import StrategyMark
from agentrader.shared.errors import ExchangeError, MarketDataDeferred
from agentrader.shared.mutation_deadline import MutationDeadline, send_mutation
from agentrader.shared.state import StateStore
from agentrader.shared.transport import _AuthorityHTTPSConnection
import test_grid_runner as grid
import test_neutral as neutral
import test_v2_runner as single
import test_shared_rate_ws as ws


@contextmanager
def session_fixture(case_class):
    case = case_class()
    case.setUp()
    try:
        yield case
    finally:
        case.tearDown()


def restart(case):
    case.store.close()
    case.store = StateStore(case.path if hasattr(case, 'path') else case.runner.store.path)
    case.service = PlanService(case.store, 'local:test')
    case.runner = type(case.runner)(case.service, case.x, case.runner.limits)


def jump_after_selection(case, selected, latest):
    get = case.x.get
    reads = []

    def read(path, params=None):
        data = get(path, params)
        if path == '/fapi/v1/premiumIndex':
            reads.append(selected if not reads else latest)
            return dict(data, markPrice=reads[-1])
        return data

    return patch.object(case.x, 'get', side_effect=read)


def post_calls(exchange, start):
    return [p for m, path, p in exchange.calls[start:] if m == 'POST' and path == '/fapi/v1/order']


@pytest.mark.parametrize('direction', ['LONG', 'SHORT'])
@pytest.mark.parametrize('count', [1, 2], ids=['single', 'batch'])
@pytest.mark.parametrize('latest,allowed', [('75725', True), ('73000', True), ('78000', False), ('72900', False)])
def test_grid_latest_band_is_same_for_single_and_batch(direction, count, latest, allowed):
    with session_fixture(grid.GridRunnerTests) as case:
        case.plan['stop'] = '71500'
        cells = (0, 1)
        if direction == 'SHORT':
            case.plan.update(direction='SHORT', stop='79200', targets=[{'price': '71000', 'fraction': '1'}])
            cells = (2, 3)
        sid = case.start()
        for cell in cells[:count]:
            case.x.fill(case.cell(cell, 'OPEN'))
        case.runner.manage(sid, True)
        for cell in cells[:count]:
            case.x.fill(case.cell(cell, 'REDUCE'))

        start = len(case.x.calls)
        known_orders = set(case.x.orders)
        with jump_after_selection(case, '75725', latest):
            outcome = case.runner.manage(sid, True)
        posts = post_calls(case.x, start)
        assert len(posts) == (count if allowed else 0)
        assert known_orders.issubset(case.x.orders)
        if allowed:
            assert outcome['state'] == ('GRID_BATCH_SUBMITTED' if count == 2 else 'GRID_ORDER_SUBMITTED')
            assert all(p['side'] == ('BUY' if direction == 'LONG' else 'SELL') for p in posts)
        else:
            assert outcome['state'] == 'ENTRY_PRICE_DEFERRED'
            assert not any(m == 'POST' for m, _, _ in case.x.calls[start:])
            assert case.store.active_session(sid)['phase'] == 'ACTIVE'
            case.x.price = '75725'
            restart(case)
            assert case.runner.manage(sid, True)['state'] in ('GRID_ORDER_SUBMITTED', 'GRID_BATCH_SUBMITTED')
            posts = post_calls(case.x, start)
            assert len(posts) == count
        ids = {p['newClientOrderId'] for p in posts}
        assert len(ids) == count and set(case.x.orders) - known_orders == ids
        for cid in ids:
            order = case.x.orders[cid]
            assert order['status'] == 'NEW' and order['side'] == ('BUY' if direction == 'LONG' else 'SELL')
            assert case.store.intent(cid)['state'] == 'NEW'
        assert case.runner.book.state(sid) == 'COMMITTED'


def test_grid_late_band_defers_mixed_open_but_sends_the_reducer():
    with session_fixture(grid.GridRunnerTests) as case:
        sid = case.start()
        case.x.fill(case.cell(1, 'OPEN'))
        case.runner.manage(sid, True)
        case.x.fill(case.cell(1, 'REDUCE'))
        case.x.fill(case.cell(0, 'OPEN'))
        start = len(case.x.calls)
        with jump_after_selection(case, '75725', '78500'):
            case.runner.manage(sid, True)
        posts = post_calls(case.x, start)
        assert len(posts) == 1 and posts[0]['reduceOnly'] == 'true' and posts[0]['price'] == '74250'
        assert case.store.active_session(sid)['phase'] == 'ACTIVE'
        assert case.runner.book.state(sid) == 'COMMITTED'
        records = [r for r in case.store.intents() if r['state'] == 'REJECTED']
        assert len(records) == 2
        assert all(json.loads(r['response']).get('reason') == 'ENTRY_PRICE_DEFERRED' for r in records)
        assert all(r['client_id'] not in case.x.orders for r in records)


def test_grid_batch_keeps_acknowledged_child_and_does_not_repost_an_unknown_child():
    with session_fixture(grid.GridRunnerTests) as case:
        sid = case.start()
        for cell in (0, 1):
            case.x.fill(case.cell(cell, 'OPEN'))
        case.runner.manage(sid, True)
        for cell in (0, 1):
            case.x.fill(case.cell(cell, 'REDUCE'))
        request = case.x.request
        submissions = []

        def lose_second_child(method, path, params):
            if method == 'POST' and path == '/fapi/v1/batchOrders':
                children = json.loads(params['batchOrders'])
                submissions.append(children)
                request('POST', '/fapi/v1/order', children[0])
                raise ExchangeError('lost', delivery_status='UNKNOWN')
            return request(method, path, params)

        with patch.object(case.x, 'request', side_effect=lose_second_child):
            with pytest.raises(ExchangeError, match='belirsiz'):
                case.runner.manage(sid, True)
            first, second = [p['newClientOrderId'] for p in submissions[0]]
            assert case.store.intent(first)['state'] == 'NEW'
            assert case.store.intent(second)['state'] == 'UNKNOWN'
            restart(case)
            with pytest.raises(ExchangeError):
                case.runner.manage(sid, True)
        assert len(submissions) == 1
        assert first in case.x.orders and second not in case.x.orders
        assert case.runner.book.state(sid) == 'COMMITTED'


@pytest.mark.parametrize('opened_side', ['LONG', 'SHORT'])
@pytest.mark.parametrize('condition', ['outside', 'band_boundary', 'passive_boundary', 'global_stop'])
def test_neutral_price_defer_and_global_stop_are_separate(opened_side, condition):
    with session_fixture(neutral.NeutralTests) as case:
        case.plan['grid'].update(lower='79200', upper='80800')
        long_entry = opened_side == 'LONG'
        case.x.prices['BTCUSDT'] = '79600' if long_entry else '80400'
        sid = case.start()
        cell = 3 if long_entry else 0
        other = 'SHORT' if long_entry else 'LONG'
        case.x.fill(case.order(cell))
        reduction = case.until_order(sid, cell)
        quantity = case.x.legs['BTCUSDT', other]
        protections = set(case.x.algos)
        latest = {
            'outside': ('81200', '78800'),
            'band_boundary': ('80800', '79200'),
            'passive_boundary': ('79600', '80400'),
            'global_stop': ('84000', '76000'),
        }[condition][not long_entry]

        start = len(case.x.calls)
        with jump_after_selection(case, '80000', latest):
            result = case.runner.manage(sid, True)
        posts = post_calls(case.x, start)
        if condition == 'global_stop':
            assert result['state'] == 'NEUTRAL_CLOSE_SUBMITTED'
            assert len(posts) == 1 and posts[0]['type'] == 'MARKET' and posts[0]['positionSide'] == other
            assert posts[0]['side'] == ('BUY' if other == 'SHORT' else 'SELL')
            assert case.x.legs['BTCUSDT', other] == 0
            assert case.runner.book.state(sid) == 'COMMITTED'
            assert case.runner.manage(sid, True)['state'] == 'CLOSED'
            assert case.runner.book.state(sid) == 'RELEASED'
        else:
            assert result['state'] == 'ENTRY_PRICE_DEFERRED'
            assert case.store.active_session(sid)['phase'] == 'ACTIVE'
            assert not posts and all(c[0] != 'DELETE' for c in case.x.calls[start:])
            assert case.x.legs['BTCUSDT', other] == quantity
            assert case.x.orders[reduction]['status'] == 'NEW'
            assert set(case.x.algos) == protections
            assert case.runner.book.state(sid) == 'COMMITTED'
            case.x.prices['BTCUSDT'] = '80000'
            restart(case)
            assert case.runner.manage(sid, True)['state'] == 'NEUTRAL_ORDER_SUBMITTED'


def worker_engine(case):
    return SimpleNamespace(store=case.store, plans=case.service, x=case.x, limits=case.runner.limits,
                           owned_session=case.store.active_session)


def health(case, sid):
    key = 'runtime_health:' + sid
    return json.loads(case.store.db.execute('SELECT value FROM control WHERE name=?', (key,)).fetchone()[0])


def mark_at(case, timestamp):
    get = case.x.get

    def read(path, params=None):
        data = get(path, params)
        return dict(data, time=timestamp) if path == '/fapi/v1/premiumIndex' else data

    return patch.object(case.x, 'get', side_effect=read)


@pytest.mark.parametrize('case_class', [single.V2RunnerTests, grid.GridRunnerTests, neutral.NeutralTests])
def test_worker_only_recovers_on_fresh_ordered_mark_after_restart(case_class):
    with session_fixture(case_class) as case:
        if case_class is single.V2RunnerTests:
            case.authorize()
            sid = case.open()['session_id']
        else:
            sid = case.start()
        start = len(case.x.calls)
        now = int(time.time() * 1000) + 100
        engine = worker_engine(case)
        with mark_at(case, now):
            monitor(engine, {})
        assert not WorkerReadiness().financial_blockers(engine, time.time())

        for timestamp in (now - 120000, now - 120000):
            with mark_at(case, timestamp):
                monitor(engine, {})
            status = health(case, sid)
            assert status['state'] == 'MARKET_DATA_DEFERRED'
            assert status['service_stopped'] is False
            assert not case.store.halt_reason()
        assert 'MARKET_DATA_DEFERRED' in WorkerReadiness().financial_blockers(engine, time.time())

        restart(case)
        engine = worker_engine(case)
        with mark_at(case, now - 10):
            monitor(engine, {})
        assert health(case, sid)['state'] == 'MARKET_DATA_DEFERRED'
        assert len(case.x.calls) == start
        with mark_at(case, now + 10):
            monitor(engine, {})
        assert not WorkerReadiness().financial_blockers(engine, time.time())


def test_stale_and_fresh_marks_do_not_remove_a_manual_halt_or_pause():
    with session_fixture(single.V2RunnerTests) as case:
        case.authorize()
        sid = case.open()['session_id']
        case.store.halt('manual halt')
        now = int(time.time() * 1000) + 100
        engine = worker_engine(case)
        start = len(case.x.calls)
        with mark_at(case, now - 120000):
            monitor(engine, {})
        assert health(case, sid)['state'] == 'MARKET_DATA_DEFERRED'
        with mark_at(case, now):
            monitor(engine, {})
        assert health(case, sid)['state'] == 'MANAGING'
        assert WorkerReadiness().financial_blockers(engine, time.time()) == ['ENTRY_HALTED']

        pause = 'bot_monitor_paused:' + sid
        with case.store.db:
            case.store.db.execute('INSERT INTO control VALUES(?,?)', (pause, '{"reason":"manual"}'))
        restart(case)
        with mark_at(case, now + 10) as read:
            monitor(worker_engine(case), {})
        read.assert_not_called()
        assert case.store.halt_reason() == 'manual halt'
        assert case.store.db.execute('SELECT value FROM control WHERE name=?', (pause,)).fetchone()[0] == '{"reason":"manual"}'
        assert len(case.x.calls) == start


def test_unknown_financial_intent_is_not_downgraded_to_market_defer():
    with session_fixture(single.V2RunnerTests) as case:
        case.authorize()
        sid = case.open()['session_id']
        case.store.reserve('uncertain', '/fapi/v1/order', {'symbol': 'BTCUSDT'})
        case.store.update('uncertain', 'UNKNOWN')
        with mark_at(case, int(time.time() * 1000) - 120000):
            monitor(worker_engine(case), {})
        assert health(case, sid)['state'] == 'SESSION_REVIEW_REQUIRED'
        with mark_at(case, int(time.time() * 1000)):
            monitor(worker_engine(case), {})
        assert case.store.intent('uncertain')['state'] == 'UNKNOWN'
        assert health(case, sid)['state'] == 'SESSION_REVIEW_REQUIRED'


def test_rest_market_mark_expires_after_connection_but_before_first_write():
    mark = StrategyMark({'symbol': 'BTCUSDT', 'time': int(time.time() * 1000), 'markPrice': '80000'},
                        'BTCUSDT', 0, 15)
    authority = MutationDeadline(time.time() + 60)
    written = []

    class Socket:
        def sendall(self, data):
            written.append(data)

    class Exchange:
        def request(self, method, path, params):
            connection = _AuthorityHTTPSConnection('127.0.0.1')
            def after_tls():
                connection.sock = Socket()
                mark.expires = time.monotonic() - 1
            connection.connect = after_tls
            connection.request(method, path)

    with pytest.raises(MarketDataDeferred) as error:
        send_mutation(Exchange(), 'POST', '/fapi/v1/order', {}, authority, market_mark=mark)
    assert error.value.delivery_status == 'NOT_SENT'
    assert authority.remaining() > 0
    assert not written


def test_ws_market_mark_expiry_is_recorded_as_not_sent():
    with session_fixture(ws.WsOrderTests) as case:
        mark = StrategyMark({'symbol': 'BTCUSDT', 'time': int(time.time() * 1000), 'markPrice': '80000'},
                            'BTCUSDT', 0, 15)
        original = case.x.ws_orders.connector

        def connect(url):
            socket = original(url)
            mark.expires = time.monotonic() - 1
            return socket

        case.x.ws_orders.connector = connect
        with pytest.raises(MarketDataDeferred):
            send_mutation(case.x, 'POST', '/fapi/v1/order', case.params, None, market_mark=mark)
        assert case.sockets[0].sent == []
        assert case.store.db.execute('SELECT state FROM ws_deliveries').fetchone()[0] == 'NOT_SENT'
