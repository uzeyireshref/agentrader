"""Terminal recovery and GRID protection authority at the last write boundary."""
from contextlib import contextmanager
import json
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from agentrader.application.bot_engine import BotEngine
from agentrader.application.bot_inbox import BotError
from agentrader.shared.errors import ExchangeError
from agentrader.shared.mutation_deadline import MutationDeadline
import test_bot_terminal as terminal
import test_grid_runner as grid
import test_neutral as neutral


@contextmanager
def fixture(cls):
    case = cls()
    case.setUp()
    try:
        yield case
    finally:
        case.tearDown()
        case.doCleanups()


@pytest.mark.parametrize('count', [1, 2], ids=['single','batch'])
@pytest.mark.parametrize('protection_lost', [False, True], ids=['stable', 'canceled-during-final-filter'])
def test_grid_dispatch_requires_current_broker_stop(protection_lost, count):
    with fixture(grid.GridRunnerTests) as case:
        sid = case.start()
        for cell in range(count):
            case.x.fill(case.cell(cell, 'OPEN'))
        case.runner.manage(sid, True)
        for cell in range(count):
            case.x.fill(case.cell(cell, 'REDUCE'))
        stop = next(a for a in case.x.algos.values() if a['type'] == 'STOP_MARKET')
        before = len(case.x.calls)
        get = case.x.get
        observed = []

        def read(path, params=None):
            value = get(path, params)
            if path == '/fapi/v1/exchangeInfo' and not observed and case.store.db.execute(
                    "SELECT 1 FROM intents WHERE path='/fapi/v1/order' AND state='SUBMITTING'").fetchone():
                observed.append(stop['algoStatus'])
                if protection_lost:
                    stop['algoStatus'] = 'CANCELED'
            return value

        runner_error = None
        with patch.object(case.x, 'get', side_effect=read):
            try:
                case.runner.manage(sid, True)
            except (ValueError, ExchangeError) as exc:
                runner_error = str(exc)
        orders = [p for method, path, p in case.x.calls[before:]
                  if method == 'POST' and path == '/fapi/v1/order' and p.get('side') == 'BUY']
        assert observed == ['NEW']
        assert len(orders) == (0 if protection_lost else count), (stop['algoStatus'], len(orders), runner_error)
        assert case.runner.book.state(sid) == 'COMMITTED'
        if protection_lost:
            assert runner_error
            rejected = [r for r in case.store.intents() if r['state'] == 'REJECTED']
            assert len(rejected) == count
            assert all(json.loads(r['response'])['delivery_status'] == 'NOT_SENT' for r in rejected)


def authorize_resume(case):
    draft, _ = case.plan_fixture()
    case.job('PREVIEW_PLAN', {'draft': draft})
    case.consent(case.process())
    opened = case.process(True)
    assert opened['state'] == 'SUCCEEDED', opened
    sid = opened['result']['session_id']
    pause_key = 'bot_monitor_paused:' + sid
    with case.store.db:
        case.store.db.execute('INSERT INTO control VALUES (?,?)', (pause_key, '{"reason":"RECONCILIATION_REQUIRED"}'))
    case.job('PREVIEW_CONTROL', {'session_id': sid, 'kind': 'RESUME_MONITOR', 'close_position': False}, 'resume')
    review = case.process()
    assert review['state'] == 'SUCCEEDED'
    case.consent(review, 'resume-consent')
    return sid, pause_key


@pytest.mark.parametrize('condition', ['fresh', 'stale', 'older', 'new-unknown', 'new-halt'])
def test_terminal_resume_requires_verified_current_baseline(condition):
    with fixture(terminal.BotTerminalTests) as case:
        sid, pause_key = authorize_resume(case)
        watermark = case.store.db.execute('SELECT value FROM control WHERE name=?',
                ('strategy_mark_time:' + sid,)).fetchone()
        assert watermark
        old = int(watermark[0])
        mark_timestamp = old if condition == 'fresh' else old-1 if condition == 'older' else None
        if condition == 'stale':
            mark_timestamp = int(time.time()*1000)-120000
        get = case.x.get
        reads = []

        def read(path, params=None):
            value = get(path, params)
            if path == '/fapi/v1/premiumIndex':
                reads.append(path)
                if condition == 'new-unknown' and case.store.intent('audit-peer-order') is None:
                    # A separate broker delivery becomes unresolved after the
                    # first resume gate, while the current session is read.
                    case.store.reserve('audit-peer-order', '/fapi/v1/order', {'symbol': 'ETHUSDT'})
                    case.store.update('audit-peer-order', 'UNKNOWN')
                if condition == 'new-halt' and not case.store.halt_reason():
                    case.store.halt('manual halt during resume')
                if mark_timestamp is not None:
                    value = dict(value, time=mark_timestamp)
            return value

        before = len(case.x.calls)
        with patch.object(case.x, 'get', side_effect=read):
            result = case.process(True)
        assert reads and len(case.x.calls) == before
        row = case.store.db.execute('SELECT value FROM control WHERE name=?', (pause_key,)).fetchone()
        if condition == 'new-unknown':
            assert case.store.intent('audit-peer-order')['state'] == 'UNKNOWN'
            assert result['error_code'] == 'MONITOR_UNCERTAIN_MUTATION'
        elif condition != 'fresh':
            if condition == 'new-halt':
                assert case.store.halt_reason() == 'manual halt during resume'
            assert result['error_code'] == 'MONITOR_RECONCILIATION_REQUIRED'
        assert (result['state'], row is not None) == (
            ('SUCCEEDED', False) if condition == 'fresh' else ('FAILED', True)
        ), (condition, result['state'], (result.get('result') or {}).get('state'),
            (result.get('result') or {}).get('reconciled_state'), row is not None)

@pytest.mark.parametrize('runner_fixture', [grid.GridRunnerTests, neutral.NeutralTests])
def test_grid_and_neutral_resume_keep_pause_until_a_fresh_mark(runner_fixture):
    with fixture(runner_fixture) as case:
        sid = case.start()
        engine = BotEngine(SimpleNamespace(owner='local:test'), case.x, case.store, case.runner.limits)
        key = 'bot_monitor_paused:' + sid
        with case.store.db:
            case.store.db.execute('INSERT INTO control VALUES (?,?)', (key, 'true'))
        before = list(case.x.calls)
        get = case.x.get
        old = int(time.time()*1000)-120000

        def stale(path, params=None):
            value = get(path, params)
            return dict(value, time=old) if path == '/fapi/v1/premiumIndex' else value

        payload = {'kind': 'RESUME_MONITOR', 'session_id': sid}
        with patch.object(case.x, 'get', side_effect=stale):
            with pytest.raises(BotError, match='MONITOR_RECONCILIATION_REQUIRED'):
                engine._confirm_control(payload, MutationDeadline(time.time()+30))
        assert case.store.db.execute('SELECT 1 FROM control WHERE name=?', (key,)).fetchone()
        assert engine._confirm_control(payload, MutationDeadline(time.time()+30))['state'] == 'MONITOR_RESUMED'
        assert not case.store.db.execute('SELECT 1 FROM control WHERE name=?', (key,)).fetchone()
        assert case.x.calls == before


def test_resume_mark_must_still_be_fresh_inside_the_commit_transaction():
    from agentrader.shared.runtime import monitor_session

    with fixture(terminal.BotTerminalTests) as case:
        sid, key = authorize_resume(case)
        original_clock = time.time
        delay = 0

        def baseline(*args, **kwargs):
            nonlocal delay
            result = next(monitor_session(*args, **kwargs))
            delay = case.engine.limits.max_age_seconds + 1
            yield result

        before = list(case.x.calls)
        with (patch('time.time', side_effect=lambda: original_clock()+delay),
              patch('agentrader.shared.runtime.monitor_session', side_effect=baseline)):
            result = case.process(True)
        assert result['error_code'] == 'MONITOR_RECONCILIATION_REQUIRED'
        assert case.store.db.execute('SELECT 1 FROM control WHERE name=?', (key,)).fetchone()
        assert case.x.calls == before


@pytest.mark.parametrize('child_id', [None, '999'], ids=['identity-pending', 'history-pending'])
def test_grid_resume_requires_child_reconciliation_independently_of_a_current_mark(child_id):
    from agentrader.shared.state import StateStore
    from test_grid_native_stop import GridNativeStopTests

    with fixture(GridNativeStopTests) as case:
        sid = case.first()
        case.x.price = '79000'
        assert case.runner.manage(sid, True)['state'] == 'GRID_STOP_MOVED'
        retired, active = [t['proposal']['params']['clientAlgoId'] for t in case.transitions()]
        if child_id is None:
            case.x.algos[active]['algoStatus'] = 'TRIGGERING'
        else:
            case.x.algos[retired]['actualOrderId'] = child_id
        key = 'bot_monitor_paused:' + sid
        with case.store.db:
            case.store.db.execute('INSERT INTO control VALUES (?,?)', (key, 'true'))
        case.store.halt('manual')
        before = list(case.x.calls)
        amount = case.x.amount

        # The same pause and mark watermark apply after reopening the durable store.
        store = StateStore(case.store.path)
        try:
            engine = BotEngine(SimpleNamespace(owner='local:test'), case.x, store, case.runner.limits)
            payload = {'kind': 'RESUME_MONITOR', 'session_id': sid}
            with patch.object(case.x, 'get', wraps=case.x.get) as reads:
                with pytest.raises(BotError, match='MONITOR_RECONCILIATION_REQUIRED'):
                    engine._confirm_control(payload, MutationDeadline(time.time()+30))
            assert any(c.args[0] == '/fapi/v1/premiumIndex' for c in reads.call_args_list) == (child_id is None)
            assert store.db.execute('SELECT value FROM control WHERE name=?', (key,)).fetchone()[0] == 'true'
            assert store.active_session(sid)['phase'] == 'STOPPING'
            assert store.halt_reason() == 'manual'

            # A terminal zero-fill child resolves the history without altering the position.
            if child_id is None:
                case.x.algos[active]['algoStatus'] = 'NEW'
            else:
                algo = case.x.algos[retired]
                case.x.orders['native-999'] = dict(symbol=algo['symbol'], side=algo['side'],
                    positionSide=algo['positionSide'], type='MARKET', clientOrderId='native-999',
                    orderId=999, origQty=str(abs(amount)), executedQty='0', status='CANCELED')
            result = engine._confirm_control(payload, MutationDeadline(time.time()+30))
            assert result['state'] == 'MONITOR_RESUMED'
            assert result['reconciled_state'] == 'GRID_CANCEL_REQUIRED'
            assert not result['order_sent']
            assert not store.db.execute('SELECT 1 FROM control WHERE name=?', (key,)).fetchone()
            assert store.halt_reason() == 'manual'
        finally:
            store.close()
        assert case.x.calls == before and case.x.amount == amount
        assert case.x.algos[active]['algoStatus'] == 'NEW'
        assert case.runner.book.state(sid) == 'COMMITTED'


def test_reconciled_status_alone_cannot_reuse_previous_mark_for_resume():
    from agentrader.shared.runtime import monitor_session

    with fixture(terminal.BotTerminalTests) as case:
        sid, key = authorize_resume(case)
        watermark = case.store.db.execute('SELECT value FROM control WHERE name=?',
            ('strategy_mark_time:' + sid,)).fetchone()[0]
        before = list(case.x.calls)

        def baseline(*args, **kwargs):
            # Keep actual account reconciliation, but omit the required mark attestation.
            with patch('agentrader.bot.execution_runner.record_mark'):
                yield next(monitor_session(*args, **kwargs))

        with patch('agentrader.shared.runtime.monitor_session', side_effect=baseline):
            result = case.process(True)
        assert result['error_code'] == 'MONITOR_RECONCILIATION_REQUIRED'
        assert case.store.db.execute('SELECT 1 FROM control WHERE name=?', (key,)).fetchone()
        assert case.store.db.execute('SELECT value FROM control WHERE name=?',
            ('strategy_mark_time:' + sid,)).fetchone()[0] == watermark
        assert case.x.calls == before


def test_neutral_recovery_cannot_retire_one_protection_while_another_child_is_pending():
    with fixture(neutral.NeutralTests) as case:
        sid = case.start()
        case.x.fill(case.order(0))
        reduction = case.until_order(sid, 0)
        case.x.fill(reduction)
        take_profit = next(algo for algo in case.x.algos.values()
                           if algo['positionSide'] == 'LONG' and algo['type'] == 'TAKE_PROFIT_MARKET')
        take_profit['algoStatus'] = 'TRIGGERING'
        key = 'bot_monitor_paused:' + sid
        with case.store.db:
            case.store.db.execute('INSERT INTO control VALUES (?,?)', (key, 'true'))
        engine = BotEngine(SimpleNamespace(owner='local:test'), case.x, case.store, case.limits)
        payload = {'kind': 'RESUME_MONITOR', 'session_id': sid}
        before = list(case.x.calls)
        baseline = case.runner.manage(sid, False)
        assert baseline['state'] == 'NEUTRAL_PROTECTION_RETIRE_REQUIRED'
        assert baseline['reconciliation_pending']
        with pytest.raises(BotError, match='MONITOR_RECONCILIATION_REQUIRED'):
            engine._confirm_control(payload, MutationDeadline(time.time()+30))
        assert case.store.db.execute('SELECT 1 FROM control WHERE name=?', (key,)).fetchone()

        take_profit['algoStatus'] = 'NEW'
        result = engine._confirm_control(payload, MutationDeadline(time.time()+30))
        assert result['reconciled_state'] == 'NEUTRAL_PROTECTION_RETIRE_REQUIRED'
        assert not result['order_sent']
        assert not case.store.db.execute('SELECT 1 FROM control WHERE name=?', (key,)).fetchone()
        assert case.x.calls == before and case.runner.book.state(sid) == 'COMMITTED'


def authorize_fixture_resume(case, request, sid):
    from dataclasses import replace

    settings = replace(request.settings, execution_database=case.store.path, owner=case.service.owner)
    request.inbox.settings = settings
    request.engine = BotEngine(settings, case.x, case.store, case.runner.limits)
    pause_key = 'bot_monitor_paused:' + sid
    with case.store.db:
        case.store.db.execute('INSERT INTO control VALUES (?,?)', (pause_key, 'true'))
    request.job('PREVIEW_CONTROL', {'kind': 'RESUME_MONITOR', 'session_id': sid, 'close_position': False})
    preview = request.process()
    assert preview['state'] == 'SUCCEEDED', preview
    request.consent(preview)
    return pause_key


@pytest.mark.parametrize('evidence', [
    'missing-identity', 'missing-order', 'nonterminal-order', 'missing-fill', 'wrong-side', 'complete',
])
def test_terminal_resume_requires_a_reconciled_finished_conditional_child(evidence):
    from copy import deepcopy

    with fixture(neutral.NeutralTests) as case, fixture(terminal.BotTerminalTests) as request:
        sid = case.start()
        case.x.fill(case.order(0))
        case.until_order(sid, 0)  # Installs both native protections before returning the reduction.
        case.x.fire('LONG', 'TAKE_PROFIT_MARKET')
        child_key = next(k for k in case.x.orders if k.startswith('native-child-'))
        child = case.x.orders[child_key]
        algo = next(a for a in case.x.algos.values() if a.get('actualOrderId') == str(child['orderId']))
        assert algo['algoStatus'] == 'FINISHED'
        if evidence == 'missing-identity':
            algo.pop('actualOrderId')
            del case.x.orders[child_key]
        elif evidence == 'missing-order':
            del case.x.orders[child_key]
        elif evidence == 'nonterminal-order':
            child.update(status='NEW', executedQty='0')
        elif evidence == 'missing-fill':
            case.x.trades = [t for t in case.x.trades if t['orderId'] != child['orderId']]
        elif evidence == 'wrong-side':
            child['positionSide'] = 'SHORT'

        pause_key = authorize_fixture_resume(case, request, sid)
        before = (list(case.x.calls), dict(case.x.legs), deepcopy(case.x.algos))
        result = request.process(True)
        paused = case.store.db.execute('SELECT 1 FROM control WHERE name=?', (pause_key,)).fetchone()
        assert before == (case.x.calls, case.x.legs, case.x.algos)
        assert case.runner.book.state(sid) == 'COMMITTED'
        if evidence == 'complete':
            assert result['state'] == 'SUCCEEDED' and result['result']['state'] == 'MONITOR_RESUMED', result
            assert not paused and not result['result']['order_sent']
        else:
            assert result['state'] == 'FAILED' and paused, result


def test_terminal_grid_resume_accepts_reconciled_canceled_parent_without_child():
    from test_grid_native_stop import GridNativeStopTests

    with fixture(GridNativeStopTests) as case, fixture(terminal.BotTerminalTests) as request:
        sid = case.first()
        case.x.price = '79000'
        assert case.runner.manage(sid, True)['state'] == 'GRID_STOP_MOVED'
        retired = case.transitions()[0]['proposal']['params']['clientAlgoId']
        assert case.x.algos[retired]['algoStatus'] == 'CANCELED'
        assert not case.x.algos[retired].get('actualOrderId')
        pause_key = authorize_fixture_resume(case, request, sid)
        before = (list(case.x.calls), case.x.amount)
        result = request.process(True)
        assert result['state'] == 'SUCCEEDED' and result['result']['state'] == 'MONITOR_RESUMED', result
        assert not result['result']['order_sent']
        assert not case.store.db.execute('SELECT 1 FROM control WHERE name=?', (pause_key,)).fetchone()
        assert before == (case.x.calls, case.x.amount) and case.runner.book.state(sid) == 'COMMITTED'


@pytest.mark.parametrize('algo_status', ['NEW', 'FINISHED'])
def test_terminal_single_exit_requires_complete_conditional_evidence(algo_status):
    with fixture(terminal.BotTerminalTests) as case:
        sid, pause_key = authorize_resume(case)
        stop = next(a for a in case.x.algos.values() if a['orderType'] == 'STOP_MARKET')
        stop['algoStatus'] = algo_status
        case.x.price = '77000'
        before = (list(case.x.calls), case.x.amount)
        result = case.process(True)
        paused = case.store.db.execute('SELECT 1 FROM control WHERE name=?', (pause_key,)).fetchone()
        assert before == (case.x.calls, case.x.amount)
        if algo_status == 'NEW':
            assert result['state'] == 'SUCCEEDED', result
            assert result['result']['reconciled_state'] == 'EXIT_REQUIRED' and not paused
            assert not result['result']['order_sent']
        else:
            assert result['state'] == 'FAILED' and paused, result
