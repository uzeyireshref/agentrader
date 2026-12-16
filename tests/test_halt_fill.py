from dataclasses import replace
from unittest.mock import patch

import pytest

from agentrader.application.bot_engine import BotEngine
from agentrader.application.bot_worker import monitor
from agentrader.shared.exchange import ExchangeError
from agentrader.bot.risk import number
from types import SimpleNamespace


@pytest.mark.parametrize('neutral',[False,True])
def test_paused_grid_late_fill_with_missing_peer_stop(neutral):
    from test_multi_session import MultiSessionTests
    from test_neutral import NeutralTests
    case=NeutralTests() if neutral else MultiSessionTests()
    case.setUp()
    try:
        if neutral:
            sid,_,peer=case._neutral_with_single()
        else:
            case.wide_limits()
            peer=case.open('ETHUSDT')
            case.x.limit_pending=True
            case.runner,sid=case.open_grid('BTCUSDT')
        x=case.x
        x.mutation_sequence=0
        engine=BotEngine(SimpleNamespace(owner=case.service.owner),x,case.store,case.limits)
        del x.algos[next(k for k,a in x.algos.items() if a['symbol']=='ETHUSDT' and a['type']=='STOP_MARKET')]
        for algo in x.algos.values():
            if algo['symbol']=='BTCUSDT':
                algo.update(algoStatus='EXPIRED',updateTime=algo['updateTime']+1)
        cid=next(r['proposal']['params']['newClientOrderId'] for r in case.store.active_session(sid)['orders'] if r['kind']=='OPEN')
        start=len(x.calls)
        monitor(engine,{},first_session=peer)
        assert case.store.halt_reason() and x.orders[cid]['status']=='NEW'
        x.fill(cid)
        quantity=x.amounts['BTCUSDT']
        assert quantity>0
        for _ in range(6):
            monitor(engine,{},first_session=peer)
        sale,=[p for m,_,p in x.calls[start:] if m=='POST']
        assert (sale['symbol'],sale['type'],sale['side'],number(sale['quantity']))==('BTCUSDT','MARKET','SELL',quantity)
        assert x.amounts=={'BTCUSDT':0,'ETHUSDT':number('.0007')}
        assert case.runner.book.state(sid)=='RELEASED' and case.runner.book.state(peer)=='COMMITTED'
        assert case.store.halt_reason() and case.store.active_session(sid) is None
        assert case.store.db.execute("SELECT json_extract(value,'$.state') FROM control WHERE name=?",
                                     ('runtime_health:'+sid,)).fetchone()[0]=='CLOSED'
    finally:
        case.tearDown()


@pytest.mark.parametrize('strategy', ['single','grid','neutral'])
@pytest.mark.parametrize('race', ['before_listing','partial','lost_cancel','foreign_uncertainty'])
def test_paused_worker_reconciles_filled_opener(strategy,race):
    from test_bot_terminal import BotTerminalTests as TerminalFixture
    from test_grid_runner import GridRunnerTests as GridFixture
    from test_v2_runner import V2RunnerTests as SingleFixture
    from test_neutral import NeutralTests as NeutralFixture
    terminal=TerminalFixture()
    terminal.setUp()
    case={'single':SingleFixture,'grid':GridFixture,'neutral':NeutralFixture}[strategy]()
    case.setUp()
    try:
        if strategy=='single':
            case.limit_plan()
            sid=case.open()['session_id']
        else:
            sid=case.start()
        s=case.store.active_session(sid)
        cid=s['entry_id'] if strategy=='single' else next(
            r['proposal']['params']['newClientOrderId'] for r in s['orders'] if r['kind']=='OPEN')
        order=case.x.orders[cid]
        if strategy=='grid':
            for algo in case.x.algos.values():
                algo.update(algoStatus='EXPIRED',updateTime=algo['updateTime']+1)
        qty = '0.0001' if race=='partial' else order['origQty']
        def fill():
            if strategy!='single':
                case.x.fill(cid,qty)
                if strategy=='neutral':
                    other=next(o for o in case.x.orders.values() if o['positionSide']!=order['positionSide'] and o['status']=='NEW')
                    case.x.fill(other['clientOrderId'])
            else:
                order.update(executedQty=qty,status='PARTIALLY_FILLED' if race=='partial' else 'FILLED')
                case.x.amount=number(qty)
                case.x.trades.append(dict(orderId=order['orderId'],qty=qty,side=order['side']))
        case.store.halt('incident')
        with case.store.db:
            case.store.db.execute('INSERT INTO control VALUES(?,?)',('bot_monitor_paused:'+sid,'true'))
        engine=BotEngine(replace(terminal.settings,owner=case.service.owner),case.x,case.store,case.runner.limits)
        wire=case.x.request
        def race_request(method,path,params):
            if method=='DELETE' and params.get('orderId')==order['orderId'] and order['status']=='NEW' and race=='lost_cancel':
                fill()
                raise ExchangeError('order already filled',-2011)
            return wire(method,path,params)
        if race!='lost_cancel':
            fill()
        if race=='foreign_uncertainty':
            with case.store.db:
                case.store.db.execute("INSERT INTO v2_cancellations VALUES (?,?,?)",('other','{}','UNKNOWN'))
        before=len(case.x.calls)
        with patch.object(case.x,'request',side_effect=race_request):
            for _ in range(6):
                monitor(engine,{})
        writes=case.x.calls[before:]
        assert case.store.halt_reason()=='incident'
        assert not any(method=='POST' and path.endswith('/order') and p['type']=='LIMIT' for method,path,p in writes)
        if race=='foreign_uncertainty':
            assert not writes and case.runner.book.state(sid)=='COMMITTED'
            return
        if strategy=='single':
            assert case.x.amount == number(qty) > 0
            assert case.runner.book.state(sid) == 'COMMITTED'
            assert sorted(a['type'] for a in case.x.algos.values() if a['algoStatus']=='NEW')==['STOP_MARKET','TAKE_PROFIT_MARKET']
        else:
            assert case.store.active_session(sid) is None
            assert case.runner.book.state(sid)=='RELEASED'
            assert not case.x.get('/fapi/v1/openOrders')
            assert not case.x.get('/fapi/v1/openAlgoOrders')
            if strategy=='grid': assert case.x.amount==0
            else: assert not any(case.x.legs.values())
    finally:
        case.tearDown()
        case.doCleanups()
        terminal.tearDown()
        terminal.doCleanups()
