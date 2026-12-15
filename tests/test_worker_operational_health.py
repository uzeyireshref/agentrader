"""Fixed 4.5.2-B workload, worker-owned admission and independent public-feed health."""
import json
import time
from unittest.mock import Mock, patch

import pytest

from agentrader.application.bot_inbox import BotError, BotInbox
from agentrader.application.worker_readiness import WorkerReadiness
from agentrader.application.settings import WebSettings
from agentrader.application.service import ApplicationService
from agentrader.bot.plans import PlanService
from agentrader.shared.state import StateStore
from agentrader.shared.market_feed import FeedCapacityUnavailable, MarketFeedHub, FeedState, required_subscriptions
from agentrader.shared.transport import JsonTransport, request_budget, RequestBudgetExpired
from scripts.acceptance.measure_monitor_turn import measure


@pytest.mark.parametrize('case,count,delay',[('single',1,1),('multiple',4,1),('queued_read',4,1),
                         ('timer',2,1),('slow',4,5),('timeout',2,20),('retry',2,1),
                         ('cooldown',1,0),('malformed',1,1)])
def test_fixed_monitor_turn(case,count,delay):
    result=measure(case,count,delay)
    assert max(result['turn_seconds'])<=13
    if case in ('timeout','slow'):
        assert result['deferred']==[2,2]
    if case in ('timeout', 'cooldown', 'malformed'):
        assert result['checked'] == []
        assert (result['broker_seconds'] == 0) == (case == 'cooldown')
    elif case == 'slow':
        assert result['checked'] == [str(i) for i in range(count)]
    else:
        for offset in (0, count):
            assert sorted(result['checked'][offset:offset+count]) == [str(i) for i in range(count)]
        assert len(result['checked']) == 2 * count
        assert result['deferred'] == [0, 0]
        if case == 'retry':
            assert result['backoff_seconds'] > 0


def test_transport_at_expiry_never_sends():
    transport=JsonTransport(governor=Mock())
    opener=Mock()
    with request_budget(0), pytest.raises(RequestBudgetExpired) as error:
        transport.perform(opener,Mock(),'POST','https://fixture.invalid')
    assert error.value.delivery_status=='NOT_SENT'
    opener.open.assert_not_called()


@pytest.mark.parametrize('count',[3,4])
def test_deferred_tail_receives_a_full_turn(count):
    result=measure('slow',count,5,turns=2)
    assert result['checked'][:count]==[str(index) for index in range(count)]
    assert max(result['turn_seconds'])<=13


@pytest.fixture
def worker(tmp_path):
    settings=WebSettings(application_database=tmp_path/'app',execution_database=tmp_path/'exec',
                         market_database=tmp_path/'chart',owner='fixture',token='x'*48,bot_enabled=True)
    ApplicationService(settings).initialize()
    store=StateStore(settings.execution_database)
    try:
        PlanService(store,settings.owner)
        engine=Mock(store=store,settings=settings,account_ref='fixture')
        engine.x.get.return_value={'canTrade':True}
        inbox=BotInbox(settings)
        inbox.pulse(True)
        inbox.progress('MONITORING')
        yield engine,inbox,WorkerReadiness()
    finally:
        store.close()


@pytest.mark.parametrize('failure,reason',[('broker','BROKER_ACCOUNT_UNVERIFIED'),('budget','MONITOR_BUDGET_EXHAUSTED'),
    ('uncertain','FINANCIAL_DELIVERY_UNCERTAIN'),('restore','RESTORE_RECONCILIATION_REQUIRED'),
    ('queue','WORKER_QUEUE_DELAYED'),('guardian','INDEPENDENT_DEMO_GUARDIAN_REQUIRED'),('session','SESSION_NOT_OBSERVED')])
def test_worker_private_admission_and_recovery(worker,failure,reason):
    engine,inbox,readiness=worker
    assert not inbox.status()['execution_enabled']
    if failure=='broker':engine.x.get.return_value={}
    if failure=='uncertain':engine.store.reserve('fixture','/fapi/v1/order',{})
    marker=engine.store.path.parent/'RESTORE_REVIEW_REQUIRED.json'
    if failure=='restore':marker.touch()
    if failure in ('guardian','session'):
        engine.store.save_session({'id':'required','active':True,'plan':{'analysis_ref':'shadow-event:fixture' if failure=='guardian' else ''}})
    readiness.observe(engine,failure!='budget',delayed=failure=='queue')
    assert reason in readiness.reasons
    health=inbox.status()
    assert health['readiness']['live'] and not health['execution_enabled']
    with pytest.raises(BotError):
        readiness.admit(engine,{'kind':'PLAN'},time.time(),inbox)
    assert readiness.admit(engine,{'kind':'CONTROL'},time.time(),inbox) is None
    marker.unlink(missing_ok=True)
    engine.store.update('fixture','REJECTED',{})
    with engine.store.db:engine.store.db.execute('UPDATE managed_sessions SET active=0')
    engine.x.get.return_value={'canTrade':True}
    readiness.observe(engine,True)
    assert inbox.status()['execution_enabled']
    assert readiness.admit(engine,{'kind':'PLAN'},time.time(),inbox).remaining()>0


def test_heartbeat_cannot_refresh_loop_or_read_only_mode(worker):
    engine,inbox,readiness=worker
    readiness.observe(engine,True)
    with patch.object(inbox,'clock',return_value=time.time()+31):
        inbox.pulse(True)
        status=inbox.status()
        assert status['readiness']['live'] and not status['readiness']['progressing']
        assert not status['execution_enabled']
    inbox.pulse(False)
    assert 'READ_ONLY' in inbox.status()['readiness']['reasons']


def test_ready_turn_refreshes_account_before_a_slow_confirm(worker, monkeypatch):
    from agentrader.shared.mutation_deadline import send_mutation

    engine, inbox, readiness = worker
    elapsed = 0
    wall = time.time()
    mono = time.monotonic()
    monkeypatch.setattr(time, 'time', lambda: wall + elapsed)
    monkeypatch.setattr(time, 'monotonic', lambda: mono + elapsed)
    readiness.observe(engine, True, job_budget=12)

    elapsed = 8
    readiness.observe(engine, True, job_budget=12)
    assert engine.x.get.call_count == 1

    elapsed = 23
    readiness.observe(engine, True, job_budget=12)
    assert engine.x.get.call_count == 2
    deadline = readiness.admit(engine, {'kind': 'PLAN'}, wall + elapsed, inbox)
    elapsed += 9
    send_mutation(engine.x, 'POST', '/fapi/v1/leverage', {'leverage': 3}, deadline)
    engine.x.request.assert_called_once()

    elapsed += 22
    engine.x.get.return_value = {'canTrade': False}
    readiness.observe(engine, True, job_budget=12)
    with pytest.raises(BotError, match='BROKER_ACCOUNT_UNVERIFIED'):
        readiness.admit(engine, {'kind': 'PLAN'}, wall + elapsed, inbox)


@pytest.mark.parametrize('can_trade', [True, False])
def test_single_confirmation_renews_short_broker_proof(worker, monkeypatch, can_trade):
    from agentrader.application.bot_worker import SINGLE_CONFIRM_BUDGET

    engine, inbox, readiness = worker
    mono = time.monotonic()
    monkeypatch.setattr(time, 'monotonic', lambda: mono)
    readiness.observe(engine, True, job_budget=12)
    mono += 14
    engine.x.get.return_value = {'canTrade': can_trade}
    if can_trade:
        deadline = readiness.admit(engine, {'kind': 'PLAN'}, time.time(), inbox,
                                   job_budget=SINGLE_CONFIRM_BUDGET)
        assert SINGLE_CONFIRM_BUDGET < deadline.remaining() <= 30
    else:
        with pytest.raises(BotError, match='BROKER_ACCOUNT_UNVERIFIED'):
            readiness.admit(engine, {'kind': 'PLAN'}, time.time(), inbox,
                            job_budget=SINGLE_CONFIRM_BUDGET)
    assert engine.x.get.call_count == 2


def test_eight_live_keys_and_one_unserved_subscription():
    hub=MarketFeedHub(Mock(),clock=lambda:100,monotonic=lambda:100)
    wanted=[(str(i),'1m') for i in range(9)]
    for key in wanted[:8]:
        state=FeedState(*key,clock=lambda:100,monotonic=lambda:100)
        state.state='LIVE'
        state.last_receipt_mono=100
        hub.feeds[key]=Mock(state=state,references=1)
    held={}
    missing=required_subscriptions(hub,held,[wanted[0],wanted[-1]],{},100)
    missing=required_subscriptions(hub,held,[wanted[0],wanted[-1]],missing,110)
    assert missing[wanted[-1]]['since']==100
    assert missing[wanted[-1]]['reason']==FeedCapacityUnavailable.code
    report=hub.health()
    assert report['full'] and report['active']==8
    assert all(row['state']=='LIVE' for row in report['subscriptions'])
    assert hub.feeds[wanted[0]].references==2
    hub.feeds[wanted[0]].state.last_receipt_mono=70
    assert hub.health()['subscriptions'][0]['state']=='STALE'
    hub.feeds[wanted[-1]]=hub.feeds.pop(wanted[1])
    assert not required_subscriptions(hub,held,[wanted[0],wanted[-1]],missing,120)
