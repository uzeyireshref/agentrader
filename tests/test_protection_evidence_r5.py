from decimal import Decimal
import json

import pytest

from agentrader.application.bot_engine import BotEngine
from agentrader.application.bot_worker import monitor
from agentrader.application.settings import WebSettings
from agentrader.bot.close_status import protection_status
from agentrader.shared.exchange import ExchangeError
import test_neutral as neutral
import test_position_commands as positions
from test_close_contract_r1 import market_limit, setup_case


def close_all_case(request,engine):
    if engine=='SINGLE':
        case=setup_case(request,positions.PositionCommandTests)
        sid=case.sid
        market_limit(case.x,'.0008','.01')
        case.x.prices['BTCUSDT']='78000'
    else:
        case=setup_case(request,neutral.NeutralTests)
        sid=case.start()
        case.x.fill(case.order(0),'.0002')
        case.runner.manage(sid,True)
        market_limit(case.x,'.0005','.01')
        assert case.runner.stop(sid,close_position=True,execute=True)['state']=='NEUTRAL_CLOSE_REQUIRED'
    return case,sid


def intent_for_stop(case):
    return next(row for row in case.x.algos.values() if row['type']=='STOP_MARKET')


def test_neutral_close_all_mismatch_and_compatible_zero(request):
    case,sid=close_all_case(request,'NEUTRAL')
    stop=intent_for_stop(case)
    cid=stop['clientAlgoId']
    get=case.x.get

    def open_list_returns_zero(path,params=None):
        result=get(path,params)
        if path.endswith('/openAlgoOrders'):
            return [row|{'quantity':'0.0000'} if row['clientAlgoId']==cid else row for row in result]
        return result

    case.x.get=open_list_returns_zero
    before=list(case.x.calls)
    report=case.runner.manage(sid,False)['close_status'][0]
    assert any(row['client_algo_id']==cid for row in report['broker_verified']['protections'])
    case.x.get=get
    stop['quantity']='0.0001'
    report=case.runner.manage(sid,False)['close_status'][0]
    assert not any(row['client_algo_id']==cid for row in report['broker_verified']['protections'])
    local=next(row for row in report['local_protections'] if row['client_algo_id']==cid)
    assert local['evidence_status']=='UNVERIFIED'
    assert local['observed_broker_record']=={'algo_id':stop['algoId'],'state':'NEW'}
    assert report['reservation_state']=='COMMITTED'
    assert Decimal(report['broker_verified']['position_amount'])==Decimal('.0002')
    assert case.x.calls==before


def native_request(case):
    payload=case.request(positions.CLOSE,key='r5-native')
    payload['operation']='CREATE_NATIVE_TRAILING'
    payload['parameters'].update(quantity='0.0007',activate_price='80500',callback_rate='1',working_type='MARK_PRICE')
    return payload


@pytest.mark.parametrize('override',[
    {'reduceOnly':'false'}, {'closePosition':'true'}, {'side':'BUY'}, {'positionSide':'SHORT'},
    {'quantity':'.0001'}, {'activatePrice':'81000'}, {'callbackRate':'2'}, {'actualOrderId':'123'},
])
def test_single_trailing_active_proof_requires_consistent_listing(request,override):
    case=setup_case(request,positions.PositionCommandTests)
    prepared=case.commands.prepare(native_request(case))
    creation=case.commands.apply(prepared['command_id'],prepared['digest'],execute=True)
    assert creation['state']=='APPLIED'
    cid=creation['result']['client_algo_id']
    case.x.prices['BTCUSDT']='78000'
    before=list(case.x.calls)
    leg,=case.runner.manage(case.sid,False)['close_status']
    assert next(row for row in leg['broker_verified']['protections'] if row['client_algo_id']==cid)['state']=='NEW'
    get=case.x.get

    def conflict(path,params=None):
        result=get(path,params)
        if path.endswith('/openAlgoOrders'):
            return [row|override if row['clientAlgoId']==cid else row for row in result]
        return result

    case.x.get=conflict
    leg,=case.runner.manage(case.sid,False)['close_status']
    assert not any(row['client_algo_id']==cid for row in leg['broker_verified']['protections'])
    local=next(row for row in leg['local_protections'] if row['client_algo_id']==cid)
    assert local['evidence_status']=='UNVERIFIED' and local['observed_broker_record']['state']=='NEW'
    assert case.x.calls==before and leg['reservation_state']=='COMMITTED'


@pytest.mark.parametrize('delivery',['UNKNOWN','SUBMITTING','NOT_SENT'])
def test_worker_keeps_native_trailing_intent_without_broker_claim(request,tmp_path,delivery):
    case=setup_case(request,positions.PositionCommandTests)
    prepared=case.commands.prepare(native_request(case))
    send,get=case.x.request,case.x.get
    attempted=[]

    def request_order(method,path,params):
        if method=='POST' and params.get('type')=='TRAILING_STOP_MARKET':
            attempted.append(params['clientAlgoId'])
            if delivery=='SUBMITTING':
                raise KeyboardInterrupt()
            raise ExchangeError('synthetic delivery result',delivery_status=delivery)
        return send(method,path,params)

    def read(path,params=None):
        if path.endswith('/algoOrder') and (params or {}).get('clientAlgoId') in attempted:
            raise ExchangeError('no broker proof',code=-2013,delivery_status='READ_FAILED')
        return get(path,params)

    case.x.request,case.x.get=request_order,read
    if delivery=='SUBMITTING':
        with pytest.raises(KeyboardInterrupt):
            case.commands.apply(prepared['command_id'],prepared['digest'],execute=True)
    else:
        assert case.commands.apply(prepared['command_id'],prepared['digest'],execute=True)['state']==delivery
    cid,=attempted
    before=list(case.x.calls)
    if delivery=='NOT_SENT':
        case.x.prices['BTCUSDT']='78000'
        report=case.runner.manage(case.sid,False)
    else:
        settings=WebSettings(application_database=tmp_path/'app.db',execution_database=case.path,
                             market_database=tmp_path/'market.db',owner=case.owner,token='a'*40,bot_enabled=True)
        monitor(BotEngine(settings,case.x,case.store,case.limits),{})
        state=case.store.db.execute('SELECT value FROM control WHERE name=?',('runtime_health:'+case.sid,)).fetchone()
        report=json.loads(state['value'])
        assert report['state']=='SESSION_REVIEW_REQUIRED'
    leg,=report['close_status']
    order=next(row for row in leg['local_protections'] if row['client_algo_id']==cid)
    assert order['intent_state']==('REJECTED' if delivery=='NOT_SENT' else delivery)
    assert order['delivery_status']==(None if delivery=='SUBMITTING' else delivery)
    assert order['evidence_status']==('NOT_SENT' if delivery=='NOT_SENT' else 'MISSING')
    assert not any(p['client_algo_id']==cid for p in (leg['broker_verified'] or {}).get('protections',[]))
    assert case.x.calls==before and leg['reservation_state']=='COMMITTED'


def test_protection_older_than_record_is_only_observed(request):
    case,sid=close_all_case(request,'SINGLE')
    stop=intent_for_stop(case)
    cid=stop['clientAlgoId']
    session = case.store.active_session(sid)
    accepted = stop | {'updateTime': 100}
    case.runner._protection_journal(session).observe(session['protections'][0], accepted, [accepted])
    observed=stop|{'updateTime':99}
    broker,local=protection_status(case.store,case.store.active_session(sid),'BOTH',{cid:observed},[observed])
    assert broker==[]
    record=next(row for row in local if row['client_algo_id']==cid)
    assert record['evidence_status']=='UNVERIFIED'
    assert record['observed_broker_record']['algo_id']==stop['algoId']
