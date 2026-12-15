"""SINGLE restore recovery with isolated broker views and durable intents."""
from contextlib import closing
import json
from decimal import Decimal
from pathlib import Path
import subprocess
import sys
import time
from unittest.mock import patch

import pytest

from agentrader.bot.plans import PlanService
from agentrader.bot.single_recovery import definitely_unsent
from agentrader.bot.single_runner import SingleRunner
from agentrader.bot.execution_runner import validate_before_send
from agentrader.shared.errors import ExchangeError
from agentrader.shared.execution_owner import execution_owner, initialize_authority
from agentrader.shared.mutation_deadline import MutationDeadlineExpired
from agentrader.shared.restore_fence import MARKER, RestoreReviewRequired, check_dispatch
from agentrader.shared.state import StateStore
import test_v2_runner as singles


@pytest.fixture
def single():
    case = singles.V2RunnerTests()
    case.setUp()
    try:
        sid = case.break_even_plan()
        assert case.runner.manage(sid, True)['state'] == 'STOP_MOVED'
        session = case.store.active_session(sid)
        stop = session['stop_transitions'][-1]['proposal']['params']['clientAlgoId']
        target = session['protections'][1]['params']['clientAlgoId']
        (case.path.parent / MARKER).touch()
        case.x.calls.clear()
        yield case, sid, stop, target
    finally:
        case.tearDown()


@pytest.mark.parametrize('variant,error', [
    ('canonical', None), ('string_id', None), ('qty_alias', None),
    ('conflicting_alias', 'alternatif emir alanları'), ('invalid_price', 'geçersiz sayısal'),
])
def test_restore_moved_stop_order_evidence(single, variant, error):
    from agentrader.maintenance.restore_review import moved_stop_recovery

    case, sid, stop, _ = single
    row = case.x.algos[stop]
    if variant == 'string_id':
        row['algoId'] = str(row['algoId'])
    elif variant == 'qty_alias':
        row['qty'] = row.pop('quantity')
    elif variant == 'conflicting_alias':
        row['qty'] = '0.0001'
    elif variant == 'invalid_price':
        row['triggerPrice'] = '80_000'

    if error:
        with pytest.raises(ValueError, match=error):
            moved_stop_recovery(case.store, case.x, case.runner.service.owner)
    else:
        assert moved_stop_recovery(case.store, case.x, case.runner.service.owner) == []
    assert case.x.calls == []
    assert row['algoStatus'] == 'NEW'
    assert case.runner.book.state(sid) == 'COMMITTED'


def latest(session, kind):
    if kind == 'exit':
        return session['exits'][-1]['params']['newClientOrderId']
    if kind == 'stop':
        return session['stop_transitions'][-1]['proposal']['params']['clientAlgoId']
    return session['protections'][1]['params']['clientAlgoId']


def recovery_required(case, kind, stop, target):
    case.x.algos[target if kind == 'target' else stop].update(algoStatus='EXPIRED', updateTime=case.x.algos[target if kind == 'target' else stop].get('updateTime', 0) + 1)
    if kind == 'exit':
        case.x.price = '79999'


def assert_recovery_delivery(case, sid, kind, owned):
    (method, route, params), = case.x.calls
    cid = latest(case.store.active_session(sid), kind)
    assert method == 'POST' and params['side'] == 'SELL'
    assert case.runner.book.state(sid) == 'COMMITTED'
    if kind == 'exit':
        assert route == '/fapi/v1/order' and params['newClientOrderId'] == cid
        assert params['reduceOnly'] == 'true' and case.x.amount == 0
        assert case.x.orders[cid]['status'] == 'FILLED' and case.store.intent(cid)['state'] == 'FILLED'
    else:
        assert route == '/fapi/v1/algoOrder' and params['clientAlgoId'] == cid
        assert case.x.amount == owned > 0 and case.store.intent(cid)['state'] == 'NEW'
        assert cid in case.x.algos and case.x.algos[cid]['algoStatus'] == 'NEW'
        assert case.x.algos[cid]['orderType'] == ('STOP_MARKET' if kind == 'stop' else 'TAKE_PROFIT_MARKET')


def expire(runner, sid):
    with patch('agentrader.shared.mutation_deadline.MutationDeadline.remaining', return_value=0):
        with pytest.raises(MutationDeadlineExpired):
            runner.manage(sid, True)


def reopen(case, store):
    return SingleRunner(PlanService(store, 'local:test'), case.x, case.runner.limits)


@pytest.mark.parametrize('kind, expected', [('stop', 'STOP_MOVED'), ('target', 'MANAGING'), ('exit', 'EXIT_SUBMITTED')])
def test_repeated_expiration_restarts_with_fresh_identity_and_keeps_history(single, kind, expected):
    case, sid, stop, target = single
    if kind == 'exit':
        case.x.algos[stop].update(algoStatus='EXPIRED', updateTime=case.x.algos[stop].get('updateTime', 0) + 1)
        expire(case.runner, sid)
        stop_attempt = latest(case.store.active_session(sid), 'stop')
        stop_proof = case.store.intent(stop_attempt)
    recovery_required(case, kind, stop, target)
    history = {}
    for _ in range(2):
        with closing(StateStore(case.path)) as store:
            expire(reopen(case, store), sid)
            cid = latest(store.active_session(sid), kind)
            assert cid not in history
            history[cid] = store.intent(cid)
            assert definitely_unsent(history[cid])
    assert case.x.calls == []
    with closing(StateStore(case.path)) as store:
        runner = reopen(case, store)
        assert runner.manage(sid, True)['state'] == expected
        method, path, params = case.x.calls[0]
        assert len(case.x.calls) == 1 and method == 'POST'
        assert (params['side'], params['positionSide']) == ('SELL', 'BOTH')
        assert latest(store.active_session(sid), kind) not in history
        assert {cid: store.intent(cid) for cid in history} == history
        if kind == 'exit':
            assert path == '/fapi/v1/order' and params['reduceOnly'] == 'true'
            assert store.intent(stop_attempt) == stop_proof and definitely_unsent(stop_proof)
            assert case.x.amount == 0
            assert runner.manage(sid, True)['state'] == 'CLEANUP_REQUIRED'
        elif kind == 'target':
            assert params['closePosition'] == 'true' and case.x.algos[stop]['algoStatus'] == 'NEW'
        else:
            assert params['reduceOnly'] == 'true' and case.x.algos[target]['algoStatus'] == 'NEW'
        assert runner.book.state(sid) == 'COMMITTED'
        runner.manage(sid, True)
        assert len(case.x.calls) == 1


@pytest.mark.parametrize('failure', ['target', 'exit'])
def test_unsent_other_leg_allows_stop_first(single, failure):
    case, sid, stop, target = single
    recovery_required(case, failure, stop, target)
    expire(case.runner, sid)
    if failure == 'exit':
        case.x.price = '80001'
    else:
        case.x.algos[stop].update(algoStatus='EXPIRED', updateTime=case.x.algos[stop].get('updateTime', 0) + 1)
    assert case.runner.manage(sid, False)['state'] == 'PROTECTION_REQUIRED'
    assert case.runner.manage(sid, True)['state'] == 'STOP_MOVED'
    assert [call[2]['type'] for call in case.x.calls] == ['STOP_MARKET']
    assert case.runner.manage(sid, True)['state'] == 'MANAGING'
    assert [call[2]['type'] for call in case.x.calls] == (
        ['STOP_MARKET', 'TAKE_PROFIT_MARKET'] if failure == 'target' else ['STOP_MARKET'])
    assert case.runner.book.state(sid) == 'COMMITTED'


@pytest.mark.parametrize('kind', ['stop', 'target', 'exit'])
@pytest.mark.parametrize('state', ['SUBMITTING', 'UNKNOWN', 'REJECTED'])
def test_unproven_delivery_blocks_mutations(single, kind, state):
    case, sid, stop, target = single
    recovery_required(case, kind, stop, target)
    expire(case.runner, sid)
    cid = latest(case.store.active_session(sid), kind)
    case.store.update(cid, state)
    if kind != 'stop':
        case.x.algos[stop].update(algoStatus='EXPIRED', updateTime=case.x.algos[stop].get('updateTime', 0) + 1)
        case.x.price = '80001'
    with closing(StateStore(case.path)) as store:
        runner = reopen(case, store)
        owned = case.x.amount
        with pytest.raises((ExchangeError, ValueError)):
            runner.manage(sid, True)
        assert store.intent(cid)['state'] == state
        assert runner.book.state(sid) == 'COMMITTED' and case.x.amount == owned > 0
    assert not case.x.calls


@pytest.mark.parametrize('kind', ['stop', 'target', 'exit'])
def test_broker_open_list_contradiction_is_durable(single, kind):
    case, sid, stop, target = single
    recovery_required(case, kind, stop, target)
    expire(case.runner, sid)
    cid = latest(case.store.active_session(sid), kind)
    route, field = ('/fapi/v1/openOrders', 'clientOrderId') if kind == 'exit' else (
        '/fapi/v1/openAlgoOrders', 'clientAlgoId')
    read = case.x.get
    with patch.object(case.x, 'get', side_effect=lambda path, params=None: (
            read(path, params) + [{field: cid, 'symbol': 'BTCUSDT'}] if path == route else read(path, params))):
        with pytest.raises(ValueError):
            case.runner.manage(sid, True)
    with closing(StateStore(case.path)) as store:
        assert not definitely_unsent(store.intent(cid))
        with pytest.raises(ValueError):
            reopen(case, store).manage(sid, True)
    assert not case.x.calls


@pytest.mark.parametrize('kind', ['stop', 'target', 'exit'])
def test_acceptance_without_response_uses_original_order(single, kind):
    case, sid, stop, target = single
    recovery_required(case, kind, stop, target)
    if kind == 'exit':
        case.x.timeout = True
    else:
        case.x.algo_timeout = True
    with pytest.raises(ExchangeError, match='timeout'):
        case.runner.manage(sid, True)
    cid = latest(case.store.active_session(sid), kind)
    assert case.store.intent(cid)['state'] == 'UNKNOWN'
    broker = case.x.orders if kind == 'exit' else case.x.algos
    actual = broker.pop(cid)
    with closing(StateStore(case.path)) as store:
        runner = reopen(case, store)
        with pytest.raises(ExchangeError) as err:
            runner.manage(sid, True)
        assert err.value.code == -2013
        broker[cid] = actual | {'positionSide': 'SHORT', 'updateTime': 100}
        with pytest.raises(ValueError):
            runner.manage(sid, True)
        assert store.intent(cid)['state'] == 'UNKNOWN'
        broker[cid] = actual | {'updateTime': 200}
        runner.manage(sid, True)
        assert store.intent(cid)['state'] == ('FILLED' if kind == 'exit' else 'NEW')
        key = 'orderId' if kind == 'exit' else 'algoId'
        assert json.loads(store.intent(cid)['response'])[key] == actual[key]
        assert runner.book.state(sid) == 'COMMITTED'
        assert len(case.x.calls) == 1


@pytest.mark.parametrize('recross', [False, True])
def test_partial_exit_blocks_protection_until_terminal_and_uses_remaining_size(single, recross):
    case, sid, stop, target = single
    recovery_required(case, 'exit', stop, target)
    case.x.timeout = case.x.partial = True
    with pytest.raises(ExchangeError):
        case.runner.manage(sid, True)
    exit_id = latest(case.store.active_session(sid), 'exit')
    case.x.price = '80001'
    with pytest.raises(RestoreReviewRequired):
        case.runner.manage(sid, True)
    assert len(case.x.calls) == 1
    case.x.orders[exit_id]['status'] = 'EXPIRED'
    remaining = case.x.amount
    if recross:
        case.x.price = '79999'
    case.x.partial = False
    assert case.runner.manage(sid, True)['state'] == ('EXIT_SUBMITTED' if recross else 'STOP_MOVED')
    assert case.x.calls[-1][2]['quantity'] == str(remaining)
    assert len(case.x.calls) == 2
    assert case.x.algos[target]['algoStatus'] == 'NEW'
    assert case.runner.book.state(sid) == 'COMMITTED'


@pytest.mark.parametrize('kind', ['stop', 'target', 'exit'])
def test_absence_lookup_error_cannot_authorize_retry(single, kind):
    case, sid, stop, target = single
    recovery_required(case, kind, stop, target)
    expire(case.runner, sid)
    cid = latest(case.store.active_session(sid), kind)
    before = case.store.intent(cid)
    read = case.x.get

    def unavailable(path, params=None):
        if params and cid in params.values():
            raise ExchangeError('read failed', delivery_status='READ_FAILED', retryable=True)
        return read(path, params)

    with patch.object(case.x, 'get', side_effect=unavailable):
        with pytest.raises(ExchangeError, match='read failed'):
            case.runner.manage(sid, True)
    assert case.store.intent(cid) == before and not case.x.calls
    owned = case.x.amount
    case.runner.manage(sid, True)
    assert_recovery_delivery(case, sid, kind, owned)


@pytest.mark.parametrize('kind', ['stop', 'target', 'exit'])
def test_temporary_preflight_read_failure_is_unsent(single, kind):
    case, sid, stop, target = single
    recovery_required(case, kind, stop, target)
    transient = ExchangeError('temporary', delivery_status='READ_FAILED', retryable=True)
    with (patch('agentrader.bot.execution_runner.validate_before_send', side_effect=transient),
          patch.object(case.x, 'mutation_sequence', 0, create=True)):
        with pytest.raises(ExchangeError, match='temporary'):
            case.runner.manage(sid, True)
    cid = latest(case.store.active_session(sid), kind)
    assert definitely_unsent(case.store.intent(cid))
    assert case.store.halt_reason() is None and case.x.calls == []
    owned = case.x.amount
    case.runner.manage(sid, True)
    assert_recovery_delivery(case, sid, kind, owned)


def test_owned_target_fill_with_untriggered_expired_stop(single):
    case, sid, stop, target = single
    params = dict(symbol='BTCUSDT', side='SELL', type='MARKET', quantity=str(case.x.amount),
                  positionSide='BOTH', reduceOnly='true', newClientOrderId='target-child')
    child = case.x.request('POST', '/fapi/v1/order', params)
    case.x.algos[target].update(algoStatus='FINISHED', actualOrderId=str(child['orderId']),
                                updateTime=case.x.algos[target]['updateTime'] + 1)
    case.x.algos[stop].update(algoStatus='EXPIRED', actualQty=None, actualOrderId='',
                              triggerTime=0, actualPrice='0.000000',
                              updateTime=case.x.algos[stop]['updateTime'] + 1)
    case.x.calls.clear()
    assert case.runner.manage(sid, True)['state'] == 'CLOSED'
    assert case.runner.book.state(sid) == 'RELEASED'
    assert case.x.calls == []


def test_confirmed_flatness_can_release_after_an_unsent_exit(single):
    case, sid, stop, target = single
    recovery_required(case, 'exit', stop, target)
    expire(case.runner, sid)
    cid = latest(case.store.active_session(sid), 'exit')
    proof = case.store.intent(cid)
    # The previously active target fills as the position crosses back upward.
    params = dict(symbol='BTCUSDT', side='SELL', type='MARKET', quantity=str(case.x.amount),
                  positionSide='BOTH', reduceOnly='true', newClientOrderId='target-child')
    child = case.x.request('POST', '/fapi/v1/order', params)
    case.x.algos[target].update(algoStatus='FINISHED', actualOrderId=str(child['orderId']),
        updateTime=case.x.algos[target]['updateTime'] + 1)
    case.x.calls.clear()
    assert case.runner.manage(sid, True)['state'] == 'CLOSED'
    assert case.runner.book.state(sid) == 'RELEASED'
    assert case.store.intent(cid) == proof and case.x.calls == []


@pytest.mark.parametrize('retreat', [False, True])
def test_crossed_prepared_stop_after_exit_deadline(single, retreat):
    case, sid, stop, target = single
    recovery_required(case, 'stop', stop, target)
    with patch.object(case.store, 'reserve', side_effect=KeyboardInterrupt):
        with pytest.raises(KeyboardInterrupt):
            case.runner.manage(sid, True)
    cid = latest(case.store.active_session(sid), 'stop')
    case.x.price = '79999'
    expire(case.runner, sid)
    exit_id = latest(case.store.active_session(sid), 'exit')
    assert definitely_unsent(case.store.intent(cid)) and definitely_unsent(case.store.intent(exit_id))
    assert not case.x.calls
    if retreat:
        case.x.price = '80001'
    result = case.runner.manage(sid, True)
    assert result['state'] == ('STOP_MOVED' if retreat else 'EXIT_SUBMITTED')
    assert len(case.x.calls) == 1
    assert case.x.algos[target]['algoStatus'] == 'NEW'


def test_prepared_stop_without_intent_is_replanned_after_owned_fill(single):
    case, sid, stop, target = single
    case.x.algos[stop].update(algoStatus='EXPIRED', updateTime=case.x.algos[stop].get('updateTime', 0) + 1)
    with patch.object(case.store, 'reserve', side_effect=KeyboardInterrupt):
        with pytest.raises(KeyboardInterrupt):
            case.runner.manage(sid, True)
    prepared = latest(case.store.active_session(sid), 'stop')
    assert case.store.intent(prepared) is None
    case.x.partial = True
    params = dict(symbol='BTCUSDT', side='SELL', type='MARKET', quantity=str(case.x.amount),
                  positionSide='BOTH', reduceOnly='true', newClientOrderId='target-child')
    child = case.x.request('POST', '/fapi/v1/order', params)
    case.x.orders['target-child']['status'] = 'EXPIRED'
    case.x.algos[target].update(algoStatus='FINISHED', actualOrderId=str(child['orderId']),
        updateTime=case.x.algos[target]['updateTime'] + 1)
    case.x.calls.clear()
    assert case.runner.manage(sid, True)['state'] == 'STOP_MOVED'
    assert len(case.x.calls) == 1 and case.x.calls[0][2]['quantity'] == str(case.x.amount)
    assert latest(case.store.active_session(sid), 'stop') != prepared
    assert definitely_unsent(case.store.intent(prepared))


@pytest.mark.parametrize('kind', ['stop', 'target', 'exit'])
def test_unowned_position_change_cannot_authorize_recovery(single, kind):
    case, sid, stop, target = single
    recovery_required(case, kind, stop, target)
    expire(case.runner, sid)
    case.x.amount /= 2
    with pytest.raises(ValueError, match='pozisyon miktarı'):
        case.runner.manage(sid, True)
    assert case.x.calls == [] and case.runner.book.state(sid) == 'COMMITTED'


@pytest.mark.parametrize('kind', ['stop', 'target', 'exit'])
def test_position_change_during_preflight_prevents_dispatch(single, kind):
    case, sid, stop, target = single
    recovery_required(case, kind, stop, target)

    def changed(exchange, proposals, *args, **kwargs):
        validate_before_send(exchange, proposals, *args, **kwargs)
        case.x.amount /= 2

    with patch('agentrader.bot.execution_runner.validate_before_send', side_effect=changed):
        with pytest.raises(ValueError, match='gönderim öncesinde değişti'):
            case.runner.manage(sid, True)
    assert definitely_unsent(case.store.intent(latest(case.store.active_session(sid), kind)))
    assert not case.x.calls


def test_retreated_crossing_at_send_boundary_switches_to_stop_repair(single):
    case, sid, stop, target = single
    recovery_required(case, 'exit', stop, target)
    expire(case.runner, sid)

    def changed(exchange, proposals, *args, **kwargs):
        validate_before_send(exchange, proposals, *args, **kwargs)
        case.x.price = '80001'

    with patch('agentrader.bot.execution_runner.validate_before_send', side_effect=changed):
        with pytest.raises(ValueError, match='çıkış koşulu'):
            case.runner.manage(sid, True)
    assert definitely_unsent(case.store.intent(latest(case.store.active_session(sid), 'exit')))
    assert not case.x.calls
    assert case.runner.manage(sid, True)['state'] == 'STOP_MOVED'
    assert [call[2]['type'] for call in case.x.calls] == ['STOP_MARKET']


@pytest.mark.parametrize('fence_appears', [False, True])
def test_normal_management_retries_initial_target_preflight_read(fence_appears):
    case = singles.V2RunnerTests()
    case.setUp()
    try:
        def preflight(exchange, proposals, *args, **kwargs):
            if proposals[0]['params']['type'] == 'TAKE_PROFIT_MARKET':
                raise ExchangeError('temporary', delivery_status='READ_FAILED', retryable=True)
            return validate_before_send(exchange, proposals, *args, **kwargs)

        case.authorize()
        with patch('agentrader.bot.execution_runner.validate_before_send', side_effect=preflight):
            opening = case.open()
        assert opening['state'] == 'MONITOR_BUDGET_DEFERRED'
        assert case.store.halt_reason() is None
        sid = opening['session_id']
        cid = latest(case.store.active_session(sid), 'target')
        assert case.store.intent(cid) is None
        assert cid not in case.x.algos
        if fence_appears:
            def dispatch(method, path, params):
                (case.path.parent / MARKER).touch()
                check_dispatch(case.store.path, method, path, params)
                raise AssertionError('A normal management turn must not carry restore authorization.')

            with patch.object(case.x, 'request', side_effect=dispatch):
                with pytest.raises(RestoreReviewRequired):
                    case.runner.manage(sid, True)
            assert len(case.x.calls) == 2 and cid not in case.x.algos
        else:
            assert case.runner.manage(sid, True)['state'] == 'MANAGING'
            assert [params['type'] for _, _, params in case.x.calls] == ['MARKET', 'STOP_MARKET', 'TAKE_PROFIT_MARKET']
            assert case.store.intent(cid)['state'] == 'NEW' and cid in case.x.algos
        assert latest(case.store.active_session(sid), 'target') == cid
    finally:
        case.tearDown()


def test_guardian_restores_missing_stop_before_unsent_target():
    from agentrader.bot.recovery_guardian import recover_once

    case = singles.V2RunnerTests()
    case.setUp()
    try:
        case.plan['analysis_ref'] = 'shadow-event:' + 'a' * 64
        with (patch('agentrader.bot.execution_runner.guard_chart_entry', return_value=True),
              patch('agentrader.bot.execution_runner.require_guardian', return_value='fixture')):
            case.authorize()
            sid = case.open()['session_id']
        stop, target = [p['params']['clientAlgoId'] for p in case.store.active_session(sid)['protections']]
        (case.path.parent / MARKER).touch()
        case.x.algos[target].update(algoStatus='EXPIRED', updateTime=case.x.algos[target].get('updateTime', 0) + 1)
        expire(case.runner, sid)
        cid = latest(case.store.active_session(sid), 'target')
        proof = case.store.intent(cid)
        case.x.algos[stop].update(algoStatus='EXPIRED', updateTime=case.x.algos[stop].get('updateTime', 0) + 1)
        case.x.calls.clear()
        result = recover_once(case.store, 'local:test', case.x, case.runner.limits, execute=True)
        assert result['sessions'][0]['state'] == 'MANAGING'
        assert [params['type'] for _, _, params in case.x.calls] == ['STOP_MARKET', 'TAKE_PROFIT_MARKET']
        assert case.store.intent(cid) == proof and case.runner.book.state(sid) == 'COMMITTED'
    finally:
        case.tearDown()


@pytest.mark.parametrize('kind', ['stop', 'target', 'exit'])
@pytest.mark.parametrize('phase', ['before_prepared', 'prepared', 'transport', 'accepted', 'before_commit'])
def test_process_kill_and_cli_restart(single, tmp_path, kind, phase):
    run_interrupted_cli(single, tmp_path, kind, phase)


@pytest.mark.parametrize('phase,terminal', [('prepared', None), ('accepted', 'EXPIRED'),
                                            ('accepted', 'CANCELED'), ('transport', None),
                                            ('accepted', 'TRIGGERING')])
def test_stop_crossed_during_cli_restart(single, tmp_path, phase, terminal):
    run_interrupted_cli(single, tmp_path, 'stop', phase, crossed=True, terminal=terminal)


@pytest.mark.parametrize('conflict', ['missing', 'identity', 'status', 'read_error', 'preflight', 'preflight_price'])
def test_active_target_evidence_required_to_replace_lost_stop(single, conflict):
    case, sid, stop, target = single
    case.x.algos[stop].update(algoStatus='EXPIRED', updateTime=case.x.algos[stop].get('updateTime', 0) + 1)
    assert case.runner.manage(sid, False)['state'] == 'PROTECTION_REQUIRED'
    case.x.algos[target]['updateTime'] = 100
    read = case.x.get
    at_send = False

    def preflight(*args, **kwargs):
        nonlocal at_send
        validate_before_send(*args, **kwargs)
        at_send = True

    observed = []
    def inconsistent(path, params=None):
        rows = read(path, params)
        if path != '/fapi/v1/openAlgoOrders' or (conflict.startswith('preflight') and not at_send):
            return rows
        observed.append(at_send)
        if conflict == 'read_error':
            raise ExchangeError('read unavailable', delivery_status='READ_FAILED', retryable=True)
        if conflict in ('missing', 'preflight'):
            return [row for row in rows if row['clientAlgoId'] != target]
        override = {'algoId': -1} if conflict == 'identity' else {'algoStatus': 'EXPIRED'}
        if conflict == 'preflight_price':
            override = {'triggerPrice': '1'}
        return [row | override if row['clientAlgoId'] == target else row for row in rows]

    with (patch.object(case.x, 'get', side_effect=inconsistent),
          patch('agentrader.bot.execution_runner.validate_before_send', side_effect=preflight)):
        with pytest.raises((ExchangeError, ValueError)):
            case.runner.manage(sid, True)
    assert not case.x.calls and case.runner.book.state(sid) == 'COMMITTED'
    assert observed and (not conflict.startswith('preflight') or all(observed))
    case.x.algos[target]['updateTime'] = 200
    assert case.runner.manage(sid, True)['state'] == 'STOP_MOVED'
    assert len(case.x.calls) == 1 and case.x.algos[target]['algoStatus'] == 'NEW'


@pytest.mark.parametrize('transition', ['APPLIED', 'PREPARED', 'PROTECTION_LOST'])
def test_terminal_stop_list_conflict_cli(single, tmp_path, transition):
    case, sid, stop, target = single
    active = dict(case.x.algos[stop])
    recovery_required(case, 'stop', stop, target)
    if transition != 'APPLIED':
        case.x.algo_timeout = True
        with pytest.raises(ExchangeError):
            case.runner.manage(sid, True)
        cid = latest(case.store.active_session(sid), 'stop')
        active = dict(case.x.algos[cid])
        case.x.algos[cid].update(algoStatus='EXPIRED', updateTime=case.x.algos[cid].get('updateTime', 0) + 1)
    case.x.price = '79999'
    if transition == 'PROTECTION_LOST':
        expire(case.runner, sid)
    assert case.store.active_session(sid)['stop_transitions'][-1]['state'] == transition
    exit_id = latest(case.store.active_session(sid), 'exit')
    history = case.store.intent(exit_id)
    if transition == 'PROTECTION_LOST':
        assert definitely_unsent(history)
    initialize_authority(case.path)
    view = {key: getattr(case.x, key) for key in ('orders', 'algos', 'trades', 'price')}
    conflict_cid = active['clientAlgoId']
    case.x.algos[conflict_cid]['updateTime'] = 100
    view.update(calls=[], amount=str(case.x.amount),
                listed_algos=case.x.get('/fapi/v1/openAlgoOrders') + [active | {'updateTime': 100}])
    snapshot = tmp_path / 'broker.json'
    snapshot.write_text(json.dumps(view))
    script = Path(__file__).with_name('helpers') / 'single_recovery_process.py'
    command = [sys.executable, str(script), str(tmp_path), str(case.path), sid, 'exit', 'resume']
    for _ in range(2):
        blocked = subprocess.run(command, capture_output=True, timeout=20)
        assert blocked.returncode != 0 and json.loads(snapshot.read_text())['calls'] == []
    del view['listed_algos']
    view['algos'][conflict_cid]['updateTime'] = 200
    snapshot.write_text(json.dumps(view))
    for expected in ('EXIT_SUBMITTED', 'CLEANUP_REQUIRED'):
        recovered = subprocess.run(command, capture_output=True, timeout=20)
        assert recovered.returncode == 0 and json.loads(recovered.stdout)['state'] == expected
        [(method, path, params)] = json.loads(snapshot.read_text())['calls']
        assert (method, path, params['quantity'], params['reduceOnly']) == ('POST', '/fapi/v1/order', '0.0004', 'true')
    assert case.store.intent(exit_id) == history and case.runner.book.state(sid) == 'COMMITTED'


@pytest.mark.parametrize('field,value,late', [('quantity', '0.0001', False), ('triggerPrice', '70000', False),
                                              ('closePosition', False, False), ('triggerPrice', '70000', True)])
def test_financial_conflict_cli(single, tmp_path, field, value, late):
    case, sid, stop, target = single
    cid, lost = (target, stop) if field == 'closePosition' else (stop, target)
    case.x.algos[lost].update(algoStatus='EXPIRED', updateTime=case.x.algos[lost].get('updateTime', 0) + 1)
    case.x.algos[cid]['updateTime'] = 100
    initialize_authority(case.path)
    snapshot = tmp_path / 'broker.json'
    view = {key: getattr(case.x, key) for key in ('orders', 'algos', 'trades', 'price')}
    listed = case.x.get('/fapi/v1/openAlgoOrders')
    view.update(calls=[], amount=str(case.x.amount), late_conflict=late,
                listed_algos=[row | {field: value} if row['clientAlgoId'] == cid else row for row in listed])
    snapshot.write_text(json.dumps(view))
    command = [sys.executable, str(Path(__file__).with_name('helpers') / 'single_recovery_process.py'),
               str(tmp_path), str(case.path), sid, 'stop', 'resume']
    blocked = subprocess.run(command, capture_output=True, timeout=20)
    assert blocked.returncode != 0 and json.loads(snapshot.read_text())['calls'] == []
    del view['listed_algos']
    view['algos'][cid]['updateTime'] = 200
    snapshot.write_text(json.dumps(view))
    for _ in range(2):
        resumed = subprocess.run(command, capture_output=True, timeout=20)
        assert resumed.returncode == 0, resumed.stderr
        [(_, _, params)] = json.loads(snapshot.read_text())['calls']
        assert params['type'] == ('STOP_MARKET' if lost == stop else 'TAKE_PROFIT_MARKET')
    assert case.runner.book.state(sid) == 'COMMITTED'


@pytest.mark.parametrize('variant,allowed', [
    ('bad_price', False), ('late_bad_price', False), ('alias_conflict', False),
    ('missing_quantity', False), ('string_id', True), ('qty_alias', True),
    ('decimal', True), ('normal_alias', True),
])
def test_normalized_evidence_cli(single, tmp_path, variant, allowed):
    case, sid, stop, target = single
    case.x.algos[target].update(algoStatus='EXPIRED', updateTime=case.x.algos[target].get('updateTime', 0) + 1)
    initialize_authority(case.path)
    view = {key: getattr(case.x, key) for key in ('orders', 'algos', 'trades', 'price')}
    view.update(calls=[], amount=str(case.x.amount))
    row = case.x.algos[stop]
    if not allowed:
        row['updateTime'] = 100
    listed = case.x.get('/fapi/v1/openAlgoOrders')
    if variant in ('bad_price', 'late_bad_price'):
        view.update(listed_algos=[o | {'triggerPrice': '80_000'} if o['clientAlgoId'] == stop else o
                                  for o in listed], late_conflict=variant == 'late_bad_price')
    elif variant == 'normal_alias':
        entry = view['orders'][case.store.active_session(sid)['entry_id']]
        entry['qty'] = entry.pop('origQty')
        entry.pop('quantity', None)
        entry['orderId'] = str(entry['orderId'])
    else:
        view['listed_algos'] = listed
        if variant == 'alias_conflict':
            row['qty'] = '0.0001'
        elif variant == 'missing_quantity':
            del row['quantity']
        elif variant == 'string_id':
            row['algoId'] = str(row['algoId'])
        elif variant == 'qty_alias':
            row['qty'] = row.pop('quantity')
        else:
            row['triggerPrice'] = '80000.000'
    snapshot = tmp_path / 'broker.json'
    snapshot.write_text(json.dumps(view))
    command = [sys.executable, str(Path(__file__).with_name('helpers') / 'single_recovery_process.py'),
               str(tmp_path), str(case.path), sid, 'target', 'resume']
    if not allowed:
        blocked = subprocess.run(command, capture_output=True, timeout=20)
        assert blocked.returncode != 0 and json.loads(snapshot.read_text())['calls'] == []
        row.pop('qty', None)
        row['quantity'] = '0.0004'
        row['updateTime'] = 200
        view.pop('listed_algos', None)
        snapshot.write_text(json.dumps(view))
    for _ in range(2):
        resumed = subprocess.run(command, capture_output=True, timeout=20)
        assert resumed.returncode == 0, resumed.stderr
        data = json.loads(snapshot.read_text())
        [(method, path, params)] = data['calls']
        assert (method, path, params['type']) == ('POST', '/fapi/v1/algoOrder', 'TAKE_PROFIT_MARKET')
        assert data['algos'][stop]['algoStatus'] == 'NEW'
        target_id = latest(case.store.active_session(sid), 'target')
        assert params['clientAlgoId'] == target_id
        assert data['algos'][target_id]['algoStatus'] == 'NEW'
        assert Decimal(data['amount']) == case.x.amount > 0
        assert case.runner.book.state(sid) == 'COMMITTED'
        if variant == 'normal_alias':
            saved = case.store.intent(case.store.active_session(sid)['entry_id'])
            assert json.loads(saved['response']) == entry


def test_account_ownership_uses_the_same_quantity_and_identity(single):
    from agentrader.bot.account_ownership import AccountOwnership

    case, sid, stop, _ = single
    listed = case.x.get('/fapi/v1/openAlgoOrders')
    stop_row = case.x.algos[stop]
    stop_row['qty'] = stop_row.pop('quantity')
    stop_row['algoId'] = str(stop_row['algoId'])
    ownership = AccountOwnership(case.runner)
    proof = ownership.verify(algos=listed)
    assert proof['sessions'][0]['session_id'] == sid and proof['sessions'][0]['protected']
    stop_row['quantity'] = '0.0001'
    with pytest.raises(ValueError, match='alternatif'):
        ownership.verify(algos=listed)
    assert not case.x.calls and case.runner.book.state(sid) == 'COMMITTED'


def test_ordinary_stop_move_retries_after_last_read_conflict():
    case = singles.V2RunnerTests()
    case.setUp()
    try:
        sid = case.break_even_plan()
        for order in case.x.algos.values():
            order['updateTime'] = 100
        read = case.x.get
        at_send = False

        def preflight(*args, **kwargs):
            nonlocal at_send
            validate_before_send(*args, **kwargs)
            at_send = True

        def views(path, params=None):
            rows = read(path, params)
            if path == '/fapi/v1/openAlgoOrders' and at_send:
                return [row | {'triggerPrice': '1'} for row in rows]
            return rows

        case.x.calls.clear()
        with (patch.object(case.x, 'get', side_effect=views),
              patch('agentrader.bot.execution_runner.validate_before_send', side_effect=preflight),
              pytest.raises(ValueError)):
            case.runner.manage(sid, True)
        assert case.x.calls == []
        for order in case.x.algos.values():
            order['updateTime'] = 200
        assert case.runner.manage(sid, True)['state'] == 'STOP_MOVED'
        assert case.runner.manage(sid, True)['state'] == 'MANAGING'
        assert [method for method, _, _ in case.x.calls] == ['POST', 'DELETE']
        assert case.runner.book.state(sid) == 'COMMITTED'
    finally:
        case.tearDown()


def run_interrupted_cli(single, tmp_path, kind, phase, crossed=False, terminal=None):
    case, sid, stop, target = single
    recovery_required(case, kind, stop, target)
    expire(case.runner, sid)
    previous = latest(case.store.active_session(sid), kind)
    history = case.store.intent(previous)
    initialize_authority(case.path)
    snapshot = tmp_path / 'broker.json'
    view = {key: getattr(case.x, key) for key in ('orders', 'algos', 'trades', 'calls', 'price')}
    snapshot.write_text(json.dumps(dict(view, amount=str(case.x.amount))))
    script = Path(__file__).with_name('helpers') / 'single_recovery_process.py'
    argv = [sys.executable, str(script), str(tmp_path), str(case.path), sid, kind]
    child = subprocess.Popen(argv + [phase], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    ready = tmp_path / 'ready'
    try:
        until = time.monotonic() + 20
        while not ready.exists() and child.poll() is None and time.monotonic() < until:
            time.sleep(.02)
    finally:
        if child.poll() is None:
            child.kill()
        stdout, stderr = child.communicate(timeout=10)
    assert ready.exists(), (stdout, stderr)
    with closing(StateStore(case.path)) as store:
        cid = latest(store.active_session(sid), kind)
        assert store.intent(previous) == history
        if phase == 'before_prepared':
            assert cid == previous
        elif phase == 'prepared':
            assert cid != previous and store.intent(cid) is None
        else:
            assert cid != previous and store.intent(cid)['state'] == 'SUBMITTING'
    with execution_owner(case.path) as ledger:
        count = ledger.execute('SELECT COUNT(*) FROM interrupted_dispatch').fetchone()[0]
        assert count == int(phase in ('transport', 'accepted'))
    if crossed:
        view = json.loads(snapshot.read_text())
        view['price'] = '79999'
        if terminal:
            view['algos'][cid]['algoStatus'] = terminal
        snapshot.write_text(json.dumps(view))
        before = list(view['calls'])
        blocked = phase == 'transport' or terminal == 'TRIGGERING'
        for turn in range(2):
            resumed = subprocess.run(argv + ['resume'], capture_output=True, timeout=20)
            view = json.loads(snapshot.read_text())
            if blocked:
                assert resumed.returncode != 0 and view['calls'] == before
                continue
            assert resumed.returncode == 0, resumed.stderr
            assert json.loads(resumed.stdout)['state'] == ('EXIT_SUBMITTED' if turn == 0 else 'CLEANUP_REQUIRED')
            assert len(view['calls']) == len(before) + 1 and Decimal(view['amount']) == 0
            method, route, params = view['calls'][-1]
            assert (method, route, params['reduceOnly'], params['quantity']) == ('POST', '/fapi/v1/order', 'true', '0.0004')
            assert case.store.active_session(sid)['exits'][-1]['stop_client_id'] == cid
            if terminal:
                assert case.store.intent(cid)['state'] == terminal
            else:
                assert definitely_unsent(case.store.intent(cid))
        assert case.store.intent(previous) == history and case.runner.book.state(sid) == 'COMMITTED'
        return
    resumed = subprocess.run(argv + ['resume'], capture_output=True, timeout=20)
    view = json.loads(snapshot.read_text())
    assert len(view['calls']) == int(phase != 'transport')
    if phase == 'transport':
        assert Decimal(view['amount']) == case.x.amount
        assert resumed.returncode != 0
        assert case.store.intent(cid)['state'] == 'SUBMITTING'
    else:
        assert resumed.returncode == 0, resumed.stderr
        method, route, payload = view['calls'][0]
        assert method == 'POST' and payload['side'] == 'SELL'
        if kind == 'exit':
            assert route == '/fapi/v1/order' and payload['reduceOnly'] == 'true'
            assert Decimal(view['amount']) == 0 and view['orders'][payload['newClientOrderId']]['status'] == 'FILLED'
        else:
            assert route == '/fapi/v1/algoOrder' and Decimal(view['amount']) == case.x.amount
            order = view['algos'][payload['clientAlgoId']]
            assert order['algoStatus'] == 'NEW'
            assert order['orderType'] == ('STOP_MARKET' if kind == 'stop' else 'TAKE_PROFIT_MARKET')
        current = latest(case.store.active_session(sid), kind)
        assert payload['newClientOrderId' if kind == 'exit' else 'clientAlgoId'] == current
        assert json.loads(resumed.stdout)['state'] == (
            'CLEANUP_REQUIRED' if kind == 'exit' and phase in ('accepted', 'before_commit') else
            {'stop': 'STOP_MOVED', 'target': 'MANAGING', 'exit': 'EXIT_SUBMITTED'}[kind])
    assert case.store.intent(previous) == history
    assert case.runner.book.state(sid) == 'COMMITTED'
