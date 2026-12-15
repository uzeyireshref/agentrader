import json
from contextlib import closing

import pytest

import test_multi_session as multi_fixtures
from agentrader.bot.account_ownership import AccountOwnership
from agentrader.bot.plans import PlanService
from agentrader.bot.single_evidence import projected_status
from agentrader.bot.single_runner import SingleRunner
from agentrader.shared.state import StateStore
from stop_rejection import ALGO, case, failed_open


@pytest.mark.parametrize('detail_time,list_time', [
    (None, None), (None, 1000), (1000, None),
])
def test_first_sl_observation_without_complete_time_does_not_admit_tp(case, detail_time, list_time):
    sid, cid, _, lookups = failed_open(case, 'UNKNOWN', -1007, accepted=True)
    detail = case.x.algos[cid]
    if detail_time is None:
        detail.pop('updateTime', None)
    else:
        detail['updateTime'] = detail_time
    read = case.x.get

    def read_with_independent_list(path, query=None):
        result = read(path, query)
        if path == '/fapi/v1/openAlgoOrders':
            for row in result:
                if row['clientAlgoId'] != cid:
                    continue
                if list_time is None:
                    row.pop('updateTime', None)
                else:
                    row['updateTime'] = list_time
        return result

    case.x.get = read_with_independent_list
    before = list(case.x.calls)
    owned = case.x.amount
    lookups.clear()
    report = case.runner.manage(sid, True)
    session = case.store.active_session(sid)
    assert report['state'] == 'CRITICAL_UNPROTECTED'
    assert case.store.intent(cid)['state'] == 'UNKNOWN'
    assert projected_status(case.store.db, session) == 'CRITICAL_UNPROTECTED'
    assert case.x.calls == before
    assert (ALGO, {'clientAlgoId': cid}) in lookups
    assert case.runner.book.state(sid) == 'COMMITTED'

    # A new timed observation can resolve this ambiguity without resending the original stop.
    case.x.get = read
    case.x.algos[cid]['updateTime'] = 2000
    assert case.runner.manage(sid, True)['state'] == 'MANAGING'
    assert case.store.intent(cid)['state'] == 'NEW'
    assert projected_status(case.store.db, case.store.active_session(sid)) == 'PROTECTED'
    assert len(case.x.calls) == len(before) + 1
    method, path, target = case.x.calls[-1]
    assert (method, path, target['type']) == ('POST', ALGO, 'TAKE_PROFIT_MARKET')
    assert target['clientAlgoId'] != cid and case.x.amount == owned > 0
    assert case.runner.book.state(sid) == 'COMMITTED'


def test_peer_validation_persists_newer_conflict_before_rejecting_it():
    ctx = multi_fixtures.MultiSessionTests()
    ctx.setUp()
    try:
        send = ctx.x.request

        def timely_fixture(method, path, params):
            response = send(method, path, params)
            if method == 'POST' and path == ALGO:
                ctx.x.algos[params['clientAlgoId']]['updateTime'] = 1000
                return dict(response, updateTime=1000)
            return response

        ctx.x.request = timely_fixture
        ctx.open('BTCUSDT')
        sid = ctx.open('ETHUSDT')
        session = ctx.store.active_session(sid)
        cid = session['protections'][0]['params']['clientAlgoId']
        original = dict(ctx.x.algos[cid])
        before = list(ctx.x.calls)
        ctx.x.algos[cid] = dict(original, triggerPrice='77999', updateTime=2000)
        with pytest.raises(ValueError):
            AccountOwnership(ctx.runner).verify()
        record = ctx.runner._protection_journal(session).order(cid)
        assert ctx.x.calls == before
        assert (record['floor'], record['unresolved']) == (2000, True)
        assert ctx.runner.book.state(sid) == 'COMMITTED'

        ctx.x.algos[cid] = dict(original, updateTime=1500)
        with closing(StateStore(ctx.path)) as reopened:
            runner = SingleRunner(PlanService(reopened, ctx.service.owner), ctx.x, ctx.limits)
            with pytest.raises(ValueError):
                AccountOwnership(runner).verify()
            assert runner._protection_journal(session).order(cid)['floor'] == 2000
            assert projected_status(reopened.db, reopened.active_session(sid)) == 'CRITICAL_UNPROTECTED'
            assert runner.book.state(sid) == 'COMMITTED'
        assert ctx.x.calls == before
    finally:
        ctx.tearDown()


def test_legacy_untimed_positive_projection_is_not_authority(case):
    send = case.x.request

    def timely_fixture(method, path, params):
        response = send(method, path, params)
        if method == 'POST' and path == ALGO:
            case.x.algos[params['clientAlgoId']]['updateTime'] = 1000
            return dict(response, updateTime=1000)
        return response

    case.x.request = timely_fixture
    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    revision, body = case.runner._protection_journal(session).read()
    assert body['status'] == 'PROTECTED'
    for record in body['orders'].values():
        record['detail_ms'] = record['list_ms'] = None
        record['last'].pop('updateTime', None)
    with case.store.db:
        case.store.db.execute('UPDATE single_protection_evidence SET body=? WHERE session_id=?',
                              (json.dumps(body), sid))
    assert case.runner._protection_journal(session).read()[0] == revision
    assert projected_status(case.store.db, session) == 'CRITICAL_UNPROTECTED'



def test_newer_detail_conflict_survives_a_failed_open_list(case, monkeypatch):
    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    cid = session['protections'][0]['params']['clientAlgoId']
    valid = dict(case.x.algos[cid], updateTime=1000)
    case.x.algos[cid] = valid
    assert case.runner.manage(sid, False)['state'] == 'MANAGING'
    case.x.algos[cid] = dict(valid, updateTime=2000, triggerPrice='77999')
    before = list(case.x.calls)
    from agentrader.shared.errors import ExchangeError
    get = case.x.get
    journal = case.runner._protection_journal(session)
    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    assert journal.order(cid)['floor'] == 2000
    # A conflicting detail fails before the list read. Retry with a consistent detail.
    case.x.algos[cid] = dict(valid, updateTime=2100)
    related_detail_seen = list_failed = False

    def broken_list(path, params=None):
        nonlocal related_detail_seen, list_failed
        if path == ALGO and params.get('clientAlgoId') == cid:
            related_detail_seen = True
        if path == '/fapi/v1/openAlgoOrders' and related_detail_seen:
            list_failed = True
            raise ExchangeError('synthetic read failure', delivery_status='READ_FAILED', retryable=True)
        return get(path, params)

    with monkeypatch.context() as fault:
        fault.setattr(case.x, 'get', broken_list)
        assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    assert related_detail_seen and list_failed
    assert case.runner._protection_journal(session).order(cid)['floor'] == 2000
    case.x.algos[cid] = dict(valid, updateTime=1500)
    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    assert case.x.calls == before
    assert case.runner.book.state(sid) == 'COMMITTED'


@pytest.mark.parametrize('replayed', [900, 1000])
def test_untimed_refresh_does_not_reuse_prior_authority(case, replayed):
    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    cid = session['protections'][0]['params']['clientAlgoId']
    valid = dict(case.x.algos[cid], updateTime=1000)
    case.x.algos[cid] = valid
    assert case.runner.manage(sid, False)['state'] == 'MANAGING'
    before = list(case.x.calls)
    case.x.algos[cid] = dict(valid)
    del case.x.algos[cid]['updateTime']
    case.x.price = '78000'
    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    case.x.algos[cid] = dict(valid, updateTime=replayed)
    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    assert case.x.calls == before
    assert case.runner.book.state(sid) == 'COMMITTED'
    case.x.price = '80000'
    case.x.algos[cid] = dict(valid, updateTime=2000)
    assert case.runner.manage(sid, True)['state'] == 'MANAGING'
    assert projected_status(case.store.db, case.store.active_session(sid)) == 'PROTECTED'
    assert case.x.calls == before and case.runner.book.state(sid) == 'COMMITTED'
