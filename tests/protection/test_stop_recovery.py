"""R.2-01 independent acceptance counterexamples at the SINGLE entry points."""
from types import SimpleNamespace

import pytest

from stop_rejection import ALGO, case, failed_open
from agentrader.application.bot_engine import BotEngine
from agentrader.application.queries import execution_status
from agentrader.bot import single_recovery
from agentrader.bot.recovery_guardian import recover_once
from agentrader.bot.single_recovery import CONFIRMED_SL_REJECTIONS
from agentrader.bot.plans import PlanService
from agentrader.bot.single_runner import SingleRunner
from agentrader.shared.errors import ExchangeError
from agentrader.shared.execution_owner import ExecutionAuthorityDenied
from agentrader.shared.restore_fence import MARKER, RestoreReviewRequired, check_dispatch
from agentrader.shared.runtime import monitor_session, supervise_session
from agentrader.shared.state import StateStore


@pytest.mark.parametrize('short, hedge, loss', [
    (False, False, None), (True, False, None), (True, True, None),
    (False, False, 'algo_timeout'), (False, False, 'cancel_timeout'),
])
def test_break_even_handover(case, short, hedge, loss):
    x = case.x
    if hedge:
        case.plan['position_mode'] = case.snap['position_mode'] = 'hedge'
        x.hedge = True
    sid = case.break_even_plan(short=short)
    old = next(k for k, a in x.algos.items() if a['type'] == 'STOP_MARKET')
    start = len(x.calls)
    if loss:
        setattr(x, loss, True)
        with pytest.raises(ExchangeError) as error:
            case.runner.manage(sid, True)
        assert error.value.delivery_status == 'UNKNOWN'
        if loss == 'algo_timeout':
            assert x.algos[old]['algoStatus'] == 'NEW'
            case.restart()
    assert case.runner.manage(sid, True)['state'] == 'STOP_MOVED'
    assert [(m, path) for m, path, _ in x.calls[start:]] == [('POST', ALGO), ('DELETE', ALGO)]
    new, cancel = (p for _, _, p in x.calls[start:])
    assert case.runner.manage(sid, True)['state'] == 'MANAGING'
    assert len(x.calls) == start + 2
    assert cancel['clientAlgoId'] == old and x.algos[old]['algoStatus'] == 'CANCELED'
    assert [k for k, a in x.algos.items() if a['type'] == 'STOP_MARKET' and a['algoStatus'] == 'NEW'] == [new['clientAlgoId']]
    assert new['side'] == ('BUY' if short else 'SELL')
    assert new['triggerPrice'] == '80000' and new['quantity'] == '0.0004'
    if hedge:
        assert new['positionSide'] == 'SHORT' and 'reduceOnly' not in new
    else:
        assert new['reduceOnly'] == 'true'
    assert case.runner.book.state(sid) == 'COMMITTED'


@pytest.mark.parametrize('delayed', [False, True])
def test_lost_break_even_fills_before_restart_and_reconciles_on_close(case, monkeypatch, delayed):
    sid = case.break_even_plan()
    x = case.x
    start = len(x.calls)
    x.algo_timeout = True
    with pytest.raises(ExchangeError):
        case.runner.manage(sid, True)
    cid = case.runner._session(sid)['stop_transitions'][-1]['proposal']['params']['clientAlgoId']
    assert [(m, path, p['clientAlgoId']) for m, path, p in x.calls[start:]] == [('POST', ALGO, cid)]
    stop = x.algos[cid]
    target = next(a for a in x.algos.values() if a['type'] == 'TAKE_PROFIT_MARKET')
    child = x.request('POST', '/fapi/v1/order', dict(symbol='BTCUSDT', side='SELL',
        positionSide='BOTH', type='MARKET', quantity='0.0004', newClientOrderId='native'))
    stop.update(algoStatus='FINISHED', actualOrderId=str(child['orderId']), updateTime=2)
    assert x.amount == 0
    start = len(x.calls)
    if delayed:
        request = x.request

        def defer(method, path, params):
            if method == 'DELETE' and params.get('clientAlgoId') == target['clientAlgoId']:
                x.calls.append((method, path, params))
                raise ExchangeError('cancel timeout', delivery_status='UNKNOWN')
            return request(method, path, params)

        monkeypatch.setattr(x, 'request', defer)
        for _ in range(2):
            assert case.restart().manage(sid, True)['state'] == 'CLEANUP_REQUIRED'
            assert target['algoStatus'] == 'NEW' and case.runner.book.state(sid) == 'COMMITTED'
        target.update(algoStatus='CANCELED', updateTime=target['updateTime'] + 1)
    assert case.restart().manage(sid, True)['state'] == 'CLOSED'
    assert case.runner.book.state(sid) == 'RELEASED'
    assert case.store.intent(cid)['state'] == 'FINISHED'
    assert target['algoStatus'] == 'CANCELED'
    assert all(m == 'DELETE' for m, _, _ in x.calls[start:])
    assert sum(p['clientAlgoId'] == target['clientAlgoId'] for _, _, p in x.calls[start:]) == 1


@pytest.mark.parametrize('detail_status', ['CANCELED', 'EXPIRED'])
@pytest.mark.parametrize('entrypoint', ['runner', 'guardian'])
def test_unconfirmed_terminal_sl_does_not_authorize_exit(case, detail_status, entrypoint):
    assert not CONFIRMED_SL_REJECTIONS
    sid, original, posts, _ = failed_open(case, chart=entrypoint == 'guardian')
    params = case.store.active_session(sid)['protections'][0]['params']
    case.x.algos[original] = dict(params, algoId=1, algoStatus=detail_status, orderType='STOP_MARKET')
    case.x.price = '78000'
    before = len(case.x.calls)
    owned = case.x.amount
    if entrypoint == 'guardian':
        report = recover_once(case.store, case.service.owner, case.x, case.runner.limits, execute=True)['sessions'][0]
    else:
        report = case.runner.manage(sid, True)
    new_posts = posts[2:]
    wire = case.x.calls[before:]
    assert owned > 0
    assert not new_posts, f'Unexpected post after unconfirmed stop: {new_posts}'
    assert report['state'] == 'CRITICAL_UNPROTECTED'
    assert not wire and case.x.amount == owned and case.runner.book.state(sid) == 'COMMITTED'


def test_original_conflict_keeps_reconciling(case):
    sid, original, posts, lookups = failed_open(case, chart=True)
    params = case.store.active_session(sid)['protections'][0]['params']
    get_order = case.x.get

    def get(path, query=None):
        if path == '/fapi/v1/openAlgoOrders':
            return [dict(params, algoId=1, algoStatus='NEW', orderType='STOP_MARKET')]
        return get_order(path, query)

    case.x.get = get
    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    assert case.store.intent(original)['state'] == 'UNKNOWN'
    case.x.algos[original] = dict(params, algoId=1, algoStatus='NEW', orderType='STOP_MARKET')
    before = lookups.count((ALGO, {'clientAlgoId': original}))
    result = case.runner.manage(sid, True)
    assert result['state'] == 'CRITICAL_UNPROTECTED' and result['reconciliation_pending']
    assert result['operator_required'] and not result['executed'] and not result['automatic_resend']
    live = recover_once(case.store, case.service.owner, case.x, case.runner.limits, execute=True)
    delta = lookups.count((ALGO, {'clientAlgoId': original})) - before
    assert delta >= 2 and len(posts) == 2
    assert case.runner.book.state(sid) == 'COMMITTED' and case.x.amount > 0
    assert [cid for path, cid in posts if path == ALGO].count(original) == 1
    assert live['sessions'][0]['state'] == 'CRITICAL_UNPROTECTED'


def test_initial_sl_submitting_outage_preserves_observation(case):
    sid, original, posts, _ = failed_open(case, chart=True)
    case.store.update(original, 'SUBMITTING', None)
    get_order = case.x.get

    def get(path, query=None):
        if path == ALGO:
            raise ExchangeError('synthetic broker read outage', delivery_status='READ_FAILED', retryable=True)
        return get_order(path, query)

    case.x.get = get
    turns = list(monitor_session(case.runner, sid, execute=True, iterations=2, sleep=lambda _: None))
    live = recover_once(case.store, case.service.owner, case.x, case.runner.limits, execute=True)
    assert len(posts) == 2 and case.runner.book.state(sid) == 'COMMITTED'
    assert len(turns) == 2
    assert all(isinstance(turn, dict) and turn['state'] == 'CRITICAL_UNPROTECTED' for turn in turns)
    assert live['sessions'][0]['state'] == 'CRITICAL_UNPROTECTED'


def test_critical_stop_loss_is_not_published_as_protected(case):
    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    assert session['status'] == 'PROTECTED'
    assert case.runner.manage(sid)['status'] == 'protected'
    original = session['protections'][0]['params']['clientAlgoId']
    assert len(case.x.algos) == 2
    case.x.algos[original]['algoStatus'] = 'REJECTED'
    get_order = case.x.get

    def get(path, query=None):
        if path == '/fapi/v3/account':
            return {'assets': [], 'positions': [], 'availableBalance': '100'}
        return get_order(path, query)

    case.x.get = get
    calls_before = len(case.x.calls)
    result = supervise_session(case.runner, sid, execute=True, emit=lambda _: None)
    owner = case.service.owner
    engine = BotEngine(SimpleNamespace(owner=owner), case.x, case.store, case.runner.limits)
    projected, = engine.snapshot('BTCUSDT')['sessions']
    local, = execution_status(case.path, owner)['active_sessions']
    stored = case.store.active_session(sid)['status']
    assert case.x.amount > 0 and len(case.x.calls) == calls_before
    assert result['state'] == projected['runtime_health']['state'] == 'CRITICAL_UNPROTECTED'
    assert stored == projected['state'] == local['state'] == 'CRITICAL_UNPROTECTED'
    case.store.close()
    case.store = StateStore(case.path)
    assert case.store.active_session(sid)['status'] == 'CRITICAL_UNPROTECTED'


def test_conflict_across_restart_requires_newer_matching_stop_views(case):
    sid, original, posts, lookups = failed_open(case, chart=True)
    session = case.store.active_session(sid)
    params = session['protections'][0]['params']
    stop = dict(params, algoId=1, algoStatus='NEW', orderType='STOP_MARKET', updateTime=1000)
    get_order = case.x.get
    case.x.get = lambda path, query=None: [stop] if path == '/fapi/v1/openAlgoOrders' else get_order(path, query)
    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'

    owner = case.service.owner
    case.store.close()
    case.store = StateStore(case.path)
    runner = SingleRunner(PlanService(case.store, owner), case.x, case.runner.limits)
    case.x.algos[original] = stop.copy()
    before = lookups.count((ALGO, {'clientAlgoId': original}))
    report = recover_once(case.store, owner, case.x, runner.limits, execute=True)
    assert lookups.count((ALGO, {'clientAlgoId': original})) > before
    assert report['sessions'][0]['state'] == 'CRITICAL_UNPROTECTED'
    assert len(posts) == 2 and runner.book.state(sid) == 'COMMITTED'

    owned = case.x.amount
    stop['updateTime'] += 1
    case.x.algos[original] = stop.copy()
    case.x.get = get_order
    assert runner.manage(sid, True)['state'] == 'MANAGING'
    assert case.store.intent(original)['state'] == 'NEW'
    current = case.store.active_session(sid)
    assert current['status'] == 'PROTECTED'
    target = current['protections'][1]['params']['clientAlgoId']
    assert len(posts) == 3 and posts[-1] == (ALGO, target)
    assert {cid: row['orderType'] for cid, row in case.x.algos.items() if row['algoStatus'] == 'NEW'} == {
        original: 'STOP_MARKET', target: 'TAKE_PROFIT_MARKET',
    }
    assert case.x.amount == owned > 0 and runner.book.state(sid) == 'COMMITTED'
    assert [cid for path, cid in posts if path == ALGO].count(original) == 1


@pytest.mark.parametrize('error', [
    ExchangeError('permanent broker read failure', delivery_status='READ_FAILED'),
    ExecutionAuthorityDenied('authority withdrawn'),
    RestoreReviewRequired(),
], ids=['permanent-read', 'authority', 'restore-fence'])
def test_recovery_does_not_treat_permanent_errors_as_transient(case, error):
    sid, _, posts, _ = failed_open(case)
    get_order = case.x.get

    def get(path, query=None):
        if path == ALGO:
            raise error
        return get_order(path, query)

    case.x.get = get
    with pytest.raises(type(error)) as raised:
        case.runner.manage(sid, True)
    assert raised.value is error
    assert len(posts) == 2 and case.runner.book.state(sid) == 'COMMITTED'


@pytest.mark.parametrize('status', ['CANCELED', 'EXPIRED'])
def test_restore_fence_does_not_authorize_exit_after_unverified_sl_failure(case, status):
    sid, original, posts, _ = failed_open(case)
    params = case.store.active_session(sid)['protections'][0]['params']
    case.x.algos[original] = dict(params, algoId=1, algoStatus=status, orderType='STOP_MARKET', updateTime=1000)
    (case.path.parent / MARKER).touch()
    case.x.price = '78000'
    send = case.x.request

    def fenced_request(method, path, params):
        if method == 'POST':
            check_dispatch(case.path, method, path, params, case.store.db)
        return send(method, path, params)

    case.x.request = fenced_request
    with pytest.raises(RestoreReviewRequired):
        case.runner.manage(sid, True)
    assert len(posts) == 2 and case.x.amount > 0
    assert case.store.active_session(sid)['status'] == 'CRITICAL_UNPROTECTED'
    assert case.runner.book.state(sid) == 'COMMITTED'


def test_conflicted_original_is_still_checked_after_repair_proposal(case, monkeypatch):
    monkeypatch.setattr(single_recovery, 'CONFIRMED_SL_REJECTIONS', {(-2021, 400): 0})
    sid, original, posts, lookups = failed_open(case, chart=True)
    assert case.runner.manage(sid, True)['state'] == 'PROTECTION_PENDING'
    session = case.store.active_session(sid)
    replacement = session['protections'][0]['params']['clientAlgoId']
    params = session['sl_repair']['params']
    broker_get = case.x.get

    def delayed_original(path, query=None):
        if path == ALGO and query == {'clientAlgoId': original}:
            lookups.append((path, query))
            return dict(params, algoId=123, algoStatus='NEW', orderType='STOP_MARKET', updateTime=1000)
        return broker_get(path, query)

    case.x.get = delayed_original
    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    assert case.store.intent(original)['state'] == 'UNKNOWN'
    before = lookups.count((ALGO, {'clientAlgoId': original}))
    report = recover_once(case.store, case.service.owner, case.x, case.runner.limits, execute=True)
    assert lookups.count((ALGO, {'clientAlgoId': original})) > before
    assert report['sessions'][0]['state'] == 'CRITICAL_UNPROTECTED'
    assert len(posts) == 3 and posts[-1] == (ALGO, replacement)
    assert case.x.amount > 0 and case.runner.book.state(sid) == 'COMMITTED'
    assert case.store.active_session(sid)['sl_repair']['params']['clientAlgoId'] == original
