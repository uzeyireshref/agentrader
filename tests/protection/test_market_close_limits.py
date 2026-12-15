from decimal import Decimal
import json
from unittest.mock import patch

import pytest

from agentrader.bot.close_status import unresolved_closes
from agentrader.bot.exchange_commands import ExchangeCommands
from agentrader.bot.neutral_runner import NeutralGridRunner
from agentrader.bot.plans import PlanService
from agentrader.bot.position_commands import CLOSE
from agentrader.shared import mutation_deadline as clocks
from agentrader.shared.exchange import ExchangeError
from agentrader.shared.state import StateStore
import test_grid_runner as grid
import test_neutral as neutral
import test_position_commands as positions
from protection_cases import market_limit, setup_case


def market_closes(exchange):
    return [params for method,path,params in exchange.calls if method=='POST' and path=='/fapi/v1/order'
            and params['type']=='MARKET' and params['side']==('BUY' if params['positionSide']=='SHORT' else 'SELL')]


@pytest.mark.parametrize('maximum,expected', [('.0008',['.0007']),('.0007',['.0007']),
                                             ('.0004',['.0004','.0003']),('.0002',['.0002']*3+['.0001'])])
def test_manual_market_boundaries(request, maximum, expected):
    case = setup_case(request, positions.PositionCommandTests)
    market_limit(case.x,'.0001',maximum)
    send=case.x.request

    def checked_send(method,path,params):
        if method=='POST' and params.get('newClientOrderId','').startswith('agt-pos-'):
            assert case.runner.book.state(case.sid)=='COMMITTED'
            assert Decimal(params['quantity'])<=case.x.amounts['BTCUSDT']
        return send(method,path,params)

    case.x.request=checked_send
    prepared,result=case.execute(CLOSE)
    assert result['state']=='APPLIED'
    assert result['result']['source_plan_state']=='CLOSED'
    assert case.x.amounts['BTCUSDT']==0
    assert Decimal(result['result']['filled_quantity'])==Decimal('.0007')
    assert [Decimal(p['quantity']) for p in case.changes()]==list(map(Decimal,expected))
    assert all(p['reduceOnly']=='true' and p['positionSide']=='BOTH' for p in case.changes())
    assert case.runner.book.state(case.sid)=='RELEASED'
    assert case.commands.apply(prepared['command_id'],prepared['digest'],execute=True)['duplicate']
    assert len(case.changes())==len(expected) and case.x.amounts['BTCUSDT']==0


def test_partition_uses_verified_terminal_partial_and_current_filter(request):
    case=setup_case(request,positions.PositionCommandTests)
    market_limit(case.x,'.0001','.0004')
    send=case.x.request

    def partially_fill_first(method,path,params):
        if method!='POST' or not params.get('newClientOrderId','').startswith('agt-pos-'):
            return send(method,path,params)
        if not case.changes():
            case.x.partial_change=True
            reply=send(method,path,params)
            case.x.partial_change=False
            market_limit(case.x,'.0001','.0003')
            return reply
        return send(method,path,params)

    case.x.request=partially_fill_first
    _,result=case.execute(CLOSE)
    assert result['state']=='APPLIED'
    assert [Decimal(p['quantity']) for p in case.changes()]==list(map(Decimal,['.0004','.0003','.0002']))
    assert case.x.amounts['BTCUSDT']==0
    assert Decimal(result['result']['filled_quantity'])==Decimal('.0007')
    assert result['result']['source_plan_state']=='CLOSED'
    assert case.runner.book.state(case.sid)=='RELEASED'


def test_manual_dust_is_reported_without_order_or_protection_change(request):
    case=setup_case(request,positions.PositionCommandTests)
    market_limit(case.x,'.0008','.01')
    before=len(case.x.calls)
    _,result=case.execute(CLOSE)
    assert result['state']=='NOT_SENT'
    leg,=result['result']['close_status']
    assert leg['blocker']=='BELOW_MARKET_MINIMUM'
    assert leg['broker_verified']['position_amount']=='0.0007'
    assert leg['next_quantity']=='0' and leg['reservation_state']=='COMMITTED'
    assert len(case.x.calls)==before


def test_manual_lot_change_at_last_gate_is_reported_without_a_post(request):
    case=setup_case(request,positions.PositionCommandTests)
    from agentrader.bot.order_send_guard import validate_before_send

    def newer_filters(*args,**kwargs):
        market_limit(case.x,'.0001','.0004')
        return validate_before_send(*args,**kwargs)

    with patch('agentrader.bot.order_send_guard.validate_before_send',side_effect=newer_filters):
        _,result=case.execute(CLOSE)
    assert result['state']=='NOT_SENT'
    leg,=result['result']['close_status']
    assert leg['blocker']=='MARKET_LOT_CHANGED_BEFORE_DELIVERY'
    assert leg['broker_verified']['market_lot']['max_qty']=='.0004'
    assert leg['next_quantity']=='0.0004'
    assert not case.changes()
    assert case.runner.book.state(case.sid)=='COMMITTED' and case.x.amounts['BTCUSDT']==Decimal('.0007')


@pytest.mark.parametrize('interruption', ['NOT_SENT','UNKNOWN','PROCESS_EXIT','EXPIRED'])
def test_partition_never_restarts_delivery_without_new_authority(request, interruption):
    case=setup_case(request,positions.PositionCommandTests)
    market_limit(case.x,'.0001','.0004')
    requested=case.commands.prepare(case.request(CLOSE))
    send=case.x.request
    original_clock=clocks.continuous_time
    clock=[original_clock()]
    attempts=[]
    protections = {cid: row['algoId'] for cid, row in case.x.algos.items()}
    assert len(protections) == 2

    class SimulatedExit(BaseException):
        pass

    def interrupt(method,path,params):
        cid=params.get('newClientOrderId','')
        if method!='POST' or not cid.startswith('agt-pos-'):
            return send(method,path,params)
        attempts.append(cid)
        if len(attempts)==1:
            return send(method,path,params)
        if interruption=='PROCESS_EXIT':
            raise SimulatedExit()
        raise ExchangeError('synthetic delivery result',delivery_status=interruption)

    get=case.x.get
    def read(path,params=None):
        result=get(path,params)
        if interruption=='EXPIRED' and attempts and path.endswith('/exchangeInfo'):
            clock[0]+=600
        return result

    case.x.get=read
    case.x.request=interrupt
    with patch.object(clocks,'continuous_time',side_effect=lambda:max(clock[0],original_clock())):
        if interruption=='PROCESS_EXIT':
            with pytest.raises(SimulatedExit):case.commands.apply(requested['command_id'],requested['digest'],execute=True)
        else:
            result=case.commands.apply(requested['command_id'],requested['digest'],execute=True)
            assert result['state']==('UNKNOWN' if interruption=='UNKNOWN' else 'FINAL_WITH_ERRORS')
            if interruption=='EXPIRED':assert result['result']['phase']=='EXPIRED_BEFORE_DELIVERY'
            if interruption=='NOT_SENT':assert result['result']['phase']=='CHILD_NOT_SENT'
    assert len(attempts)==(1 if interruption=='EXPIRED' else 2)
    if interruption in ('UNKNOWN','PROCESS_EXIT'):
        local=unresolved_closes(case.store,case.store.sessions()[0],case.commands.account_ref,case.owner)[0]
        assert local['broker_verified'] is None
        assert local['pending_orders'][0]['intent_state']==('UNKNOWN' if interruption=='UNKNOWN' else 'SUBMITTING')
        assert local['next_quantity']=='0'
    case.store.close()
    case.store=StateStore(case.path)
    case.commands=ExchangeCommands(case.x,case.store,case.owner)
    case.commands.reconcile(requested['command_id'])
    case.commands.apply(requested['command_id'],requested['digest'],execute=True)
    assert len(attempts)==(1 if interruption=='EXPIRED' else 2)
    assert case.x.amounts['BTCUSDT']==Decimal('.0003')
    assert {cid: row['algoId'] for cid, row in case.x.algos.items()} == protections
    assert all(algo['algoStatus']=='NEW' for algo in case.x.algos.values())
    assert case.store.db.execute('SELECT state FROM risk_reservations WHERE reservation_id=?',
                                 (case.sid,)).fetchone()[0]=='COMMITTED'


@pytest.mark.parametrize('dust_side', ['LONG','SHORT'])
def test_neutral_closes_only_the_executable_side(request,dust_side):
    case=setup_case(request,neutral.NeutralTests)
    sid=case.start()
    case.x.fill(case.order(0),'.0002' if dust_side=='LONG' else None)
    case.x.fill(case.order(3),'.0002' if dust_side=='SHORT' else None)
    for _ in range(5):case.runner.manage(sid,True)
    market_limit(case.x,'.0005','.01')
    other='SHORT' if dust_side=='LONG' else 'LONG'
    case.runner.stop(sid,close_position=True,execute=True)
    report=case.runner.manage(sid,True)
    assert case.x.legs['BTCUSDT',other]==0
    assert abs(case.x.legs['BTCUSDT',dust_side])==Decimal('.0002')
    assert report['state']=='NEUTRAL_CLOSE_REQUIRED'
    dust=next(leg for leg in report['close_status'] if leg['position_side']==dust_side)
    assert dust['blocker']=='BELOW_MARKET_MINIMUM'
    assert abs(Decimal(report['net_position_amount']))==Decimal('.0002')
    assert dust['reservation_state']=='COMMITTED'
    assert dust['broker_verified']['position_amount']==report['net_position_amount']
    assert {p['type'] for p in dust['broker_verified']['protections'] if p['state']=='NEW'}=={'STOP_MARKET','TAKE_PROFIT_MARKET'}
    close,=market_closes(case.x)
    assert close['positionSide']==other and 'reduceOnly' not in close
    before=len(case.x.calls)
    assert case.runner.manage(sid,False)['close_status']==report['close_status']
    assert len(case.x.calls)==before


def test_single_and_grid_publish_read_only_lot_evidence(request):
    single=setup_case(request,positions.PositionCommandTests)
    case=setup_case(request,grid.GridRunnerTests)
    sid=case.start()
    case.x.fill(case.cell(0,'OPEN'),'.0001')
    case.runner.manage(sid,True)
    market_limit(case.x,str(case.x.amount+Decimal('.0001')),'.01')
    case.runner.stop(sid,close_position=True,execute=True)
    market_limit(single.x,'.0008','.01')
    single.x.prices['BTCUSDT']='78000'
    for runner,exchange,session,amount in ((single.runner,single.x,single.sid,single.x.amounts['BTCUSDT']),
                                          (case.runner,case.x,sid,case.x.amount)):
        before=len(exchange.calls)
        report=runner.manage(session,False)
        runner.store.runtime_health(session,report,123)
        stored=runner.store.db.execute("SELECT value FROM control WHERE name=?",('runtime_health:'+session,)).fetchone()
        assert json.loads(stored['value'])['close_status']==report['close_status']
        leg,=report['close_status']
        assert leg['blocker']=='BELOW_MARKET_MINIMUM' and leg['next_quantity']=='0'
        assert leg['broker_verified']['position_amount']==str(amount)
        assert leg['broker_verified']['market_lot']['step_size']=='.0001'
        assert leg['reservation_state']=='COMMITTED'
        assert len(exchange.calls)==before


def test_neutral_restart_resolves_unknown_partial_before_next_side_order(request):
    case=setup_case(request,neutral.NeutralTests)
    sid=case.start()
    case.x.fill(case.order(0),'.0002')
    case.x.fill(case.order(3))
    for _ in range(5):case.runner.manage(sid,True)
    market_limit(case.x,'.0005','.0008')
    fill=case.x.fill
    send=case.x.request

    def lost_partial(method,path,params):
        if method=='POST' and params.get('type')=='MARKET':
            assert params['positionSide']=='SHORT'
            case.x.fill=lambda cid:fill(cid,'.0002')
            try:send(method,path,params)
            finally:case.x.fill=fill
            raise ExchangeError('synthetic lost response',delivery_status='UNKNOWN')
        return send(method,path,params)

    case.x.request=lost_partial
    with pytest.raises(ExchangeError) as error:
        case.runner.stop(sid,close_position=True,execute=True)
    assert error.value.delivery_status=='UNKNOWN'
    cid=market_closes(case.x)[0]['newClientOrderId']
    assert case.store.intent(cid)['state']=='UNKNOWN'
    assert case.runner.book.state(sid)=='COMMITTED'
    case.store.close()
    case.store=StateStore(case.path)
    case.service=PlanService(case.store,'local:test')
    case.runner=NeutralGridRunner(case.service,case.x,case.limits)
    case.x.request=send
    status=case.runner.manage(sid,False)
    short=next(leg for leg in status['close_status'] if leg['position_side']=='SHORT')
    assert short['pending_orders'][0]['broker_status']=='PARTIALLY_FILLED'
    assert short['next_quantity']=='0' and len(market_closes(case.x))==1
    case.runner.manage(sid,True)
    assert [Decimal(p['quantity']) for p in market_closes(case.x)]==list(map(Decimal,['.0008','.0006']))
    assert case.x.legs['BTCUSDT','SHORT']==0
    assert case.x.legs['BTCUSDT','LONG']==Decimal('.0002')
    assert all(p['positionSide']=='SHORT' and p['side']=='BUY' for p in market_closes(case.x))
    assert case.runner.book.state(sid)=='COMMITTED'
