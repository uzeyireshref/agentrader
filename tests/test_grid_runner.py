import copy
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from agentrader.shared.exchange import ExchangeError
from agentrader.bot.grid_cells import CellOrders
from agentrader.bot.grid_runner import GridRunner
from agentrader.bot.plans import PlanService
from agentrader.bot.risk import number
from agentrader.shared.state import StateStore
from helpers.clock import stable_wall_clock
from test_grid_plan import grid_plan, grid_snapshot, limits
from helpers.atomic_opening import assert_atomic_opening
from test_v2_runner import ExecutionExchange


class GridExchange(ExecutionExchange):
    def __init__(self):
        super().__init__()
        self.price='75725';self.limit_pending=True
        self.late_fill=None
        self.brackets=copy.deepcopy(grid_snapshot()['brackets'])

    def get(self,path,params=None):
        if path=='/fapi/v1/leverageBracket':return [{'symbol':'BTCUSDT','brackets':copy.deepcopy(self.brackets)}]
        if path=='/fapi/v3/account':
            return {'availableBalance':'5000','assets':[{'asset':'USDT','availableBalance':'5000',
                     'walletBalance':'5000','initialMargin':'0','marginAvailable':True,'unrealizedProfit':'0'}],'positions':[]}
        if path=='/fapi/v1/assetIndex':return {'symbol':'USDTUSD','index':'1','askRate':'1','time':int(time.time()*1000)}
        if path=='/fapi/v1/income':return []
        return super().get(path,params)

    def request(self,method,path,params):
        if method=='POST'and path=='/fapi/v1/batchOrders':
            self.calls.append((method,path,dict(params)))
            return [self.request('POST','/fapi/v1/order',p)for p in json.loads(params['batchOrders'])]
        if method=='DELETE'and path=='/fapi/v1/batchOrders':
            self.calls.append((method,path,dict(params)))
            return [self.request('DELETE','/fapi/v1/order',{'symbol':params['symbol'],'origClientOrderId':c})
                    for c in json.loads(params['origClientOrderIdList'])]
        if method=='DELETE'and path=='/fapi/v1/order'and self.late_fill and params.get('origClientOrderId')==self.late_fill:
            # A completed fill wins the cancel race. Keep FILLED for the next detail read.
            self.fill(self.late_fill)
            self.late_fill = None
            self.calls.append((method, path, dict(params)))
            return {'code': -2011, 'msg': 'Unknown order sent.'}
        result=super().request(method,path,params)
        if method=='POST'and path=='/fapi/v1/order':
            cid=params['newClientOrderId']
            self.orders[cid]['avgPrice']=params.get('price',self.price)
            result=copy.deepcopy(self.orders[cid])
        return result

    def fill(self,cid,quantity=None):
        order=self.orders[cid]
        target=number(quantity)if quantity is not None else number(order['origQty'])
        delta=target-number(order['executedQty'])
        assert 0 <= delta and target <= number(order['origQty'])
        order.update(executedQty=str(target),status='FILLED'if target==number(order['origQty'])else'PARTIALLY_FILLED',
                     updateTime=int(time.time()*1000),avgPrice=order.get('price',self.price))
        self.amount+=delta*(1 if order['side']=='BUY'else -1)
        if delta:self.trades.append({'orderId':order['orderId'],'qty':str(delta),'side':order['side']})


def assert_closed(case, sid):
    case.assertIsNone(case.store.active_session(sid))
    case.assertEqual(case.runner.book.state(sid), 'RELEASED')
    case.assertEqual(case.x.amount, 0)
    case.assertEqual(case.x.get('/fapi/v1/openOrders'), [])
    case.assertEqual(case.x.get('/fapi/v1/openAlgoOrders'), [])


class GridRunnerTests(unittest.TestCase):
    def assert_cell(self, index, kind, price, qty='.0009'):
        order = self.x.orders[self.cell(index, kind)]
        self.assertEqual(order['status'], 'NEW')
        self.assertEqual(order['side'], 'SELL' if kind == 'REDUCE' else 'BUY')
        self.assertEqual(number(order['price']), price)
        self.assertEqual(order['origQty'], str(number(qty)))
        self.assertEqual(number(order['executedQty']), 0)
        self.assertEqual(order.get('reduceOnly', 'false'), 'true' if kind == 'REDUCE' else 'false')

    def assert_ladder(self):
        self.assertEqual(len(self.x.get('/fapi/v1/openOrders')), 4)
        for i, price in enumerate((73000, 74250, 75500)):
            self.assert_cell(i, 'OPEN', price)
        self.assert_cell(3, 'REDUCE', 78000)

    def test_long_cell_history_preserves_seed_and_uses_new_partial_fill(self):
        slots = [{'index': 0, 'quantity': '1', 'seed': True},
                 {'index': 1, 'quantity': '1', 'seed': False}]
        orders, results = [], {}

        def order(kind, cell, quantity, status='FILLED'):
            client_id = str(len(orders))
            orders.append(dict(kind=kind, cell=cell, proposal={'params': {'newClientOrderId': client_id}}))
            results[client_id] = dict(executedQty=quantity, status=status)
            return client_id

        order('SEED', None, '1')
        order('REDUCE', 0, '.2', 'CANCELED')
        for _ in range(1000):
            order('OPEN', 1, '.3')
            order('REDUCE', 1, '.3')
        partial = order('OPEN', 1, '.1', 'PARTIALLY_FILLED')
        session = {'compiled': {'slots': slots}}
        cells = CellOrders(orders, results)
        self.assertEqual(self.runner._inventory(session, cells, 0), number('.8'))
        self.assertEqual(self.runner._inventory(session, cells, 1), number('.1'))
        self.assertEqual([client_id for client_id, _ in cells.active(1)], [partial])

        refreshed = {**results, partial: dict(executedQty='.15', status='CANCELED')}
        current = CellOrders(orders, refreshed)
        self.assertFalse(current.active(1))
        self.assertEqual(self.runner._inventory(session, current, 1), number('.15'))

    def test_web_seed_reuses_authorization_preflight_and_resumes_with_close_all_echo(self):
        from agentrader.bot.grid_plan import compile_grid
        from agentrader.bot.preflight_identity import preflight_fingerprint
        from agentrader.shared.mutation_deadline import MutationDeadline
        token = self.service.create(self.plan,'local:test')['authorization_token']
        plan_id = self.plan['plan_id']
        def consent():
            self.service.authorize(plan_id,1,token,'approve','local:test')
        reviewed = compile_grid(self.plan,self.snap,self.runner.limits)
        result = self.runner.open(plan_id,1,True,expected_preflight=preflight_fingerprint(reviewed),
                                  entry_deadline=MutationDeadline.from_duration(60),
                                  _authorize=consent,defer_seed_management=True)
        self.assertEqual(result['state'],'ENTRY_SUBMITTED')
        self.assertEqual([p['type'] for method,_,p in self.x.calls if method=='POST'],['MARKET'])
        sid=result['session_id']
        self.runner.manage(sid,True)
        self.assertEqual(len(self.x.algos),2)
        for row in self.x.algos.values():
            row['reduceOnly']=True
        for _ in range(8):
            if self.runner.manage(sid,True)['state']=='GRID_RUNNING':
                break
        else:
            self.fail('Grid cells did not become active')
        self.runner.stop(sid,close_position=True,execute=True)
        for _ in range(8):
            if not self.store.active_session(sid):
                break
            self.runner.manage(sid,True)
        assert_closed(self, sid)

    def test_opening_rolls_back_all_local_records_and_commits_before_order_work(self):
        assert_atomic_opening(self)

    def test_reviewed_seed_change_is_rejected_before_reservation_or_post(self):
        from agentrader.bot.preflight_identity import preflight_fingerprint,PreflightChanged
        self.authorize();review=self.runner.open(self.plan['plan_id'],1,False)
        self.snap['mark']['markPrice']='75490';self.x.price='75490'
        with self.assertRaises(PreflightChanged):
            self.runner.open(self.plan['plan_id'],1,True,expected_preflight=preflight_fingerprint(review))
        self.assertFalse(self.x.calls);self.assertFalse(self.store.sessions())
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM risk_reservations').fetchone()[0],0)
    def setUp(self):
        self.enterContext(stable_wall_clock())
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'state.db'
        self.store=StateStore(self.path);self.service=PlanService(self.store,'local:test')
        self.plan=grid_plan();self.snap=grid_snapshot()
        self.snap.update(observed_at=time.time(),finished_at=time.time(),now_ms=int(time.time()*1000))
        self.x=GridExchange();self.runner=GridRunner(self.service,self.x,limits())
        self.mock=patch('agentrader.bot.execution_runner.collect_flat_snapshot',side_effect=lambda *a:copy.deepcopy(self.snap));self.mock.start()

    def tearDown(self):
        self.mock.stop()
        self.store.close()
        self.temp.cleanup()
        self.doCleanups()

    def authorize(self):
        created=self.service.create(self.plan,'local:test')
        self.service.authorize(self.plan['plan_id'],1,created['authorization_token'],'approve','local:test')

    def start(self):
        self.authorize()
        sid=self.runner.open(self.plan['plan_id'],1,True)['session_id']
        for _ in range(6):
            state = self.runner.manage(sid, True)['state']
            if state == 'GRID_RUNNING':
                return sid
        self.fail(f'GRID did not start, last state {state}')

    def test_cell_fill_between_history_and_position(self):
        sid=self.start()
        cid=next(cid for cid,o in self.x.orders.items() if o['status']=='NEW' and o['side']=='BUY')
        read=self.x.get
        advanced=False
        def get(path, params=None):
            nonlocal advanced
            result=read(path,params)
            if path=='/fapi/v1/userTrades' and not advanced:
                advanced=True
                self.x.fill(cid)
            return result
        self.x.get=get
        writes=list(self.x.calls)
        report=self.runner.manage(sid,False)
        self.assertEqual(report['state'],'MARKET_DATA_DEFERRED')
        self.assertEqual(self.x.calls,writes)
        self.assertIsNone(self.store.halt_reason())
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')
        self.assertNotEqual(self.runner.manage(sid,False)['state'],'MARKET_DATA_DEFERRED')

    def test_halt_keeps_unproven_or_uncertain_delivery_untouched(self):
        from agentrader.bot.halted_entries import cancel_halted_entries
        sid=self.start()
        s=self.store.active_session(sid)
        cid=self.cell(0,'OPEN')
        self.store.halt('halt')
        writes=list(self.x.calls)
        intent=self.store.intent(cid)
        ack=json.loads(intent['response'])
        self.store.update(cid,'UNKNOWN',ack)
        cancel_halted_entries(self.runner,s)
        self.assertEqual(self.x.calls,writes)
        self.store.update(cid,'NEW',ack | {'orderId':ack['orderId']+100000})
        with self.assertRaises((ValueError,ExchangeError)):
            cancel_halted_entries(self.runner,s)
        self.assertEqual(self.x.orders[cid]['status'],'NEW')
        self.assertTrue(self.store.halt_reason())

    def cell(self,index,kind):
        return [r['proposal']['params']['newClientOrderId']for r in self.store.sessions()[0]['orders']
                if r['cell']==index and r['kind']==kind][-1]

    def test_chunked_close_reconciles_unknown_partial_before_continuing_after_restart(self):
        market=dict(self.snap['symbol_info']['filters'][1],filterType='MARKET_LOT_SIZE',maxQty='.0018')
        self.snap['symbol_info']['filters'].append(market)
        read=self.x.get

        def get(path, params=None):
            if path == '/fapi/v1/exchangeInfo':
                return {'symbols':[copy.deepcopy(self.snap['symbol_info'])]}
            return read(path,params)

        def closes():
            return [p for method,path,p in self.x.calls
                    if method=='POST' and path=='/fapi/v1/order' and p.get('reduceOnly')=='true'
                    and p['type']=='MARKET']

        with patch.object(self.x,'get',side_effect=get):
            sid=self.start()
            for i in range(3):
                self.x.fill(self.cell(i,'OPEN'))
            self.assertEqual(self.x.amount,number('.0036'))
            tried=[]
            request=self.x.request

            def definitely_unsent(method,path,params):
                if method=='POST' and path=='/fapi/v1/order' and params.get('reduceOnly')=='true':
                    cid=params['newClientOrderId']
                    self.assertEqual(self.store.intent(cid)['state'],'SUBMITTING')
                    tried.append(cid)
                    raise ExchangeError('no bytes sent',delivery_status='NOT_SENT')
                return request(method,path,params)

            with patch.object(self.x,'request',side_effect=definitely_unsent), self.assertRaises(ExchangeError):
                self.runner.stop(sid,close_position=True,execute=True)
            rejected,=tried
            self.assertEqual(self.store.intent(rejected)['state'],'REJECTED')
            self.assertEqual(closes(),[])
            self.assertEqual(self.runner.book.state(sid),'COMMITTED')
            self.x.partial=True
            self.x.timeout=True
            with self.assertRaises(ExchangeError):
                self.runner.manage(sid,True)
            first,=closes()
            self.assertNotEqual(first['newClientOrderId'],rejected)
            self.assertEqual(number(first['quantity']),number('.0018'))
            self.assertEqual(self.store.intent(first['newClientOrderId'])['state'],'UNKNOWN')
            self.assertEqual(self.runner.book.state(sid),'COMMITTED')
            self.store.close()
            self.store=StateStore(self.path)
            self.service=PlanService(self.store,'local:test')
            self.runner=GridRunner(self.service,self.x,limits())
            self.x.partial=False

            def unavailable(path,params=None):
                if path=='/fapi/v1/order' and params.get('origClientOrderId')==first['newClientOrderId']:
                    raise ExchangeError('close status unavailable',delivery_status='READ_FAILED',retryable=True)
                return get(path,params)

            with patch.object(self.x,'get',side_effect=unavailable), self.assertRaises(ExchangeError):
                self.runner.manage(sid,True)
            self.assertEqual(closes(),[first])
            self.assertEqual(self.runner.book.state(sid),'COMMITTED')
            self.assertEqual(self.runner.manage(sid,True)['state'],'GRID_CLOSE_SUBMITTED')
            self.assertEqual(self.runner.manage(sid,True)['state'],'GRID_CLOSE_SUBMITTED')
            self.assertEqual(self.runner.book.state(sid),'COMMITTED')
            self.assertEqual(self.runner.manage(sid,True)['state'],'CLOSED')
            assert_closed(self, sid)
            self.assertEqual([number(p['quantity']) for p in closes()],list(map(number,['.0018','.0018','.0009'])))

    def test_preview_does_not_consume_authorization_or_reserve(self):
        self.authorize();r=self.runner.open(self.plan['plan_id'],1,False)
        self.assertEqual(r['state'],'READY');self.assertEqual(self.x.calls,[])
        self.assertEqual(self.service.show(self.plan['plan_id'],1)['state'],'AUTHORIZED')
        self.assertEqual(self.store.sessions(), [])
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM risk_reservations').fetchone()[0], 0)

    def test_grid_initializes_four_slots_and_protects_seed(self):
        sid=self.start()
        s=self.store.sessions()[0]
        self.assertEqual(len(s['orders']),5)
        self.assertEqual(len(self.x.algos),2)
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')
        self.assertEqual(self.x.amount,number('.0009'))
        self.assertEqual(self.x.orders[self.cell(3,'REDUCE')]['reduceOnly'],'true')
        self.assert_ladder()

    def test_stream_restart_reconciles_durable_fill_before_submitting_partner(self):
        from unittest.mock import Mock
        from agentrader.shared.runtime import stream_monitor_session
        sid=self.start();cid=self.cell(1,'OPEN');self.x.fill(cid)
        order=self.x.orders[cid]
        event=dict(kind='ORDER_TRADE_UPDATE', event_id='durable-fill', symbol='BTCUSDT',
                   client_id=cid, order_id=order['orderId'], side='BUY', status='FILLED',
                   cumulative_filled=order['executedQty'])
        self.store.save_stream_observation(sid,event)
        self.assertTrue(self.store.unresolved_account_command())
        self.store.close();self.store=StateStore(self.path)
        self.service=PlanService(self.store,'local:test');self.runner=GridRunner(self.service,self.x,limits())
        stream=Mock(generation=1);stream.connect.return_value={'state':'STREAM_CONNECTED','generation':1}
        before=len(self.x.calls)
        rows=list(stream_monitor_session(self.runner,sid,stream=stream,execute=True,iterations=1))
        self.assertEqual(rows[-1]['state'],'GRID_ORDER_SUBMITTED')
        self.assertEqual(rows[-1]['kind'],'REDUCE')
        self.assertEqual(len(self.x.calls),before+1)
        self.assert_cell(1, 'REDUCE', 75500)
        self.assertIsNone(self.store.pending_stream_observation(sid))
        self.assertFalse(self.store.unresolved_account_command())

    def test_grid_performance_uses_reconciled_fills_only(self):
        sid=self.start()
        first=self.runner.manage(sid,False)['grid']
        self.assertEqual((first['pending'], first['filled_exits']), (4,0))
        self.assertIsNone(first['net'])
        self.x.fill(self.cell(1,'OPEN'))
        self.assertEqual(self.runner.manage(sid,True)['kind'],'REDUCE')
        self.x.fill(self.cell(1,'REDUCE'))
        self.assertEqual(self.runner.manage(sid,True)['kind'],'OPEN')
        for trade in self.x.trades:
            trade.update(realizedPnl='0.30' if trade['side']=='SELL' else '0',commission='0.01',commissionAsset='USDT')
        before=len(self.x.calls)
        report=self.runner.manage(sid,False)
        metrics=report['grid']
        self.assertEqual((metrics['pending'],metrics['filled_exits']), (4,1))
        self.assertEqual((metrics['gross'],metrics['commission'],metrics['net']),('0.30','0.03','0.27'))
        self.assertEqual(metrics['legs'][0]['cells'],4)
        self.store.runtime_health(sid,report,time.time())
        self.assertEqual(json.loads(self.store.db.execute('SELECT value FROM control WHERE name=?',
            ('runtime_health:'+sid,)).fetchone()[0])['grid'],metrics)
        next(t for t in self.x.trades if number(t['qty']))['commissionAsset']='BNB'
        self.assertIsNone(self.runner.manage(sid,False)['grid']['net'])
        self.assertEqual(len(self.x.calls),before)
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')

    def test_fill_sell_refill_cycle_preserves_slot_capacity(self):
        sid=self.start();buy=self.cell(1,'OPEN');self.x.fill(buy)
        r=self.runner.manage(sid,True);self.assertEqual(r['kind'],'REDUCE')
        self.assert_cell(1, 'REDUCE', 75500)
        sell=self.cell(1,'REDUCE');self.x.fill(sell)
        self.assertEqual(self.runner.manage(sid,True)['kind'],'OPEN')
        self.assertNotEqual(self.cell(1,'OPEN'),buy)
        self.assert_ladder()
        self.assertEqual(self.x.amount, number('.0009'))
        self.assertLessEqual(abs(self.x.amount),number('.0036'))

    def test_lowered_exchange_leverage_cap_blocks_refill_before_new_open(self):
        sid=self.start();buy=self.cell(1,'OPEN');self.x.fill(buy)
        self.runner.manage(sid,True);sell=self.cell(1,'REDUCE');self.x.fill(sell)
        self.x.brackets[0]['initialLeverage']=10
        before=len([c for c in self.x.calls if c[0]=='POST' and c[2].get('side')=='BUY'])
        self.runner.manage(sid,True)
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST' and c[2].get('side')=='BUY']),before)
        sessions=self.store.sessions()+self.store.sessions(active=False)
        self.assertIn(sessions[0]['phase'],('STOPPING','CLOSED'))

    def test_partial_buy_cancels_remaining_then_sells_actual_fill(self):
        sid = self.start()
        opening = self.cell(1, 'OPEN')
        self.x.fill(opening, '.0004')
        self.assertEqual(self.runner.manage(sid,True)['state'],'GRID_PARTIAL_CANCELED')
        self.assertEqual(self.x.orders[opening]['status'], 'CANCELED')
        self.assertEqual(self.runner.book.state(sid), 'COMMITTED')
        self.assertEqual(self.runner.manage(sid,True)['kind'],'REDUCE')
        self.assert_cell(1, 'REDUCE', 75500, '0.0004')
        self.assertEqual(self.x.amount, number('.0013'))

    def test_partial_sell_never_refills_before_residual_is_sold(self):
        sid=self.start();cid=self.cell(3,'REDUCE');self.x.fill(cid,'.0004')
        self.runner.manage(sid,True)
        self.assertEqual(self.runner.manage(sid,True)['kind'],'REDUCE')
        self.assert_cell(3, 'REDUCE', 78000, '0.0005')
        self.assertEqual(self.runner.manage(sid,False)['grid']['filled_exits'],0)
        self.assertEqual(self.x.orders[cid]['status'], 'CANCELED')
        self.assertEqual(self.x.amount, number('.0005'))
        self.assertEqual({o['clientOrderId'] for o in self.x.get('/fapi/v1/openOrders')},
                         {self.cell(i, 'OPEN') for i in range(3)} | {self.cell(3, 'REDUCE')})

    def test_stop_inside_band_cancels_lower_buys_and_closes_late_fill(self):
        sid=self.start();self.x.late_fill=self.cell(0,'OPEN');self.x.price='73900'
        self.assertEqual(self.runner.manage(sid,True)['state'],'GRID_CLOSE_SUBMITTED')
        self.assertEqual(self.x.calls[-1][2]['quantity'],'0.0018')
        self.assertEqual(self.x.orders[self.cell(0,'OPEN')]['status'], 'FILLED')
        self.assertEqual(self.x.calls[-1][2]['reduceOnly'],'true')
        self.assertEqual(self.runner.manage(sid,True)['state'],'CLOSED')
        assert_closed(self, sid)

    def test_restart_queries_existing_orders_without_duplicate_posts(self):
        sid=self.start();before=len(self.x.calls)
        self.store.close();self.store=StateStore(self.path);self.service=PlanService(self.store,'local:test')
        self.runner=GridRunner(self.service,self.x,limits())
        read = self.x.get
        missing = set(self.x.algos)
        recovered = set()

        def lagged(path, params=None):
            if path == '/fapi/v1/algoOrder':
                if params.get('clientAlgoId') in missing:
                    missing.remove(params['clientAlgoId'])
                    raise ExchangeError('missing', -2013)
                if 'algoId' in params:
                    recovered.add(params['algoId'])
            return read(path, params)

        with patch.object(self.x, 'get', side_effect=lagged):
            self.assertEqual(self.runner.manage(sid,True)['state'],'GRID_RUNNING')
        self.assertEqual(len(self.x.algos), 2)
        self.assertFalse(missing)
        self.assertEqual(recovered, {a['algoId'] for a in self.x.algos.values()})
        self.assertEqual(len(self.x.calls),before)
        self.assert_ladder()

    def test_lost_seed_response_never_sends_another_seed(self):
        self.authorize();self.x.timeout=True
        with self.assertRaises(ExchangeError):self.runner.open(self.plan['plan_id'],1,True)
        sid=self.store.sessions()[0]['id']
        self.runner.manage(sid,True);self.runner.manage(sid,True)
        entries=[c for c in self.x.calls if c[0]=='POST'and c[1]=='/fapi/v1/order'and c[2]['side']=='BUY']
        self.assertEqual(len(entries),1)
        assert_closed(self, sid)

    def test_foreign_trade_halts_without_touching_account(self):
        sid=self.start();self.x.trades.append({'orderId':999,'qty':'.001','side':'BUY'})
        before=len(self.x.calls)
        with self.assertRaises(ValueError):self.runner.manage(sid,True)
        self.assertEqual(len(self.x.calls),before)

    def test_short_hedge_and_geometric_grid_use_inverse_sides(self):
        self.plan.update(direction='SHORT',position_mode='hedge',stop='79000',targets=[{'price':'72000','fraction':'1'}])
        self.plan['grid']['spacing']='GEOMETRIC';self.snap['position_mode']='hedge'
        self.x.short=True;self.x.hedge=True
        sid=self.start()
        self.assertLess(self.x.amount,0)
        p=self.x.orders[self.cell(0,'REDUCE')]
        self.assertEqual(p['side'],'BUY');self.assertEqual(p['positionSide'],'SHORT');self.assertNotIn('reduceOnly',p)
        self.assertEqual(self.runner.manage(sid,True)['state'],'GRID_RUNNING')

    def test_cancel_authority_drains_entries_without_forcing_position_close(self):
        sid=self.start();before=self.x.amount
        self.service.cancel(self.plan['plan_id'],1,'local:test')
        self.assertEqual(self.runner.manage(sid,True)['state'],'GRID_DRAINING')
        self.assertEqual(self.x.amount,before)
        remaining = self.x.get('/fapi/v1/openOrders')
        self.assertTrue(remaining)
        self.assertTrue(all(o['side'] == 'SELL' for o in remaining))
        self.assertIn(self.cell(3, 'REDUCE'), {o['clientOrderId'] for o in remaining})
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')
        self.x.fill(self.cell(3,'REDUCE'))
        self.assertEqual(self.runner.manage(sid,True)['state'],'CLOSED')
        assert_closed(self, sid)

    def test_explicit_stop_preview_does_not_cancel_or_close(self):
        sid=self.start();before=len(self.x.calls)
        self.assertEqual(self.runner.stop(sid,close_position=True)['next_phase'],'STOPPING')
        self.assertEqual(len(self.x.calls),before)
        self.assertEqual(self.store.sessions()[0]['phase'],'ACTIVE')

    def test_explicit_close_grid_cleans_orders_and_releases_envelope(self):
        sid=self.start()
        self.assertEqual(self.runner.stop(sid,close_position=True,execute=True)['state'],'GRID_CLOSE_SUBMITTED')
        self.assertEqual(self.runner.manage(sid,True)['state'],'CLOSED')
        assert_closed(self, sid)
        closed,=self.store.sessions(False)
        self.assertEqual(len(closed['closed_trade_proof']['trades']),2)

    def test_external_cancel_does_not_silently_recreate_order(self):
        sid=self.start();cid=self.cell(1,'OPEN');self.x.orders[cid]['status']='CANCELED'
        count=len([c for c in self.x.calls if c[0]=='POST'and c[2].get('side')=='BUY'])
        self.assertEqual(self.runner.manage(sid,True)['state'],'GRID_DRAINING')
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST'and c[2].get('side')=='BUY']),count)

    def test_external_target_cancel_is_not_recreated_or_forced_closed(self):
        sid=self.start();cid=self.cell(3,'REDUCE');self.x.orders[cid]['status']='CANCELED'
        before=len([c for c in self.x.calls if c[0]=='POST'])
        self.assertEqual(self.runner.manage(sid,True)['state'],'GRID_DRAINING')
        self.assertEqual(self.x.amount,number('.0009'))
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST']),before)
        self.assertEqual(len(self.x.get('/fapi/v1/openAlgoOrders')),2)

    def test_spent_exchange_stop_after_price_bounce_prevents_refill(self):
        sid=self.start();self.x.fill(self.cell(1,'OPEN'))
        self.runner.manage(sid,True);self.x.fill(self.cell(1,'REDUCE'))
        before=len(self.x.calls)
        def spend(*args):
            cid=self.store.sessions()[0]['protections'][0]['params']['clientAlgoId']
            self.x.algos[cid]['algoStatus']='FINISHED'
        with patch.object(self.runner,'_refill_risk',side_effect=spend):
            with self.assertRaises(ValueError):self.runner.manage(sid,True)
        self.assertEqual(len(self.x.calls),before)
        self.assertEqual(self.store.sessions()[0]['phase'],'STOPPING')

    def test_modified_grid_protection_is_rejected_before_write(self):
        sid=self.start();s=self.store.sessions()[0]
        s['protections'][0]['params']['triggerPrice']='70000';self.store.save_session(s)
        count=len(self.x.calls)
        with self.assertRaises(ValueError):self.runner.manage(sid,True)
        self.assertEqual(len(self.x.calls),count)

    def test_no_seed_grid_waits_with_bounded_pending_buys(self):
        self.plan['entry']['reference_price']='77750';self.snap['mark']['markPrice']='77750';self.x.price='77750'
        sid=self.start()
        self.assertEqual(self.x.amount,0)
        self.assertEqual(len(self.x.algos),0)
        self.assertEqual(len(self.x.get('/fapi/v1/openOrders')),4)
        for i in range(4):
            self.assert_cell(i, 'OPEN', 73000 + 1250*i)
        self.assertEqual(self.runner.manage(sid,True)['state'],'GRID_RUNNING')

    def test_partial_seed_stops_instead_of_overallocating_cells(self):
        self.authorize();self.x.partial=True
        sid=self.runner.open(self.plan['plan_id'],1,True)['session_id']
        self.x.partial=False
        for _ in range(4):
            if self.runner.manage(sid,True)['state']=='CLOSED':break
        self.assertEqual(self.store.sessions(),[])
        assert_closed(self, sid)
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST'and c[2].get('side')=='BUY']),1)

    def test_lost_refill_response_is_canceled_without_another_open(self):
        sid=self.start();self.x.fill(self.cell(1,'OPEN'));self.runner.manage(sid,True)
        self.x.fill(self.cell(1,'REDUCE'));self.x.timeout=True
        with self.assertRaises(ExchangeError):self.runner.manage(sid,True)
        before=len([c for c in self.x.calls if c[0]=='POST'and c[2].get('side')=='BUY'])
        self.runner.manage(sid,True);self.runner.manage(sid,True)
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST'and c[2].get('side')=='BUY']),before)
        assert_closed(self, sid)

    def native_stop(self,filled,status):
        s=self.store.sessions()[0];cid=s['protections'][0]['params']['clientAlgoId']
        self.x.algos[cid].update(algoStatus=status,actualOrderId='900')
        self.x.orders['native-900']={'symbol':'BTCUSDT','positionSide':'BOTH','side':'SELL','type':'MARKET',
                 'clientOrderId':'native-900','orderId':900,'origQty':'0.0009','executedQty':'0',
                 'status':'NEW','updateTime':int(time.time()*1000)}
        self.x.fill('native-900',filled)

    def test_native_stop_fill_closes_grid_without_another_market_exit(self):
        sid=self.start();self.native_stop('.0009','FINISHED')
        protections = self.store.active_session(sid)['protections']
        before=len([c for c in self.x.calls if c[0]=='POST'and c[1]=='/fapi/v1/order'and c[2]['type']=='MARKET'])
        self.assertEqual(self.runner.manage(sid,True)['state'],'CLOSED')
        assert_closed(self, sid)
        for proposal in protections:
            cid = proposal['params']['clientAlgoId']
            intent = self.store.intent(cid)
            self.assertIsNotNone(intent)
            self.assertEqual(intent['state'], self.x.algos[cid]['algoStatus'])
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST'and c[1]=='/fapi/v1/order'and c[2]['type']=='MARKET']),before)

    def test_native_stop_conflicting_fills_cannot_certify_grid_closure(self):
        sid=self.start();self.native_stop('.0009','FINISHED')
        fill=self.x.trades[-1]
        self.x.trades.extend([dict(fill,qty='.0001',side='BUY'),dict(fill,qty='.0001')])
        before=list(self.x.calls)
        with self.assertRaisesRegex(ValueError,'gerçekleşme'):
            self.runner.manage(sid,True)
        self.assertEqual(self.x.calls,before)
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')
        self.assertNotIn('closed_trade_proof',self.store.active_session(sid))

    def test_restart_after_native_stop_and_offline_entry_fill(self):
        sid=self.start()
        entry=self.cell(0,'OPEN')
        self.native_stop('.0009','FINISHED')
        self.assertEqual(self.x.amount,0)
        self.x.fill(entry)
        residual=self.x.amount
        self.assertGreater(residual,0)
        self.store.close()
        self.store=StateStore(self.path)
        self.runner=GridRunner(PlanService(self.store,'local:test'),self.x,limits())
        self.assertEqual(self.runner.manage(sid,True)['state'],'GRID_CLOSE_SUBMITTED')
        close=self.x.calls[-1][2]
        self.assertEqual(close['reduceOnly'],'true')
        self.assertEqual(number(close['quantity']),residual)
        self.assertEqual(self.runner.manage(sid,True)['state'],'CLOSED')
        assert_closed(self, sid)

    def test_partial_native_child_is_canceled_before_residual_close(self):
        sid=self.start();self.native_stop('.0004','TRIGGERED')
        self.assertEqual(self.runner.manage(sid,True)['state'],'GRID_CLOSE_SUBMITTED')
        self.assertEqual(self.x.orders['native-900']['status'],'CANCELED')
        self.assertEqual(self.x.calls[-1][2]['quantity'],'0.0005')
        self.assertEqual(self.runner.manage(sid,True)['state'],'CLOSED')
        assert_closed(self, sid)

    def test_read_only_grid_stop_reports_cleanup_without_account_mutation(self):
        sid=self.start();self.x.price='73900';before=len(self.x.calls)
        self.assertEqual(self.runner.manage(sid,False)['state'],'GRID_CANCEL_REQUIRED')
        self.assertEqual(len(self.x.calls),before)
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')

    def test_refill_risk_rejection_stops_pending_entries_before_closing(self):
        sid=self.start();self.x.fill(self.cell(1,'OPEN'));self.runner.manage(sid,True)
        self.x.fill(self.cell(1,'REDUCE'))
        before=len([c for c in self.x.calls if c[0]=='POST'and c[2].get('side')=='BUY'])
        with patch.object(self.runner,'_refill_risk',side_effect=ValueError('daily limit')):
            self.assertEqual(self.runner.manage(sid,True)['state'],'GRID_CLOSE_SUBMITTED')
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST'and c[2].get('side')=='BUY']),before)
        self.assertEqual(self.runner.manage(sid,True)['state'],'CLOSED')
        assert_closed(self, sid)

    def test_confirmed_full_fills_do_not_need_repeated_historical_order_queries(self):
        sid=self.start();buy=self.cell(1,'OPEN');self.x.fill(buy)
        self.runner.manage(sid,True);sell=self.cell(1,'REDUCE');self.x.fill(sell)
        self.runner.manage(sid,True)
        original=self.x.get
        def get(path,params=None):
            if path=='/fapi/v1/order'and self.x.orders[params['origClientOrderId']]['status']=='FILLED':
                raise ExchangeError('old order unavailable',-2013)
            return original(path,params)
        before=len(self.x.calls)
        with patch.object(self.x,'get',side_effect=get):
            self.assertEqual(self.runner.manage(sid,True)['state'],'GRID_RUNNING')
        self.assertEqual(len(self.x.calls),before)

    def test_stale_batch_before_send_defers_then_refills_under_fresh_authority(self):
        from agentrader.bot.batch_create import NativeBatchCreate
        submit = NativeBatchCreate.submit

        def delayed(batch, proposals, authorize, **options):
            def guard(params, phase):
                if phase == 'before_send':
                    late = time.time() + self.runner.limits.max_age_seconds + 1
                    with patch('agentrader.bot.grid_runner.time') as clock:
                        clock.time.return_value = late
                        return authorize(params, phase)
                return authorize(params, phase)
            return submit(batch, proposals, guard, **options)

        self.authorize()
        sid = self.runner.open(self.plan['plan_id'], 1, True, defer_seed_management=True)['session_id']
        with patch.object(NativeBatchCreate, 'submit', delayed):
            for _ in range(6):
                state = self.runner.manage(sid, True)['state']
                if state == 'MARKET_DATA_DEFERRED':
                    break
        self.assertEqual(state, 'MARKET_DATA_DEFERRED')
        self.assertFalse(any(path == '/fapi/v1/batchOrders' for _,path,_ in self.x.calls))
        self.assertFalse(self.store.halt_reason())
        for _ in range(6):
            state = self.runner.manage(sid, True)['state']
            if state == 'GRID_RUNNING':
                break
        self.assertEqual(state, 'GRID_RUNNING')
        self.assertEqual(sum(path == '/fapi/v1/batchOrders' for _,path,_ in self.x.calls), 1)
        self.assert_ladder()

    def test_acknowledged_protection_survives_lagged_client_lookup(self):
        from agentrader.bot.single_recovery import read_bound_algo
        from agentrader.shared.exchange import ExchangeError
        from unittest.mock import Mock
        exchange=Mock()
        ack={'algoId':123,'clientAlgoId':'demo-stop'}
        exchange.get.side_effect=[ExchangeError('missing',-2013),ack]
        self.assertEqual(read_bound_algo(exchange,ack,ack),ack)
        self.assertEqual(exchange.get.call_args.args,('/fapi/v1/algoOrder',{'algoId':123}))
        for mismatch in (dict(clientAlgoId='foreign'), dict(algoId=124)):
            exchange.get.side_effect = [ExchangeError('missing', -2013), ack | mismatch]
            with self.subTest(mismatch=mismatch), self.assertRaises(ValueError):
                read_bound_algo(exchange, ack, ack)
        exchange.get.side_effect=ExchangeError('missing',-2013)
        exchange.get.reset_mock()
        with self.assertRaises(ExchangeError):
            read_bound_algo(exchange,ack,{})
        exchange.get.assert_called_once()

    def test_initial_grid_batch_keeps_open_risk_within_reserved_slots(self):
        sid=self.start();batches=[c for c in self.x.calls if c[0]=='POST'and c[1]=='/fapi/v1/batchOrders']
        self.assertEqual(len(batches),1)
        orders=json.loads(batches[0][2]['batchOrders'])
        self.assertEqual(len(orders),4)
        self.assertEqual(len({p['newClientOrderId']for p in orders}),4)
        pending=sum((number(p['quantity'])for p in orders if p['side']=='BUY'),number(0))
        capacity=sum(number(p['quantity'])for p in self.store.sessions()[0]['compiled']['slots'])
        self.assertEqual(pending+abs(self.x.amount),capacity)
        self.assert_ladder()
