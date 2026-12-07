"""SINGLE SL-rejection recovery through the normal runner and guardian."""
import copy
import json
import time
from unittest.mock import patch

import pytest

import test_v2_runner as fixtures
from agentrader.bot import single_recovery
from agentrader.bot.recovery_guardian import recover_once
from agentrader.bot.single_recovery import definitely_unsent, require_absent
from agentrader.bot.v2_runner import V2Runner
from agentrader.shared.errors import ExchangeError
from agentrader.shared.runtime import monitor_session
from agentrader.shared.state import StateStore


ALGO = '/fapi/v1/algoOrder'
NORMAL = '/fapi/v1/order'


@pytest.fixture
def case():
    context = fixtures.V2RunnerTests()
    context.setUp()
    try:
        yield context
    finally:
        context.tearDown()


def failed_open(case, delivery='REJECTED', code=-2021, *, accepted=False, chart=False, followup=None):
    original_request = case.x.request
    original_get = case.x.get
    commits, lookups = [], []
    first_stop = True
    tick = 0

    def read(path, params=None):
        nonlocal tick
        lookups.append((path, params))
        result = original_get(path, params)
        if path == '/fapi/v1/premiumIndex':
            tick = max(tick + 1, int(time.time() * 1000))
            result['time'] = tick
        return result

    def send(method, path, params):
        nonlocal first_stop
        if method == 'POST':
            cid = params.get('clientAlgoId', params.get('newClientOrderId'))
            row = case.store.intent(cid)
            assert row and row['state'] == 'SUBMITTING' and json.loads(row['params']) == params
            assert not case.store.db.in_transaction
            commits.append((path, cid))
        if method == 'POST' and path == ALGO and params['type'] == 'STOP_MARKET' and first_stop:
            first_stop = False
            if accepted:
                original_request(method, path, params)
            else:
                case.x.calls.append((method, path, copy.deepcopy(params)))
            raise ExchangeError('synthetic delivery', code, 400 if delivery == 'REJECTED' else 503,
                                delivery_status=delivery)
        if method == 'POST' and followup:
            followup(path, params)
        return original_request(method, path, params)

    case.x.get = read
    case.x.request = send
    if chart:
        case.plan['analysis_ref'] = 'shadow-event:' + 'a' * 64
    case.authorize()
    with (patch('agentrader.bot.v2_runner.guard_chart_entry', return_value=chart),
          patch('agentrader.bot.v2_runner.require_guardian', return_value='fixture'),
          pytest.raises(ExchangeError)):
        case.open()
    session = case.store.sessions()[0]
    cid = session['protections'][0]['params']['clientAlgoId']
    return session['id'], cid, commits, lookups


def test_unverified_rejection_keeps_monitoring_after_stop_crossing(case):
    sid, original, posts, lookups = failed_open(case)
    case.x.price = '78000'
    turns = list(monitor_session(case.runner, sid, execute=True, iterations=2, sleep=lambda _: None))
    assert len(turns) == 2 and all(turn['state'] == 'CRITICAL_UNPROTECTED' for turn in turns)
    assert all(turn['operator_required'] and not turn['automatic_resend'] for turn in turns)
    assert (ALGO, {'clientAlgoId': original}) in lookups
    assert len(posts) == 2 and case.store.halt_reason()
    assert case.runner.book.state(sid) != 'RELEASED'
    assert not definitely_unsent(case.store.intent(original))
    with pytest.raises(ValueError, match='teslimatı belirsiz'):
        require_absent(case.store, case.x, case.store.sessions()[0]['protections'][0])


@pytest.mark.parametrize('seen', [False, True], ids=['not-visible', 'active-by-original-cid'])
def test_unknown_stop_queries_original_identity_without_second_stop(case, seen):
    sid, original, posts, lookups = failed_open(case, 'UNKNOWN', -1007, accepted=seen)
    result = case.runner.manage(sid, True)
    assert (ALGO, {'clientAlgoId': original}) in lookups
    assert sum(path == ALGO and cid == original for path, cid in posts) == 1
    if seen:
        assert result['state'] == 'MANAGING' and case.store.intent(original)['state'] == 'NEW'
    else:
        assert result['state'] == 'CRITICAL_UNPROTECTED' and len(posts) == 2
        assert case.store.intent(original)['state'] == 'UNKNOWN'


def test_guardian_keeps_unverified_rejection_in_observation(case):
    sid, original, posts, lookups = failed_open(case, chart=True)
    case.x.price = '78000'
    for _ in range(2):
        report = recover_once(case.store, case.service.owner, case.x, case.runner.limits, execute=True)
        assert report['sessions'][0]['state'] == 'CRITICAL_UNPROTECTED'
        assert report['sessions'][0]['executed'] is False
        assert report['state'] == 'NEEDS_REVIEW'
    assert (ALGO, {'clientAlgoId': original}) in lookups
    assert len(posts) == 2 and case.runner.book.state(sid) != 'RELEASED'


def test_observation_retains_risk_when_broker_reads_fail(case):
    sid, original, posts, _ = failed_open(case)
    original_get = case.x.get

    def get(path, params=None):
        if path == ALGO:
            raise ExchangeError('synthetic read outage', delivery_status='READ_FAILED', retryable=True)
        return original_get(path, params)

    case.x.get = get
    result = case.runner.manage(sid, True)
    assert result['state'] == 'CRITICAL_UNPROTECTED' and result['reconciliation_pending']
    assert len(posts) == 2 and case.store.intent(original)['state'] == 'REJECTED'
    assert case.runner.book.state(sid) != 'RELEASED'


def test_verified_test_fixture_repair_uses_a_single_new_cid(case, monkeypatch):
    # This capability exists only in the synthetic test environment.
    monkeypatch.setattr(single_recovery, 'CONFIRMED_SL_REJECTIONS', {(-2021, 400): 0}, raising=False)
    sid, original, posts, _ = failed_open(case)
    case.runner.manage(sid, True)
    replacement = case.store.active_session(sid)['protections'][0]['params']['clientAlgoId']
    assert replacement != original
    assert (ALGO, replacement) in posts
    restarted = V2Runner(case.service, case.x, case.runner.limits)
    restarted.manage(sid, True)
    assert sum(cid == replacement for _, cid in posts) == 1
    assert sum(cid == original for _, cid in posts) == 1


def test_verified_test_fixture_crossed_stop_only_reduces_owned_amount(case, monkeypatch):
    monkeypatch.setattr(single_recovery, 'CONFIRMED_SL_REJECTIONS', {(-2021, 400): 0}, raising=False)
    sid, original, posts, _ = failed_open(case)
    owned = case.x.amount
    case.x.price = '78000'
    assert case.runner.manage(sid, True)['state'] == 'EXIT_SUBMITTED'
    assert len(posts) == 3 and posts[-1][0] == NORMAL
    exit_order = case.x.orders[posts[-1][1]]
    assert exit_order['reduceOnly'] == 'true' and exit_order['side'] == 'SELL'
    assert fixtures.number(exit_order['origQty']) <= owned
    assert case.runner.manage(sid, True)['state'] == 'CLOSED'
    assert len(posts) == 3 and sum(cid == original for _, cid in posts) == 1


def test_verified_test_fixture_target_contact_does_not_authorize_exit(case, monkeypatch):
    monkeypatch.setattr(single_recovery, 'CONFIRMED_SL_REJECTIONS', {(-2021, 400): 0}, raising=False)
    sid, _, posts, _ = failed_open(case)
    case.x.price = '100000'
    case.runner.manage(sid, True)
    assert [endpoint for endpoint, _ in posts].count(NORMAL) == 1


def test_original_not_sent_uses_existing_absence_contract(case):
    sid, original, posts, _ = failed_open(case, 'NOT_SENT')
    assert definitely_unsent(case.store.intent(original))
    case.runner.manage(sid, True)
    replacement = case.store.sessions()[0]['protections'][0]['params']['clientAlgoId']
    assert (ALGO, replacement) in posts and replacement != original
    assert sum(cid == original for _, cid in posts) == 1


@pytest.mark.parametrize('delivery', ['REJECTED', 'NOT_SENT', 'UNKNOWN'])
def test_repair_attempt_is_not_replenished_after_database_reopen(case, monkeypatch, delivery):
    monkeypatch.setattr(single_recovery, 'CONFIRMED_SL_REJECTIONS', {(-2021, 400): 0}, raising=False)

    def followup(path, params):
        if path == ALGO and params['type'] == 'STOP_MARKET':
            raise ExchangeError('synthetic repair failure', -2021, 400, delivery_status=delivery)

    sid, original, posts, _ = failed_open(case, followup=followup)
    case.runner.manage(sid, True)
    case.store.close()
    case.store = StateStore(case.path)
    case.service = fixtures.PlanService(case.store, case.service.owner)
    restarted = V2Runner(case.service, case.x, case.runner.limits)
    for _ in range(2):
        assert restarted.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    attempts = [cid for endpoint, cid in posts if endpoint == ALGO]
    assert len(attempts) == len(set(attempts)) == 2 and attempts[0] == original
    assert restarted.book.state(sid) != 'RELEASED'


@pytest.mark.parametrize('delivery', ['REJECTED', 'NOT_SENT', 'UNKNOWN'])
def test_exit_with_unresolved_or_zero_fill_delivery_never_posts_again(case, monkeypatch, delivery):
    monkeypatch.setattr(single_recovery, 'CONFIRMED_SL_REJECTIONS', {(-2021, 400): 0}, raising=False)

    def followup(path, params):
        if path == NORMAL and params.get('reduceOnly') == 'true':
            raise ExchangeError('synthetic exit failure', -2021, 400, delivery_status=delivery)

    sid, _, posts, lookups = failed_open(case, followup=followup)
    case.x.price = '78000'
    case.runner.manage(sid, True)
    exit_cid = posts[-1][1]
    for _ in range(2):
        assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    assert (NORMAL, {'symbol': 'BTCUSDT', 'origClientOrderId': exit_cid}) in lookups
    assert len(posts) == 3 and case.runner.book.state(sid) != 'RELEASED'


def test_guardian_repair_uses_the_shared_durable_allowance(case, monkeypatch):
    monkeypatch.setattr(single_recovery, 'CONFIRMED_SL_REJECTIONS', {(-2021, 400): 0}, raising=False)
    sid, original, posts, _ = failed_open(case, chart=True)
    for _ in range(3):
        recover_once(case.store, case.service.owner, case.x, case.runner.limits, execute=True)
    replacements = [cid for path, cid in posts if path == ALGO and cid != original
                    and case.x.algos.get(cid, {}).get('type') == 'STOP_MARKET']
    assert len(replacements) == 1
    assert case.store.intent(replacements[0])['state'] == 'NEW'
    assert case.runner.book.state(sid) != 'RELEASED'


def test_foreign_inventory_blocks_recovery_mutations(case, monkeypatch):
    monkeypatch.setattr(single_recovery, 'CONFIRMED_SL_REJECTIONS', {(-2021, 400): 0}, raising=False)
    sid, _, posts, _ = failed_open(case)
    case.x.price = '78000'
    case.x.amount += fixtures.number('0.001')
    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    assert len(posts) == 2 and case.runner.book.state(sid) != 'RELEASED'


def test_missing_detail_with_visible_original_open_order_records_conflict(case, monkeypatch):
    monkeypatch.setattr(single_recovery, 'CONFIRMED_SL_REJECTIONS', {(-2021, 400): 0}, raising=False)
    sid, original, posts, _ = failed_open(case)
    get_order = case.x.get

    def get(path, params=None):
        if path == '/fapi/v1/openAlgoOrders':
            return [{'clientAlgoId': original, 'symbol': 'BTCUSDT'}]
        return get_order(path, params)

    case.x.get = get
    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    row = case.store.intent(original)
    assert row['state'] == 'UNKNOWN' and json.loads(row['response'])['broker_observed']
    assert len(posts) == 2 and case.runner.book.state(sid) != 'RELEASED'


def test_exit_partial_fill_needs_terminal_evidence_before_reducing_remainder(case, monkeypatch):
    monkeypatch.setattr(single_recovery, 'CONFIRMED_SL_REJECTIONS', {(-2021, 400): 0}, raising=False)
    sid, _, posts, _ = failed_open(case)
    owned = case.x.amount
    case.x.price = '78000'
    case.x.partial = True
    assert case.runner.manage(sid, True)['state'] == 'EXIT_SUBMITTED'
    first = posts[-1][1]
    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    assert len(posts) == 3
    case.x.orders[first]['status'] = 'EXPIRED'
    case.x.orders[first]['updateTime'] += 1
    remaining = case.x.amount
    case.x.partial = False
    assert 0 < remaining < owned and case.runner.book.state(sid) != 'RELEASED'
    assert case.runner.manage(sid, True)['state'] == 'EXIT_SUBMITTED'
    second = posts[-1][1]
    assert second != first and fixtures.number(case.x.orders[second]['origQty']) == remaining
    assert case.x.orders[second]['reduceOnly'] == 'true' and case.x.amount == 0
    assert case.runner.manage(sid, True)['state'] == 'CLOSED'


def test_retreated_final_stop_prevents_a_recovery_exit(case, monkeypatch):
    monkeypatch.setattr(single_recovery, 'CONFIRMED_SL_REJECTIONS', {(-2021, 400): 0}, raising=False)
    sid, _, posts, _ = failed_open(case)
    case.x.price = '78000'
    original_mark = case.runner._read_strategy_mark
    marks = 0

    def read(session):
        nonlocal marks
        marks += 1
        if marks == 2:
            case.x.price = '80000'
        return original_mark(session)

    case.runner._read_strategy_mark = read
    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    assert len(posts) == 2 and case.runner.book.state(sid) != 'RELEASED'


def test_visible_terminal_sl_reject_does_not_authorize_exit(case):
    sid, original, posts, _ = failed_open(case)
    params = case.store.active_session(sid)['protections'][0]['params']
    case.x.algos[original] = dict(params, algoId=1, algoStatus='REJECTED', orderType='STOP_MARKET')
    case.x.price = '78000'
    for _ in range(2):
        assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
        assert len(posts) == 2 and case.runner.book.state(sid) != 'RELEASED'
