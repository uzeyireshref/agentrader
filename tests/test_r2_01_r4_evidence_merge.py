from contextlib import closing
from unittest.mock import patch

import pytest

from agentrader.bot import v2_runner
from agentrader.bot.account_ownership import AccountOwnership
from agentrader.bot.plans import PlanService
from agentrader.bot.single_evidence import projected_status
from agentrader.bot.v2_runner import V2Runner
from agentrader.shared.state import StateStore
from test_multi_session import MultiSessionTests
from test_r2_01_sl_rejection import ALGO, case


def test_final_refresh_keeps_timed_listing_conflict_despite_untimed_detail(case, monkeypatch):
    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    proposal = session['protections'][0]
    cid = proposal['params']['clientAlgoId']
    baseline = dict(case.x.algos[cid], updateTime=1000)
    case.x.algos[cid] = baseline
    assert case.runner.manage(sid, False)['state'] == 'MANAGING'
    before = list(case.x.calls)
    read, original_validate = case.x.get, v2_runner.validate_before_send
    armed = False
    detail_reads = []

    def final_refresh(*args, **kwargs):
        nonlocal armed
        checked = original_validate(*args, **kwargs)
        armed = True
        return checked

    def broker(path, params=None):
        result = read(path, params)
        if path == ALGO and params.get('clientAlgoId') == cid:
            detail_reads.append(cid)
            if armed:
                result.pop('updateTime', None)
        if path == '/fapi/v1/openAlgoOrders' and armed:
            result = [dict(row, triggerPrice='77999', updateTime=2000)
                      if row['clientAlgoId'] == cid else row for row in result]
        return result

    case.x.price = '78000'
    with monkeypatch.context() as fault:
        fault.setattr(v2_runner, 'validate_before_send', final_refresh)
        fault.setattr(case.x, 'get', broker)
        assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    assert armed and detail_reads
    record = case.runner._protection_journal(session).order(cid)
    assert case.x.calls == before
    assert (record['floor'], record['unresolved']) == (2000, True)
    assert projected_status(case.store.db, session) == 'CRITICAL_UNPROTECTED'
    assert case.store.intent(cid)['state'] == 'NEW'
    assert case.runner.book.state(sid) == 'COMMITTED'
    assert case.store.active_session(sid).get('sl_repair') == session.get('sl_repair')

    case.x.algos[cid] = dict(baseline, updateTime=1500)
    with closing(StateStore(case.path)) as store:
        restored = V2Runner(PlanService(store, case.service.owner), case.x, case.runner.limits)
        assert restored.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
        assert restored._protection_journal(session).order(cid)['floor'] == 2000
        assert projected_status(store.db, session) == 'CRITICAL_UNPROTECTED'
        assert restored.book.state(sid) == 'COMMITTED'
    assert case.x.calls == before


def test_ownership_keeps_terminal_list_before_failed_account_read():
    ctx = MultiSessionTests()
    ctx.setUp()
    try:
        ctx.open('BTCUSDT')
        sid = ctx.open('ETHUSDT')
        session = ctx.store.active_session(sid)
        cid = session['protections'][0]['params']['clientAlgoId']
        baseline = dict(ctx.x.algos[cid], updateTime=1000)
        ctx.x.algos[cid] = baseline
        AccountOwnership(ctx.runner).verify()
        before = list(ctx.x.calls)
        sent = ctx.x.get
        reads = []

        def broker(path, params=None):
            reads.append(path)
            if path == '/fapi/v1/openAlgoOrders':
                return [dict(row, algoStatus='CANCELED', updateTime=2000)
                        if row['clientAlgoId'] == cid else row for row in sent(path, params)]
            if path == '/fapi/v1/positionSide/dual':
                raise ValueError('synthetic account read failed after listing')
            return sent(path, params)

        with patch.object(ctx.x, 'get', broker), pytest.raises(ValueError, match='synthetic account read'):
            AccountOwnership(ctx.runner).verify()
        assert reads == ['/fapi/v1/openAlgoOrders', '/fapi/v1/positionSide/dual']
        assert ctx.x.calls == before
        assert ctx.store.intent(cid)['state'] == 'NEW'
        assert ctx.store.active_session(sid).get('sl_repair') == session.get('sl_repair')
        with closing(StateStore(ctx.path)) as store:
            runner = V2Runner(PlanService(store, ctx.service.owner), ctx.x, ctx.limits)
            record = runner._protection_journal(session).order(cid)
            assert (record['floor'], record['unresolved']) == (2000, True)
            assert record['verified'] == 'NEW'
            assert any(row['state'] == 'CANCELED' and row['source'] == 'OPEN_LIST'
                       for row in record['failure']['broker_observations'])
            assert projected_status(store.db, session) == 'CRITICAL_UNPROTECTED'
            assert runner.book.state(sid) == 'COMMITTED'
    finally:
        ctx.tearDown()


@pytest.mark.parametrize(
    'fault_source,fault,first_time,expected_floor,restored',
    [
        ('detail', 'time-missing', None, 1000, 1500),
        ('list', 'time-missing', None, 1000, 1500),
        ('detail', 'price', 2000, 2000, 2500),
        ('list', 'price', 2000, 2000, 2500),
        ('list', 'terminal', 2000, 2000, 2500),
        ('list', 'wrong-cid', 2000, 2000, 2500),
        ('detail', 'wrong-algo-id', 2000, 2000, 2500),
    ],
)
def test_public_evidence_transition_table(case, fault_source, fault, first_time, expected_floor, restored):
    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    proposal = session['protections'][0]
    cid = proposal['params']['clientAlgoId']
    baseline = dict(case.x.algos[cid], updateTime=1000)
    case.x.algos[cid] = baseline
    assert case.runner.manage(sid, False)['state'] == 'MANAGING'
    journal = case.runner._protection_journal(session)
    before = list(case.x.calls)

    faulty = dict(baseline)
    if first_time is None:
        del faulty['updateTime']
    else:
        faulty['updateTime'] = first_time
    if fault == 'price':
        faulty['triggerPrice'] = '77999'
    elif fault == 'terminal':
        faulty['algoStatus'] = 'CANCELED'
    elif fault == 'wrong-cid':
        faulty['clientAlgoId'] = 'different-client'
    elif fault == 'wrong-algo-id':
        faulty['algoId'] += 500
    detail = faulty if fault_source == 'detail' else baseline
    listed = faulty if fault_source == 'list' else baseline

    def reject(journal, detail, listed):
        with pytest.raises(ValueError):
            journal.observe(proposal, detail, [listed])
        assert journal.order(cid)['floor'] == expected_floor
        assert journal.order(cid)['unresolved']
        assert journal.order(cid)['algo_id'] == baseline['algoId']

    reject(journal, detail, listed)
    revision = journal.read()[0]
    reject(journal, detail, listed)
    assert journal.read()[0] == revision

    with closing(StateStore(case.path)) as store:
        runner = V2Runner(PlanService(store, case.service.owner), case.x, case.runner.limits)
        journal = runner._protection_journal(session)
        for dt, lt in [(expected_floor - 1, expected_floor - 1), (expected_floor, expected_floor),
                       (restored, expected_floor), (expected_floor, restored)]:
            reject(journal, dict(baseline, updateTime=dt), dict(baseline, updateTime=lt))
            assert projected_status(store.db, session) == 'CRITICAL_UNPROTECTED'
            assert store.intent(cid)['state'] == 'NEW'
            assert runner.book.state(sid) == 'COMMITTED'
        case.x.algos[cid] = dict(baseline, updateTime=restored)
        assert runner.manage(sid, True)['state'] == 'MANAGING'
        assert projected_status(store.db, session) == 'PROTECTED'
        assert not journal.order(cid)['unresolved']
        assert journal.order(cid)['floor'] == expected_floor
        assert runner.book.state(sid) == 'COMMITTED'
        assert store.active_session(sid).get('sl_repair') == session.get('sl_repair')
    assert case.x.calls == before


def test_unrelated_scope_does_not_change_a_valid_positive_observation(case):
    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    p = session['protections'][0]
    cid = p['params']['clientAlgoId']
    valid = dict(case.x.algos[cid], updateTime=1000)
    foreign = dict(valid, symbol='ETHUSDT', clientAlgoId='foreign-cid', updateTime=4000)
    journal = case.runner._protection_journal(session)
    before = list(case.x.calls)
    assert journal.observe(p, valid, [foreign, valid])['algoId'] == valid['algoId']
    assert journal.order(cid)['floor'] == 0
    assert journal.order(cid)['detail_ms'] == 1000
    assert journal.order('foreign-cid') == {}
    assert case.x.calls == before


def test_terminal_detail_commits_before_failing_child_check_and_later_rollback(case):
    from agentrader.bot.plans import transaction

    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    p = session['protections'][0]
    cid = p['params']['clientAlgoId']
    active = dict(case.x.algos[cid], updateTime=1000)
    case.x.algos[cid] = active
    assert case.runner.manage(sid, False)['state'] == 'MANAGING'
    journal = case.runner._protection_journal(session)
    terminal = dict(active, algoStatus='FINISHED', actualOrderId=500, updateTime=2000)
    before = list(case.x.calls)

    def failed_child(_parent):
        assert journal.order(cid)['pending_detail'] == {'stamp': 2000, 'status': 'FINISHED'}
        with transaction(case.store) as db:
            db.execute("INSERT INTO control VALUES ('synthetic-child-check', 'uncommitted')")
            raise RuntimeError('synthetic child lookup interrupted')

    with pytest.raises(RuntimeError, match='synthetic child lookup'):
        journal.observe(p, terminal, [], child_check=failed_child)
    with closing(StateStore(case.path)) as store:
        runner = V2Runner(PlanService(store, case.service.owner), case.x, case.runner.limits)
        record = runner._protection_journal(session).order(cid)
        assert record['pending_detail'] == {'stamp': 2000, 'status': 'FINISHED'}
        assert not store.db.execute("SELECT 1 FROM control WHERE name='synthetic-child-check'").fetchone()
        case.x.algos[cid] = dict(active, updateTime=1500)
        assert runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
        assert runner.book.state(sid) == 'COMMITTED'
        assert projected_status(store.db, session) == 'CRITICAL_UNPROTECTED'
    assert case.x.calls == before


def test_one_listing_retains_the_other_orders_conflict_before_a_detail_error(case):
    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    stop, tp = session['protections']
    stop_cid, tp_cid = (p['params']['clientAlgoId'] for p in (stop, tp))
    for cid in (stop_cid, tp_cid):
        case.x.algos[cid]['updateTime'] = 1000
    assert case.runner.manage(sid, False)['state'] == 'MANAGING'
    journal = case.runner._protection_journal(session)
    before = list(case.x.calls)
    invalid_stop = dict(case.x.algos[stop_cid])
    del invalid_stop['updateTime']
    wrong_target = dict(case.x.algos[tp_cid], triggerPrice='90000', updateTime=3000)
    with pytest.raises(ValueError):
        journal.observe(stop, invalid_stop, [case.x.algos[stop_cid], wrong_target])
    assert journal.order(tp_cid)['floor'] == 3000
    assert journal.order(tp_cid)['unresolved']
    assert journal.order(stop_cid)['unresolved']
    assert projected_status(case.store.db, session) == 'CRITICAL_UNPROTECTED'
    assert case.runner.book.state(sid) == 'COMMITTED'
    assert case.x.calls == before
