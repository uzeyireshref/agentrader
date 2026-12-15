import copy
import tempfile
import time
import unittest
from decimal import ROUND_FLOOR
from pathlib import Path
from unittest.mock import patch

from agentrader.shared.config import Config
from agentrader.shared.exchange import ExchangeError
from agentrader.bot.plans import PlanService
from agentrader.bot.preflight_errors import PreflightRejection
from agentrader.bot.risk import RiskLimits, number
from agentrader.shared.state import StateStore
from agentrader.bot.single_runner import SingleRunner
from helpers.atomic_opening import assert_atomic_opening
from test_plan_v2 import plan_v2
from test_v2_preflight import SnapshotExchange, snapshot


def algo_detail(algos, params):
    if 'clientAlgoId' in params:
        order = algos.get(params['clientAlgoId'])
    else:
        order = next((a for a in algos.values() if a['algoId'] == params['algoId']), None)
    if order is None:
        raise ExchangeError('missing', -2013, 400, delivery_status='READ_FAILED')
    return copy.deepcopy(order)


class ExecutionExchange:
    config = Config('demo-key', 'secret-never-output')
    offset_ms = 0

    def __init__(self, short=False, hedge=False):
        self.short, self.hedge = short, hedge
        self.orders, self.algos, self.trades, self.calls = {}, {}, [], []
        self.last_algo_id = 0
        self.symbol_settings = snapshot()['settings']
        self.amount, self.price = number(0), '80000'
        self.timeout = False
        self.partial = False
        self.algo_timeout = False
        self.cancel_timeout = False
        self.limit_pending = False

    def sync_time(self): pass

    def get(self, path, params=None):
        if path == '/fapi/v1/order':
            order = (self.orders.get(params['origClientOrderId']) if 'origClientOrderId' in params else
                     next((o for o in self.orders.values() if o['orderId']==params['orderId']), None))
            if order is None or order['symbol']!=params['symbol']:
                raise ExchangeError('missing', -2013)
            return copy.deepcopy(order)
        if path == '/fapi/v1/algoOrder':
            return algo_detail(self.algos, params)
        if path == '/fapi/v1/accountConfig':
            return {'canTrade':True,'multiAssetsMargin':True,'dualSidePosition':self.hedge}
        if path == '/fapi/v1/positionSide/dual':
            return {'dualSidePosition':self.hedge}
        if path == '/fapi/v1/symbolConfig':
            return [copy.deepcopy(self.symbol_settings)]
        if path == '/fapi/v1/leverageBracket' and params == {'symbol':'BTCUSDT'}:
            return [{'symbol':'BTCUSDT','brackets':snapshot()['brackets']}]
        if path == '/fapi/v1/userTrades':
            position_side = ('SHORT' if self.short else 'LONG') if self.hedge else 'BOTH'
            return [dict({'positionSide':position_side}, **row, symbol=params['symbol'], id=i+1, time=params['endTime'])
                    for i,row in enumerate(self.trades) if float(row['qty']) > 0]
        if path == '/fapi/v3/account':
            return dict(SnapshotExchange().get(path,params),positions=self.get('/fapi/v3/positionRisk'))
        if path == '/fapi/v3/positionRisk':
            return [{'symbol':'BTCUSDT','positionSide':('SHORT' if self.short else 'LONG') if self.hedge else 'BOTH',
                     'positionAmt':str(self.amount)}]
        if path == '/fapi/v1/openOrders':
            return [copy.deepcopy(o) for o in self.orders.values() if o['status'] in ('NEW','PARTIALLY_FILLED','PENDING_CANCEL')]
        if path == '/fapi/v1/openAlgoOrders':
            return [copy.deepcopy(o) for o in self.algos.values() if o['algoStatus']=='NEW']
        if path == '/fapi/v1/premiumIndex':
            return {'symbol':'BTCUSDT','markPrice':self.price,'time':int(time.time()*1000)}
        if path == '/fapi/v1/exchangeInfo':
            return {'symbols':[snapshot()['symbol_info']]}
        raise AssertionError(path)

    def request(self, method, path, params):
        self.calls.append((method,path,copy.deepcopy(params)))
        if method == 'DELETE':
            if path.endswith('algoOrder'):
                order = self.algos[params['clientAlgoId']]
                order['algoStatus'] = 'CANCELED'
                if 'updateTime' in order:
                    order['updateTime'] += 1
            else:
                cid = params.get('origClientOrderId')
                if cid is None:
                    cid = next(cid for cid, order in self.orders.items() if order['orderId'] == params['orderId'])
                self.orders[cid]['status']='CANCELED'
            if self.cancel_timeout:
                self.cancel_timeout=False
                raise ExchangeError('cancel timeout', delivery_status='UNKNOWN')
            return {}
        if path.endswith('algoOrder'):
            existing = [int(order['algoId']) for order in self.algos.values()]
            self.last_algo_id = max([self.last_algo_id, *existing]) + 1
            self.algos[params['clientAlgoId']] = params | {'algoStatus':'NEW','orderType':params['type'],
                                                         'algoId':self.last_algo_id,'updateTime':1}
            if self.algo_timeout:
                self.algo_timeout=False
                raise ExchangeError('algo timeout', delivery_status='UNKNOWN')
            return copy.deepcopy(self.algos[params['clientAlgoId']])
        cid=params['newClientOrderId']
        q=number(params['quantity'])
        fill=(q/2/number('.0001')).to_integral_value(rounding=ROUND_FLOOR)*number('.0001') if self.partial else q
        pending = params['type'] == 'LIMIT' and self.limit_pending
        if pending: fill=number(0)
        order=params | {'clientOrderId':cid,'orderId':len(self.orders)+1,'origQty':str(q),
                        'avgPrice':'80000',
                        'executedQty':str(fill),'status':'NEW' if pending else ('PARTIALLY_FILLED' if self.partial else 'FILLED'),
                        'updateTime':int(time.time()*1000)}
        self.orders[cid]=order
        self.amount += fill*(1 if params['side']=='BUY' else -1)
        self.trades.append({'orderId':order['orderId'],'qty':str(fill),'side':params['side']})
        if self.timeout:
            self.timeout=False
            raise ExchangeError('timeout', delivery_status='UNKNOWN')
        return copy.deepcopy(order)


class V2RunnerTests(unittest.TestCase):
    def test_opening_rolls_back_all_local_records_and_commits_before_order_work(self):
        assert_atomic_opening(self)

    def test_transient_read_failure_does_not_create_global_halt(self):
        self.authorize();sid=self.open()['session_id']
        with patch.object(self.x,'get',side_effect=ExchangeError('temporary',delivery_status='READ_FAILED',retryable=True)):
            with self.assertRaises(ExchangeError):self.runner.manage(sid,False)
        self.assertIsNone(self.store.halt_reason())
        self.assertEqual(self.runner.manage(sid,False)['state'],'MANAGING')

    def test_unknown_mutation_preserves_global_halt(self):
        self.authorize();sid=self.open()['session_id']
        with patch.object(self.runner,'_manage',side_effect=ExchangeError('unknown',delivery_status='UNKNOWN')):
            with self.assertRaises(ExchangeError):self.runner.manage(sid,True)
        self.assertIsNotNone(self.store.halt_reason())

    def test_read_failure_after_mutation_attempt_is_not_treated_as_readonly(self):
        self.authorize();sid=self.open()['session_id'];self.x.mutation_sequence=0
        def changed(*args):
            self.x.mutation_sequence+=1
            raise ExchangeError('read after mutation',delivery_status='READ_FAILED',retryable=True)
        with patch.object(self.runner,'_manage',side_effect=changed):
            with self.assertRaises(ExchangeError):self.runner.manage(sid,True)
        self.assertIsNotNone(self.store.halt_reason())
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/'state.db'
        self.store=StateStore(self.path)
        self.service=PlanService(self.store,'local:test')
        self.plan=plan_v2()
        self.plan['entry'].update(condition='IMMEDIATE',trigger_price=None)
        self.x=ExecutionExchange()
        self.runner=SingleRunner(self.service,self.x,RiskLimits())
        self.snap=snapshot()
        self.snap.update(observed_at=time.time(),finished_at=time.time(),now_ms=int(time.time()*1000))
        self.mock=patch('agentrader.bot.execution_runner.collect_flat_snapshot',side_effect=lambda *a:copy.deepcopy(self.snap))
        self.mock.start()

    def tearDown(self):
        self.mock.stop()
        self.store.close()
        self.temp.cleanup()

    def authorize(self):
        created=self.service.create(self.plan,'local:test')
        self.service.authorize(self.plan['plan_id'],1,created['authorization_token'],'approve','local:test')

    def restart(self):
        self.store.close()
        self.store = StateStore(self.path)
        self.service = PlanService(self.store, 'local:test')
        self.runner = SingleRunner(self.service, self.x, self.runner.limits)
        return self.runner

    def open(self, execute=True):
        return self.runner.open(self.plan['plan_id'],1,execute)

    def test_single_can_manage_selected_protections_across_restart(self):
        from agentrader.bot.single_evidence import projected_status

        # TP-only: no fabricated stop, including after rebuilding the runner.
        self.plan['stop'] = None
        self.plan['execution']['margin_mode'] = 'ISOLATED'
        self.snap['settings'].update(marginType='ISOLATED', isAutoAddMargin='false')
        self.x.symbol_settings = self.snap['settings']
        self.authorize()
        sid = self.open()['session_id']
        self.assertEqual([order['type'] for order in self.x.algos.values()], ['TAKE_PROFIT_MARKET'])
        session = self.store.active_session(sid)
        self.assertEqual(projected_status(self.store.db, session), 'MANAGING_WITHOUT_STOP')
        self.assertIsNone(self.store.halt_reason())
        restarted = self.restart()
        sends = list(self.x.calls)
        self.assertEqual(restarted.manage(sid, True)['status'], 'without_stop')
        self.assertEqual(self.x.calls, sends)

    def test_single_can_manage_without_any_protection(self):
        self.plan.update(stop=None, targets=[])
        self.plan['execution']['margin_mode'] = 'ISOLATED'
        self.snap['settings'].update(marginType='ISOLATED', isAutoAddMargin=False)
        self.x.symbol_settings = self.snap['settings']
        self.authorize()
        report = self.open()
        self.assertEqual(report['status'], 'without_stop')
        self.assertEqual(report['protections_verified'], 0)
        self.assertEqual([params['type'] for method, path, params in self.x.calls if method == 'POST'], ['MARKET'])
        self.assertEqual(self.runner.manage(report['session_id'], True)['status'], 'without_stop')

    def test_single_stop_and_trailing_do_not_require_take_profit(self):
        self.plan['targets'] = []
        self.plan['management']['trailing'] = dict(activation_price='80800', distance_bps='100', min_step_bps='25')
        self.authorize()
        report = self.open()
        self.assertEqual(report['status'], 'protected')
        self.assertEqual([order['type'] for order in self.x.algos.values()], ['STOP_MARKET'])

    def test_restored_owned_position_gets_fresh_close_position_protection(self):
        from agentrader.shared.restore_fence import MARKER, check_dispatch

        self.authorize()
        sid = self.open()['session_id']
        session = self.store.active_session(sid)
        missing = session['protections'][0]['params']['clientAlgoId']
        del self.x.algos[missing]
        with self.store.db:
            self.store.db.execute('DELETE FROM intents WHERE client_id=?', (missing,))
            # Model a pre-R2 backup with the proposal but no previous protection evidence.
            if self.store.db.execute("SELECT 1 FROM sqlite_master WHERE name='single_protection_evidence'").fetchone():
                self.store.db.execute('DELETE FROM single_protection_evidence WHERE session_id=?', (sid,))
        (self.path.parent / MARKER).write_text('{}')
        send = self.x.request

        def checked(method, endpoint, params):
            check_dispatch(self.path, method, endpoint, params, self.store.db)
            return send(method, endpoint, params)

        self.x.calls.clear()
        with patch.object(self.x, 'request', side_effect=checked):
            self.assertEqual(self.runner.manage(sid, False)['state'], 'PROTECTION_REQUIRED')
            result = self.runner.manage(sid, True)
        self.assertEqual(result['state'], 'MANAGING')
        method, endpoint, params = self.x.calls[0]
        self.assertEqual(len(self.x.calls), 1)
        self.assertEqual((method, endpoint), ('POST', '/fapi/v1/algoOrder'))
        self.assertEqual(params['closePosition'], 'true')
        self.assertNotEqual(params['clientAlgoId'], missing)

    def test_restored_missing_entry_record_does_not_release_risk(self):
        from agentrader.shared.restore_fence import MARKER

        self.authorize()
        sid = self.open()['session_id']
        session = self.store.active_session(sid)
        with self.store.db:
            self.store.db.execute('DELETE FROM intents WHERE client_id=?', (session['entry_id'],))
        (self.path.parent / MARKER).write_text('{}')
        self.x.calls.clear()
        with self.assertRaisesRegex(ValueError, 'RESTORE_RECONCILIATION_REQUIRED'):
            self.runner.manage(sid, True)
        self.assertEqual(self.x.calls, [])
        self.assertIsNotNone(self.store.active_session(sid))
        self.assertEqual(self.runner.book.state(sid), 'COMMITTED')

    def test_preview_does_not_claim_or_send(self):
        self.authorize()
        self.assertEqual(self.open(False)['state'],'READY')
        self.assertEqual(self.store.sessions(), [])
        self.assertEqual(self.store.intents(), [])
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM risk_reservations').fetchone()[0], 0)
        self.assertEqual(self.x.calls,[])
        self.assertEqual(self.service.show(self.plan['plan_id'],1)['state'],'AUTHORIZED')

    def test_new_filter_restriction_after_preflight_blocks_first_post(self):
        self.plan['entry'].update(condition='LIMIT',trigger_price='79900')
        original_get=self.x.get
        def get(path,params=None):
            result=original_get(path,params)
            if path=='/fapi/v1/exchangeInfo':
                result['symbols'][0]['filters'].append(dict(filterType='PERCENT_PRICE',multiplierDown='.9',multiplierUp='.99'))
            return result
        self.x.get=get
        self.authorize()
        with self.assertRaisesRegex(ValueError,'bandın dışında'):self.open()
        self.assertEqual(self.x.calls,[])
        intent=self.store.intent(self.store.sessions()[0]['entry_id'])
        self.assertEqual(intent['state'],'REJECTED')
        self.assertIsNone(self.store.halt_reason())

    def test_stale_send_reference_blocks_first_post_after_valid_preflight(self):
        original_get=self.x.get
        def get(path,params=None):
            result=original_get(path,params)
            if path=='/fapi/v1/premiumIndex':result['time']-=20000
            return result
        self.x.get=get
        self.authorize()
        with self.assertRaises(PreflightRejection) as rejected:self.open()
        self.assertEqual(rejected.exception.reason,'SNAPSHOT_STALE')
        self.assertEqual(self.x.calls,[])
        self.assertIsNone(self.store.halt_reason())
        self.assertEqual(self.runner.manage(self.store.sessions()[0]['id'],False)['state'],'CLOSED')

    def test_send_guard_read_failure_is_proven_unsent_not_unknown_delivery(self):
        self.check_entry_refusal(ExchangeError('read timeout',delivery_status='READ_FAILED'),'ENTRY_PREFLIGHT_READ_FAILED')

    def test_entry_quota_refusal_is_proven_unsent(self):
        from agentrader.shared.errors import LocalRateLimit
        self.check_entry_refusal(LocalRateLimit('quota',delivery_status='NOT_SENT'),'LOCAL_RATE_LIMIT')

    def check_entry_refusal(self,error,reason):
        import json
        original_get=self.x.get
        def get(path,params=None):
            if path=='/fapi/v1/exchangeInfo':raise error
            return original_get(path,params)
        self.x.get=get
        self.authorize()
        with self.assertRaises(ExchangeError):self.open()
        intent=self.store.intent(self.store.sessions()[0]['entry_id'])
        self.assertEqual(intent['state'],'REJECTED')
        self.assertEqual(json.loads(intent['response']),
                         {'code': None, 'delivery_status': 'NOT_SENT', 'reason': reason})
        self.assertIsNone(self.store.halt_reason())
        sid=self.store.sessions()[0]['id']
        self.assertEqual(self.service.show(self.plan['plan_id'],1)['state'],'NEEDS_REVIEW')
        self.x.get=original_get
        self.assertEqual(self.runner.manage(sid,False)['state'],'CLOSED')
        self.assertEqual(self.runner.book.state(sid), 'RELEASED')
        self.assertEqual(self.x.amount, 0)
        self.assertEqual(self.x.calls,[])

    def test_dense_trade_history_reconciles_and_foreign_fill_on_later_page_halts(self):
        from test_history import TradeExchange, trade
        self.authorize()
        opened = self.open()
        order = next(iter(self.x.orders.values()))
        timestamp = int(time.time()*1000)
        quantity = str(number(order['executedQty'])/2000)
        rows = [dict(trade(i, timestamp), orderId=order['orderId'], positionSide=order['positionSide'], qty=quantity)
                for i in range(2000)]
        history = TradeExchange(rows)
        original_get = self.x.get
        def get(path, params=None):
            return history.get(path, params) if path.endswith('/userTrades') else original_get(path, params)
        self.x.get = get
        self.assertEqual(self.runner.manage(opened['session_id'], True)['state'], 'MANAGING')
        self.assertEqual(len(history.calls), 3)
        count = len(self.x.calls)
        rows.append(dict(trade(2000, timestamp), orderId=99999))
        with self.assertRaises(ValueError):
            self.runner.manage(opened['session_id'], True)
        self.assertEqual(len(self.x.calls), count)
        self.assertIsNotNone(self.store.halt_reason())

    def assert_protected_long(self, sid):
        session = self.store.active_session(sid)
        entry = self.x.orders[session['entry_id']]
        self.assertEqual(self.x.amount, number(entry['executedQty']))
        self.assertGreater(self.x.amount, 0)
        self.assertEqual(self.runner.book.state(sid), 'COMMITTED')
        active = self.x.get('/fapi/v1/openAlgoOrders')
        self.assertCountEqual([a['clientAlgoId'] for a in active],
                              [p['params']['clientAlgoId'] for p in session['protections']])
        self.assertCountEqual([(a['orderType'], a['side']) for a in active],
                              [('STOP_MARKET', 'SELL'), ('TAKE_PROFIT_MARKET', 'SELL')])
        for order in active:
            self.assertEqual(self.store.intent(order['clientAlgoId'])['state'], 'NEW')

    def test_authorized_long_protects_and_restart_never_reenters(self):
        self.authorize()
        result=self.open()
        self.assertEqual(result['state'],'MANAGING')
        self.assertEqual(result['protections_verified'],2)
        self.assertEqual(len(self.x.calls),3)
        sid=result['session_id']
        self.restart()
        self.assertEqual(self.runner.manage(sid,True)['state'],'MANAGING')
        self.assertEqual(len(self.x.calls),3)
        with self.assertRaises(ValueError):self.open()
        self.assert_protected_long(sid)

    def test_short_hedge_uses_correct_entry_and_protection_sides(self):
        self.plan.update(direction='SHORT',position_mode='hedge',stop='81600',targets=[{'price':'78400','fraction':'1'}])
        self.snap['position_mode']='hedge'
        self.x.short=True;self.x.hedge=True
        self.authorize()
        sid = self.open()['session_id']
        self.assertLess(self.x.amount, 0)
        self.assertEqual(self.runner.book.state(sid), 'COMMITTED')
        self.assertCountEqual([(a['orderType'], a['side'], a['positionSide'])
                               for a in self.x.get('/fapi/v1/openAlgoOrders')],
                              [('STOP_MARKET', 'BUY', 'SHORT'), ('TAKE_PROFIT_MARKET', 'BUY', 'SHORT')])
        self.assertEqual(self.x.calls[0][2]['side'],'SELL')
        self.assertEqual(self.x.calls[1][2]['side'],'BUY')
        self.assertEqual(self.x.calls[1][2]['positionSide'],'SHORT')

    def test_lost_entry_response_is_recovered_without_second_entry(self):
        self.authorize();self.x.timeout=True
        with self.assertRaises(ExchangeError):self.open()
        sid=self.store.sessions()[0]['id']
        self.assertEqual(self.runner.manage(sid,True)['state'],'MANAGING')
        entries=[c for c in self.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/order']
        self.assertEqual(len(entries),1)
        self.assert_protected_long(sid)

    def test_ack_response_can_be_minimal_and_result_is_reconciled_by_query(self):
        self.plan['entry']['order_response_type']='ACK'
        original_request=self.x.request
        def request(method,path,params):
            result=original_request(method,path,params)
            if method=='POST' and path=='/fapi/v1/order':
                return {'orderId':result['orderId'],'clientOrderId':result['clientOrderId']}
            return result
        self.x.request=request
        self.authorize()
        result=self.open()
        self.assertEqual(result['state'],'MANAGING')
        self.assertEqual(result['protections_verified'],2)
        entry=self.x.calls[0][2]
        self.assertEqual(entry['newOrderRespType'],'ACK')
        self.assertEqual(self.store.intent(entry['newClientOrderId'])['state'],'FILLED')
        self.assert_protected_long(result['session_id'])

    def test_result_preference_survives_lost_reply_and_restart_without_reposting(self):
        import json
        self.plan['entry']['order_response_type']='RESULT'
        self.authorize();self.x.timeout=True
        with self.assertRaises(ExchangeError):self.open()
        sid=self.store.sessions()[0]['id']
        self.restart()
        self.assertEqual(self.runner.manage(sid,True)['state'],'MANAGING')
        entries=[c for c in self.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/order']
        self.assertEqual(len(entries),1)
        params=entries[0][2]
        self.assertEqual(params['newOrderRespType'],'RESULT')
        self.assertEqual(json.loads(self.store.intent(params['newClientOrderId'])['params'])['newOrderRespType'],'RESULT')
        self.assert_protected_long(sid)

    def test_changed_prepared_response_type_is_rejected_before_further_delivery(self):
        self.plan['entry']['order_response_type']='RESULT'
        self.authorize();result=self.open()
        session=self.store.sessions()[0]
        session['prepared']['entry']['params']['newOrderRespType']='ACK'
        self.store.save_session(session)
        count=len(self.x.calls)
        with self.assertRaises(ValueError):self.runner.manage(result['session_id'],True)
        self.assertEqual(len(self.x.calls),count)

    def test_result_limit_response_does_not_imply_a_filled_position(self):
        self.plan['entry'].update(condition='LIMIT',trigger_price='79900',order_response_type='RESULT')
        self.x.limit_pending=True
        self.authorize();result=self.open()
        self.assertEqual(self.x.amount,0)
        self.assertEqual(len(self.x.algos),0)
        entries=[c for c in self.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/order']
        self.assertEqual(len(entries),1)
        self.assertEqual(entries[0][2]['newOrderRespType'],'RESULT')
        self.assertEqual(result['state'],'ENTRY_PENDING')

    def test_partial_entry_is_canceled_before_protection(self):
        self.authorize();self.x.partial=True
        result=self.open()
        self.assertEqual(result['state'],'MANAGING')
        self.assertEqual(self.x.calls[1][0],'DELETE')
        self.assertEqual(self.x.calls[2][1],'/fapi/v1/algoOrder')
        self.assert_protected_long(result['session_id'])

    def test_foreign_trade_prevents_automatic_management(self):
        self.authorize();result=self.open()
        self.x.trades.append({'orderId':999,'qty':'.001','side':'BUY'})
        before=len(self.x.calls)
        with self.assertRaises(ValueError):self.runner.manage(result['session_id'],True)
        self.assertEqual(len(self.x.calls),before)

    def test_crossed_stop_closes_reduce_only_then_cleans_protections(self):
        self.authorize();result=self.open();sid=result['session_id']
        self.x.price='78000'
        with patch.object(self.x,'get',wraps=self.x.get) as reads:
            self.assertEqual(self.runner.manage(sid,True)['state'],'EXIT_SUBMITTED')
        for name in ('openOrders','openAlgoOrders'):
            scopes=[call.args[1] if len(call.args)>1 else None for call in reads.call_args_list
                    if call.args[0]=='/fapi/v1/'+name]
            self.assertEqual(scopes[0],None)
            self.assertEqual(scopes[1:],[{'symbol':'BTCUSDT'}]*(len(scopes)-1))
            self.assertGreater(len(scopes),1)
        self.assertEqual(self.x.calls[-1][2]['reduceOnly'],'true')
        self.assertEqual(self.runner.manage(sid,True)['state'],'CLOSED')
        self.assertEqual(self.store.sessions(),[])
        self.assertEqual(self.x.amount,0)
        self.assertEqual(len(self.x.algos), 2)
        self.assertTrue(all(a['algoStatus']=='CANCELED' for a in self.x.algos.values()))
        self.assertEqual(self.runner.book.state(sid), 'RELEASED')

    def test_read_only_manage_never_submits_missing_protection(self):
        self.authorize();self.x.timeout=True
        with self.assertRaises(ExchangeError):self.open()
        sid=self.store.sessions()[0]['id'];before=len(self.x.calls)
        self.assertEqual(self.runner.manage(sid,False)['state'],'PROTECTION_REQUIRED')
        self.assertEqual(len(self.x.calls),before)

    def test_wrong_key_cannot_resume_session(self):
        self.authorize();result=self.open()
        self.x.config=Config('another-key','secret')
        runner=SingleRunner(self.service,self.x,RiskLimits())
        writes = list(self.x.calls)
        with self.assertRaises(ValueError):runner.manage(result['session_id'],True)
        self.assertEqual(self.x.calls, writes)
        self.assert_protected_long(result['session_id'])

    def test_unapproved_and_unsupported_scope_never_submit(self):
        with self.assertRaises(ValueError):
            self.service.create(self.plan | {'environment': 'live'}, 'local:test')
        self.assertEqual(self.store.sessions(), [])
        self.service.create(self.plan,'local:test')
        with self.assertRaises(ValueError):self.open()
        self.assertEqual(self.x.calls,[])

    def test_price_or_budget_change_after_claim_blocks_entry(self):
        from contextlib import closing
        for field in ('price', 'collateral'):
            with self.subTest(field=field), closing(StateStore(self.path.with_name(field+'.db'))) as store:
                service = PlanService(store, 'local:test')
                plan_id = self.plan['plan_id']
                token = service.create(self.plan, 'local:test')['authorization_token']
                service.authorize(plan_id, 1, token, 'approve', 'local:test')
                runner = SingleRunner(service, self.x, self.runner.limits)
                changed = copy.deepcopy(self.snap)
                if field == 'price':
                    changed['mark']['markPrice'] = '81000'
                else:
                    changed['collateral'] = '0.01'
                with patch('agentrader.bot.execution_runner.collect_flat_snapshot',
                           side_effect=[self.snap, changed]) as reads:
                    with self.assertRaises(PreflightRejection) as denied:
                        runner.open(plan_id, 1, True)
                expected = 'PRICE_DRIFT_EXCEEDED' if field == 'price' else 'COLLATERAL_INSUFFICIENT'
                self.assertEqual(denied.exception.reason, expected)
                self.assertEqual(reads.call_count, 2)
                self.assertIsNotNone(service.show(plan_id, 1)['action_id'])
                self.assertEqual(self.x.calls, [])
                self.assertEqual(self.x.amount, 0)

    def test_partial_close_expires_before_residual_close(self):
        self.authorize();sid=self.open()['session_id']
        self.x.price='78000';self.x.partial=True
        self.runner.manage(sid,True)
        self.x.partial=False
        entry, sale = self.x.orders.values()
        remaining = self.x.amount
        sale.update(status='EXPIRED',updateTime=sale['updateTime']+1)
        self.runner.manage(sid,True)
        self.assertEqual(number(self.x.calls[-1][2]['quantity']), remaining)
        self.assertEqual(self.x.calls[-1][2]['reduceOnly'],'true')
        self.assertEqual(self.x.amount,0)
        self.assertEqual(self.runner.manage(sid,True)['state'],'CLOSED')

    def test_revocation_after_claim_blocks_post(self):
        self.authorize()
        def revoke(*args):
            if self.store.sessions():
                self.service.cancel(self.plan['plan_id'],1,'local:test')
            return copy.deepcopy(self.snap)
        with patch('agentrader.bot.execution_runner.collect_flat_snapshot',side_effect=revoke):
            # The second scope check immediately before sending must see revocation.
            with self.assertRaises(ValueError):self.open()
        self.assertEqual(self.x.calls,[])

    def test_lost_stop_response_is_queried_and_not_resubmitted(self):
        self.authorize();self.x.algo_timeout=True
        with self.assertRaises(ExchangeError):self.open()
        sid=self.store.sessions()[0]['id']
        self.assertEqual(self.runner.manage(sid,True)['state'],'MANAGING')
        stop_posts=[c for c in self.x.calls if c[0]=='POST' and c[2].get('type')=='STOP_MARKET']
        self.assertEqual(len(stop_posts),1)
        self.assert_protected_long(sid)

    def test_modified_saved_protection_is_rejected_before_mutation(self):
        self.authorize();sid=self.open()['session_id']
        s=self.store.sessions()[0]
        s['protections'][0]['params']['triggerPrice']='70000'
        self.store.save_session(s)
        before=len(self.x.calls)
        with self.assertRaises(ValueError):self.runner.manage(sid,True)
        self.assertEqual(len(self.x.calls),before)

    def test_definite_unsent_entry_can_retire_after_flat_read(self):
        self.authorize()
        changed=copy.deepcopy(self.snap);changed['mark']['markPrice']='81000'
        with patch('agentrader.bot.execution_runner.collect_flat_snapshot',side_effect=[self.snap,changed]):
            with self.assertRaises(ValueError):self.open()
        sid=self.store.sessions()[0]['id']
        self.x.amount=number('0.001')
        with self.assertRaisesRegex(ValueError,'Hedef sembolde'):self.runner.manage(sid,False)
        self.assertEqual(self.runner.book.state(sid),'RESERVED')
        self.x.amount=number(0)
        self.assertEqual(self.runner.manage(sid,False)['state'],'CLOSED')
        self.assertEqual(self.runner.book.state(sid),'RELEASED')
        self.assertEqual(self.x.calls,[])

    def test_lost_cancel_response_is_reconciled_without_second_delete(self):
        self.authorize();self.x.partial=True;self.x.cancel_timeout=True
        with self.assertRaises(ExchangeError):self.open()
        sid=self.store.sessions()[0]['id']
        self.assertEqual(self.runner.manage(sid,True)['state'],'MANAGING')
        self.assertEqual(len([c for c in self.x.calls if c[0]=='DELETE']),1)
        self.assert_protected_long(sid)

    def test_limit_fill_racing_cancel_protects_and_reconciles_terminal_entry(self):
        from agentrader.bot.uncertainty import uncertain_financial

        self.limit_plan(partial=True)
        send=self.x.request

        def complete_while_canceling(method,path,params):
            if method == 'DELETE' and path == '/fapi/v1/order':
                self.x.calls.append((method,path,params))
                order=self.x.orders[params['origClientOrderId']]
                remaining=number(order['origQty'])-number(order['executedQty'])
                order.update(status='FILLED',executedQty=order['origQty'],updateTime=order['updateTime']+1)
                self.x.amount+=remaining
                self.x.trades.append({'orderId':order['orderId'],'qty':str(remaining),'side':'BUY'})
                raise ExchangeError('already filled',-2011,400,delivery_status='REJECTED')
            return send(method,path,params)

        with patch.object(self.x,'request',side_effect=complete_while_canceling):
            report=self.open()
        self.assertEqual(report['state'],'MANAGING')
        self.assertEqual(self.store.db.execute('SELECT state FROM v2_cancellations').fetchone()[0],'TERMINAL_OBSERVED')
        self.assertFalse(uncertain_financial(self.store))
        self.assertEqual([params['type'] for method,path,params in self.x.calls if method=='POST'],
                         ['LIMIT','STOP_MARKET','TAKE_PROFIT_MARKET'])

    def test_initial_stop_read_budget_defers_without_replaying_filled_entry(self):
        from agentrader.bot.execution_runner import validate_before_send
        from agentrader.shared.transport import RequestBudgetExpired

        self.authorize()
        self.x.mutation_sequence=0
        send=self.x.request

        def count_dispatch(method,path,params):
            self.x.mutation_sequence+=1
            return send(method,path,params)

        def guard(exchange,proposals,*args,**kwargs):
            if proposals[0]['params']['type']=='STOP_MARKET':
                raise RequestBudgetExpired('GET')
            return validate_before_send(exchange,proposals,*args,**kwargs)

        with patch.object(self.x,'request',side_effect=count_dispatch), patch('agentrader.bot.execution_runner.validate_before_send',side_effect=guard):
            report=self.open()
        self.assertEqual(report['state'],'MONITOR_BUDGET_DEFERRED')
        self.assertIsNone(self.store.halt_reason())
        self.assertEqual([p['type'] for method,path,p in self.x.calls],['MARKET'])
        sid=report['session_id']
        stop=self.store.active_session(sid)['protections'][0]['params']['clientAlgoId']
        self.assertIn('REQUEST_BUDGET_PRE_DISPATCH',self.store.intent(stop)['response'])
        with patch.object(self.runner,'_recovery_owned',wraps=self.runner._recovery_owned) as repeated_ownership:
            self.assertEqual(self.runner.manage(sid,True)['state'],'MANAGING')
        repeated_ownership.assert_not_called()
        self.assertEqual([p['type'] for method,path,p in self.x.calls],['MARKET','STOP_MARKET','TAKE_PROFIT_MARKET'])
        self.assert_protected_long(sid)

    def test_target_budget_expiry_after_verified_stop_keeps_single_entry_and_stop(self):
        from agentrader.shared.transport import PreDispatchBudgetExpired

        self.authorize()
        self.x.mutation_sequence = 0
        send = self.x.request

        def expire_target(method, path, params):
            self.x.mutation_sequence += 1
            if params['type'] == 'TAKE_PROFIT_MARKET':
                raise PreDispatchBudgetExpired('POST')
            return send(method, path, params)

        with patch.object(self.x, 'request', side_effect=expire_target):
            report = self.open()
        self.assertEqual(report['state'], 'MONITOR_BUDGET_DEFERRED')
        self.assertIsNone(self.store.halt_reason())
        self.assertEqual([p['type'] for method, _, p in self.x.calls], ['MARKET', 'STOP_MARKET'])
        self.assertEqual(self.runner.manage(report['session_id'], True)['state'], 'MANAGING')
        self.assertEqual([p['type'] for method, _, p in self.x.calls],
                         ['MARKET', 'STOP_MARKET', 'TAKE_PROFIT_MARKET'])
        self.assert_protected_long(report['session_id'])

    def test_stop_ack_is_reconciled_after_budget_expires_during_its_verification(self):
        from agentrader.shared.transport import RequestBudgetExpired

        self.authorize()
        original_get = self.x.get

        def expire_after_stop_post(path, params=None):
            if path == '/fapi/v1/openAlgoOrders' and self.x.algos:
                raise RequestBudgetExpired('GET')
            return original_get(path, params)

        with patch.object(self.x, 'get', side_effect=expire_after_stop_post):
            report = self.open()
        self.assertEqual(report['state'], 'MONITOR_BUDGET_DEFERRED')
        self.assertIsNone(self.store.halt_reason())
        self.assertEqual([p['type'] for method, _, p in self.x.calls], ['MARKET', 'STOP_MARKET'])
        self.assertEqual(self.runner.manage(report['session_id'], True)['state'], 'MANAGING')
        self.assertEqual([p['type'] for method, _, p in self.x.calls],
                         ['MARKET', 'STOP_MARKET', 'TAKE_PROFIT_MARKET'])
        self.assert_protected_long(report['session_id'])

    def test_unknown_missing_entry_is_not_retired_as_unsent(self):
        self.authorize();self.x.timeout=True
        with self.assertRaises(ExchangeError):self.open()
        sid=self.store.sessions()[0]['id']
        self.x.orders.clear()
        with self.assertRaises(ExchangeError):self.runner.manage(sid,False)
        self.assertEqual(len(self.store.sessions()),1)
        self.assertIn(self.runner.book.state(sid), ('RESERVED','COMMITTED'))
        self.assertEqual(self.store.intent(self.store.active_session(sid)['entry_id'])['state'], 'UNKNOWN')
        self.assertEqual(len(self.x.calls), 1)

    def limit_plan(self, *, partial=False):
        self.plan['entry'].update(condition='LIMIT',trigger_price='79900')
        self.x.limit_pending=not partial
        self.x.partial=partial
        self.authorize()

    def test_limit_pending_restart_does_not_cancel_or_reenter(self):
        self.limit_plan()
        sid = self.open()['session_id']
        self.assertEqual(len(self.x.calls), 1)
        self.restart()
        self.assertEqual(self.runner.manage(sid,True)['state'],'ENTRY_PENDING')
        self.assertEqual(self.runner.book.state(sid), 'COMMITTED')
        self.assertEqual(self.x.amount, 0)
        self.assertEqual(len(self.x.calls),1)

    def test_halt_cancels_only_pending_single_entry(self):
        from agentrader.bot.halted_entries import cancel_halted_entries
        self.limit_plan()
        sid=self.open()['session_id']
        self.store.halt('halt')
        s=self.store.active_session(sid)
        cancel_halted_entries(self.runner,s)
        self.assertEqual(self.x.orders[s['entry_id']]['status'],'CANCELED')
        self.assertEqual(self.store.halt_reason(),'halt')

    def test_limit_cannot_be_sent_after_first_approval_expires(self):
        self.limit_plan()
        with self.store.db:
            self.store.db.execute('UPDATE plan_versions SET approval_until=?',(time.time()-1,))
        with self.assertRaises(ValueError):
            self.open()
        self.assertEqual(self.x.calls, [])
        self.assertFalse(self.x.orders)

    def test_limit_expiry_cancels_without_opening_position(self):
        self.limit_plan();sid=self.open()['session_id']
        with self.store.db:
            self.store.db.execute('UPDATE plan_versions SET approval_until=?',(time.time()-1,))
        # Initial send approval has expired, but the accepted order belongs to the plan.
        for execute in (False, True):
            self.assertEqual(self.runner.manage(sid,execute)['state'],'ENTRY_PENDING')
        self.assertEqual(len(self.x.calls),1)
        self.assertEqual(self.x.orders[self.store.active_session(sid)['entry_id']]['status'],'NEW')
        with self.store.db:
            self.store.db.execute("UPDATE control SET value=json_set(value,'$[2]',json_extract(value,'$[1]')) WHERE name LIKE 'plan_clock:plan:%'")
        self.assertEqual(self.runner.manage(sid,False)['state'],'ENTRY_CANCEL_REQUIRED')
        self.assertEqual(len(self.x.calls),1)
        self.assertEqual(self.runner.manage(sid,True)['state'],'CLOSED')
        self.assertEqual(self.x.amount,0)
        self.assertEqual(self.x.calls[-1][0],'DELETE')
        self.assertEqual(self.store.db.execute(
            "SELECT value FROM control WHERE name LIKE 'entry_cancel_reason:%'").fetchone()[0], 'DEADLINE')

    def test_limit_partial_fill_cancels_remainder_and_protects(self):
        self.limit_plan(partial=True)
        r=self.open()
        self.assertEqual(r['state'],'MANAGING')
        cap=self.store.db.execute("SELECT json_extract(body, '$.confirmed_filled') FROM single_reservation_caps WHERE reservation_id=?",
                                  (r['session_id'],)).fetchone()
        self.assertEqual(number(cap[0]),abs(self.x.amount))
        self.assertEqual([p.get('type',m) for m,_,p in self.x.calls],
                         ['LIMIT','STOP_MARKET','DELETE','TAKE_PROFIT_MARKET'])
        self.assertEqual(len(self.x.algos),2)

    def _growing_entry(self):
        self.plan['entry'].update(condition='LIMIT',trigger_price='79900',partial_fill='KEEP')
        self.x.partial=True
        self.authorize()
        report=self.open()
        self.assertEqual(report['state'], 'MANAGING', report)
        order=next(iter(self.x.orders.values()))
        self.assertEqual(order['status'], 'PARTIALLY_FILLED')
        self.assertEqual([p.get('type',m) for m,_,p in self.x.calls],
                         ['LIMIT','STOP_MARKET','TAKE_PROFIT_MARKET'])
        self.assertCountEqual([(a['orderType'], a['algoStatus']) for a in self.x.algos.values()],
                              [('STOP_MARKET','NEW'), ('TAKE_PROFIT_MARKET','NEW')])
        self.assertTrue(all(a['closePosition']=='true' for a in self.x.algos.values()))
        self.assertEqual(self.runner.book.state(report['session_id']), 'COMMITTED')
        return report['session_id'],order

    def test_growing_limit_survives_restart_and_two_more_fills(self):
        sid,order=self._growing_entry()
        self.restart()
        delta=number('0.0001')
        self.x.amount+=delta
        self.x.trades.append(dict(orderId=order['orderId'],qty=str(delta),side=order['side']))
        order.update(executedQty=str(self.x.amount),updateTime=order['updateTime']+1)
        report=self.runner.manage(sid,True)
        self.assertEqual(number(report['net_position_amount']),self.x.amount)
        self.assertEqual(order['status'],'PARTIALLY_FILLED')
        self._finish_fill(order)
        report=self.runner.manage(sid,True)
        self.assertEqual(number(report['net_position_amount']),number(order['origQty']))
        self.assertEqual(len(self.x.calls),3)

    def test_growing_short_hedge_keeps_one_buy_stop(self):
        self.plan.update(direction='SHORT',position_mode='hedge',stop='81600',
                         targets=[{'price':'78400','fraction':'1'}])
        self.snap['position_mode']='hedge'
        self.x.short=True
        self.x.hedge=True
        sid,order=self._growing_entry()
        self._finish_fill(order)
        report=self.runner.manage(sid,True)
        self.assertEqual(number(report['net_position_amount']),-number(order['origQty']))
        self.assertEqual(len(self.x.calls),3)
        for algo in self.x.algos.values():
            self.assertEqual((algo['side'],algo['positionSide']),('BUY','SHORT'))

    def test_growing_entry_deadline_withdraws_once_and_retains_stop(self):
        sid,order=self._growing_entry()
        with self.store.db:
            self.store.db.execute("UPDATE control SET value=json_set(value,'$[2]',json_extract(value,'$[1]')) WHERE name LIKE 'plan_clock:plan:%'")
        for _ in range(2):
            self.assertEqual(self.runner.manage(sid,True)['status'],'protected')
        self.assertEqual(order['status'],'CANCELED')
        self.assertEqual([m for m,_,_ in self.x.calls],['POST','POST','POST','DELETE'])

    def test_growing_entry_on_stop_closes_only_filled_amount(self):
        sid,order=self._growing_entry()
        amount=self.x.amount
        self.x.partial=False
        self.x.price='77000'
        self.runner.manage(sid,True)
        self.assertEqual(order['status'],'CANCELED')
        self.assertEqual(self.x.calls[3][0],'DELETE')
        self.assertEqual(number(self.x.calls[4][2]['quantity']),amount)
        self.assertEqual(self.x.amount,0)

    def test_growing_fill_during_trade_read_reconciles_same_order(self):
        sid,order=self._growing_entry()
        read=self.x.get
        def advance(path,params=None):
            if path.endswith('/userTrades') and order['status']=='PARTIALLY_FILLED':
                self._finish_fill(order)
            return read(path,params)
        self.x.get=advance
        report=self.runner.manage(sid,True)
        self.assertEqual(number(report['net_position_amount']),number(order['origQty']))
        self.assertEqual(len(self.x.calls),3)

    def test_growing_entry_invalid_for_immediate_or_cancel(self):
        self.plan['entry'].update(condition='LIMIT',trigger_price='79900',partial_fill='KEEP',
                                  order_options={'time_in_force':'IOC'})
        with self.assertRaisesRegex(ValueError,'Kademeli'):
            self.authorize()
        self.assertFalse(self.x.calls)

    def test_growing_entry_first_target_stops_growth(self):
        self.plan['targets'] = [dict(price='81000',fraction='0.5'),dict(price='84000',fraction='0.5')]
        sid,order=self._growing_entry()
        self.x.price='81500'
        self.x.partial=False
        self.runner.manage(sid,True)
        self.assertEqual(order['status'],'CANCELED')
        self.assertEqual(self.x.calls[3][0],'DELETE')
        self.assertEqual(self.x.calls[4][2]['side'],'SELL')
        self.assertGreater(self.x.amount,0)

    def test_growing_trailing_requires_stable_quantity_before_first_move(self):
        self.plan['management']['trailing'] = dict(activation_price='80800', distance_bps='100', min_step_bps='25')
        sid,order=self._growing_entry()
        self.x.price='80900'
        self.runner.manage(sid,True)
        self.assertEqual(order['status'],'CANCELED')
        self.assertEqual(self.x.calls[3][0],'DELETE')
        self.assertEqual(number(self.x.calls[4][2]['quantity']),self.x.amount)

    def test_growing_stop_entry_withdraws_only_remainder(self):
        sid,order=self._growing_entry()
        amount=self.x.amount
        self.runner.stop(sid,execute=True)
        self.assertEqual(order['status'],'CANCELED')
        self.assertEqual(self.x.amount,amount)
        self.assertEqual(len(self.x.algos),2)
        self.assertEqual(len(self.x.calls),4)

    def test_growing_entry_fills_while_stop_is_being_checked(self):
        self.plan['entry']['partial_fill']='KEEP'
        sid=self._advance_before_stop(False)
        self.assertEqual(self.runner.manage(sid,True)['status'],'protected')
        self.assertFalse(self.store.halt_reason())
        self.assertEqual([p.get('type',m) for m,_,p in self.x.calls],
                         ['LIMIT','STOP_MARKET','TAKE_PROFIT_MARKET'])

    def test_growing_entry_lost_delete_keeps_position_and_does_not_repeat(self):
        sid,order=self._growing_entry()
        self.x.cancel_timeout=True
        with self.store.db:
            self.store.db.execute("UPDATE control SET value=json_set(value,'$[2]',json_extract(value,'$[1]')) WHERE name LIKE 'plan_clock:plan:%'")
        self.runner.manage(sid,True)
        self.runner.manage(sid,True)
        self.assertEqual(order['status'],'CANCELED')
        self.assertGreater(self.x.amount,0)
        self.assertEqual(sum(m=='DELETE' for m,_,_ in self.x.calls),1)

    def _advance_before_stop(self, cross):
        self.limit_plan(partial=True)
        post=self.runner._post
        def advance(s, proposal, **kwargs):
            if proposal['params']['type']=='STOP_MARKET':
                self.x.partial=False
                if cross:
                    self.x.price='77000'
                elif (entry := next(iter(self.x.orders.values())))['status']!='FILLED':
                    self._finish_fill(entry)
            return post(s, proposal, **kwargs)
        self.runner._post=advance
        return self.open()['session_id']

    def test_entry_completes_during_initial_stop_checks(self):
        sid=self._advance_before_stop(False)
        self.assertFalse(any(m=='DELETE' for m,_,_ in self.x.calls))
        self.assertEqual(self.runner.manage(sid,True)['status'],'protected')
        self.assertEqual([a['type'] for a in self.x.algos.values()],['STOP_MARKET','TAKE_PROFIT_MARKET'])

    def test_stop_crosses_during_initial_stop_checks(self):
        sid=self._advance_before_stop(True)
        self.assertEqual(self.x.amount,0)
        self.runner.manage(sid,True)
        self.assertEqual(self.runner.book.state(sid),'RELEASED')

    def test_stop_fills_during_withdrawal_before_late_entry(self):
        self._fast_stop(False)

    def test_lost_stop_reply_then_fill_during_withdrawal(self):
        self._fast_stop(True)

    def _fast_stop(self, lose_reply):
        self.x.algo_timeout = lose_reply
        self.limit_plan(partial=True)
        send=self.x.request
        def dispatch(method,path,params):
            if method=='DELETE' and path.endswith('/order'):
                stop, = self.x.algos.values()
                self.x.partial=False
                self.x.price='77000'
                child=send('POST',path,dict(symbol='BTCUSDT',newClientOrderId='native',
                    type='MARKET',positionSide='BOTH',side='SELL',quantity=str(self.x.amount)))
                stop.update(algoStatus='FINISHED',actualOrderId=str(child['orderId']),updateTime=2)
                raise ExchangeError('lost',delivery_status='UNKNOWN')
            return send(method,path,params)
        self.x.request=dispatch
        sid=self.open()['session_id']
        self.assertEqual(self.x.amount,0)
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')
        self.assertEqual(len(self.x.orders),2)
        self._finish_fill(next(iter(self.x.orders.values())))
        late=self.x.amount
        self.runner.manage(sid,True)
        self.assertEqual(number(self.x.calls[-1][2]['quantity']),late)
        self.assertEqual(self.x.amount,0)
        self.runner.manage(sid,True)
        self.assertEqual(self.runner.book.state(sid),'RELEASED')

    def test_exit_at_cancel_has_stop_and_flat_waits_for_outstanding_sale(self):
        sid,entry,sale=self._overlapping_stop_fill()
        entry.update(status='CANCELED', updateTime=entry['updateTime']+1)
        for _ in range(2):
            self.assertEqual(self.runner.manage(sid,True)['state'],'CLEANUP_REQUIRED')
            self.assertEqual(self.runner.book.state(sid),'COMMITTED')
        self.assertEqual(len(self.withdrawals),2)
        sale.update(status='EXPIRED',updateTime=sale['updateTime']+1)
        self.runner.manage(sid,True)
        self.assertEqual(self.runner.book.state(sid),'RELEASED')
        self.assertEqual(len(self.x.orders),3)

    def test_consumed_stop_rearms_while_all_new_risk_is_reserved(self):
        sid,entry,sale=self._overlapping_stop_fill()
        remaining = number(sale['origQty']) - number(sale['executedQty'])
        entry.update(executedQty=str(number(entry['executedQty'])+remaining),updateTime=entry['updateTime']+1)
        self.x.trades.append(dict(orderId=entry['orderId'], qty=str(remaining),side='BUY'))
        self.x.amount += remaining
        self.x.price='80000'
        self.runner.manage(sid,True)
        self.assertEqual([a['algoStatus'] for a in self.x.algos.values() if a['type']=='STOP_MARKET'],
                         ['FINISHED','NEW'])
        self.assertEqual(len(self.x.orders),3)
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')

    def _overlapping_stop_fill(self):
        self.limit_plan(partial=True)
        send=self.x.request
        deletes=[]
        def dispatch(method,path,params):
            if method=='DELETE' and path.endswith('/order'):
                deletes.append(params)
                self.x.price='77000'
                raise ExchangeError('lost',delivery_status='UNKNOWN')
            return send(method,path,params)
        self.x.request=dispatch
        sid=self.open()['session_id']
        self.runner.manage(sid,True)
        stop,=self.x.algos.values()
        self.assertEqual(stop['algoStatus'],'NEW')
        entry,sale=self.x.orders.values()
        self.x.partial=False
        child=send('POST','/fapi/v1/order',dict(symbol='BTCUSDT',newClientOrderId='native',
            type='MARKET',positionSide='BOTH',side='SELL',quantity=str(self.x.amount)))
        stop.update(algoStatus='FINISHED',actualOrderId=str(child['orderId']),updateTime=2)
        self.withdrawals=deletes
        return sid,entry,sale

    def test_lost_stop_post_and_entry_delete_are_observed_without_replay(self):
        self.x.algo_timeout=True
        sid=self._pending_cancel()
        self.assertEqual(self.runner.manage(sid,True)['status'],'protected')
        self.assertEqual([p.get('type',m) for m,_,p in self.x.calls],
                         ['LIMIT','STOP_MARKET','DELETE','TAKE_PROFIT_MARKET'])

    def test_delayed_protection_cancel_after_exit_releases_only_after_confirmation(self):
        from agentrader.bot.uncertainty import uncertain_financial
        self.authorize()
        sid=self.open()['session_id']
        self.x.price='77000'
        self.runner.manage(sid,True)
        self.assertEqual(self.x.amount,0)
        send=self.x.request
        deletes=[]
        def dispatch(method,path,params):
            if method=='DELETE':
                deletes.append(params['clientAlgoId'])
                raise ExchangeError('lost',delivery_status='UNKNOWN')
            return send(method,path,params)
        self.x.request=dispatch
        for i in range(2):
            for _ in range(2):
                self.assertEqual(self.runner.manage(sid,True)['state'],'CLEANUP_REQUIRED')
            self.assertEqual(len(deletes),i+1)
            self.assertEqual(self.runner.book.state(sid),'COMMITTED')
            self.x.algos[deletes[-1]].update(algoStatus='CANCELED',updateTime=2)
        self.runner.manage(sid,True)
        self.assertFalse(uncertain_financial(self.store))
        self.assertEqual(self.runner.book.state(sid),'RELEASED')

    def test_lost_limit_cancel_never_protects_a_different_broker_order(self):
        self.plan['entry'].update(condition='LIMIT', trigger_price='79900')
        self.x.partial = True
        self.authorize()
        send = self.x.request

        def replace_order(method, path, params):
            result = send(method, path, params)
            if method == 'DELETE':
                self.x.orders[params['origClientOrderId']]['orderId'] += 1
                raise ExchangeError('lost', delivery_status='UNKNOWN')
            return result

        with patch.object(self.x, 'request', side_effect=replace_order), self.assertRaises(ValueError):
            self.open()
        session, = self.store.sessions()
        self.assertEqual(self.runner.book.state(session['id']), 'COMMITTED')
        # Only the stop submitted against the original verified order exists.
        self.assertEqual([p.get('type',m) for m,_,p in self.x.calls], ['LIMIT','STOP_MARKET','DELETE'])
        self.assertEqual(len(self.x.algos),1)

    def _pending_cancel(self, *, crossed=False, lose_exit=False):
        self.plan['entry'].update(condition='LIMIT', trigger_price='80100' if self.x.short else '79900')
        self.x.partial = True
        self.authorize()
        send = self.x.request
        def dispatch(method, path, params):
            if method == 'DELETE' and path.endswith('/order'):
                self.x.calls.append((method, path, params))
                if crossed:
                    self.x.price = '83000' if self.x.short else '77000'
                raise ExchangeError('lost', delivery_status='UNKNOWN')
            if lose_exit and params.get('type')=='MARKET' and len(self.x.orders)==1:
                self.x.timeout = True
            result = send(method, path, params)
            if crossed and params.get('type')=='LIMIT':
                # Already beyond the stop at first observation, before any DELETE.
                self.x.price = '83000' if self.x.short else '77000'
            return result
        self.x.request = dispatch
        sid = self.open()['session_id']
        self.x.partial = False
        return sid

    def _finish_fill(self, order):
        delta = number(order['origQty']) - number(order['executedQty'])
        self.x.amount += delta if order['side']=='BUY' else -delta
        self.x.trades.append(dict(orderId=order['orderId'], qty=str(delta), side=order['side']))
        order.update(status='FILLED', executedQty=order['origQty'], updateTime=order['updateTime']+1)

    def test_last_position_is_historical_and_owner_scoped_after_failed_read(self):
        from agentrader.application.queries import execution_status
        sid = self._pending_cancel()
        before = self.runner.manage(sid, True)
        self.store.runtime_health(sid, before, 100)
        self.store.runtime_health(sid, dict(state='READ_FAILED'), 120)
        monitor = execution_status(self.path, 'local:test', clock=lambda:150)['active_sessions'][0]['monitor']
        self.assertEqual(monitor['last_position'], dict(amount=str(self.x.amount), observed_at=100))
        self.assertNotEqual(monitor['health'], 'FRESH')
        self.assertEqual(execution_status(self.path, 'other')['active_sessions'], [])

    def test_lost_replacement_reply_reconciles_the_same_stop_after_restart(self):
        self.authorize()
        sid = self.open()['session_id']
        old = next(a for a in self.x.algos.values() if a['type']=='STOP_MARKET')
        old.update(algoStatus='EXPIRED', updateTime=old['updateTime']+1)
        self.x.algo_timeout = True
        before = len(self.x.calls)
        try:
            self.runner.manage(sid, True)
        except ExchangeError as error:
            self.assertEqual(error.delivery_status, 'UNKNOWN')
        runner = self.restart()
        # The worker will not call manage while delivery is unresolved.
        from agentrader.bot.uncertainty import uncertain_financial
        self.assertTrue(uncertain_financial(self.store))
        runner.observe_uncertain_entry(runner._session(sid))
        self.assertFalse(uncertain_financial(self.store))
        self.assertEqual(len(self.x.calls), before + 1)
        self.assertEqual(runner.manage(sid, True)['status'], 'protected')
        post, = self.x.calls[before:]
        replacement = post[2]['clientAlgoId']
        self.assertNotEqual(replacement, old['clientAlgoId'])
        self.assertEqual(self.store.intent(replacement)['state'], 'NEW')
        self.assertEqual(self.x.algos[replacement]['algoStatus'], 'NEW')
        self.assertEqual(self.runner.book.state(sid), 'COMMITTED')

    def test_plan_renews_only_terminal_protections_without_changing_exposure(self):
        from agentrader.shared.runtime import monitor_baseline_reconciled
        self.authorize()
        sid = self.open()['session_id']
        amount = self.x.amount
        for kind, state in [('STOP_MARKET', 'CANCELED'), ('TAKE_PROFIT_MARKET', 'EXPIRED'),
                            ('STOP_MARKET', 'FINISHED'), ('TAKE_PROFIT_MARKET', 'FINISHED')]:
            with self.subTest(kind=kind, state=state):
                old, = [a for a in self.x.algos.values() if a['type']==kind and a['algoStatus']=='NEW']
                old.update(algoStatus=state, updateTime=old['updateTime']+1)
                if state == 'FINISHED':
                    cid = 'zero-' + kind
                    child = dict(clientOrderId=cid, orderId=len(self.x.orders)+1, symbol=old['symbol'],
                                 positionSide=old['positionSide'], side='SELL', type='MARKET', status='EXPIRED',
                                 origQty=str(amount), executedQty='0', avgPrice='0', updateTime=old['updateTime'])
                    self.x.orders[cid] = child
                    old['actualOrderId'] = str(child['orderId'])
                before = list(self.x.calls)
                preview = self.runner.manage(sid, False)
                self.assertTrue(monitor_baseline_reconciled(preview, sid))
                self.assertEqual(preview['missing'], [old['clientAlgoId']])
                self.assertEqual(before, self.x.calls)
                runner = SingleRunner(self.service, self.x, self.runner.limits)
                for _ in range(2):
                    self.assertEqual(runner.manage(sid, True)['status'], 'protected')
                post, = self.x.calls[len(before):]
                self.assertEqual(post[:2], ('POST','/fapi/v1/algoOrder'))
                self.assertEqual(post[2]['type'], kind)
                self.assertNotEqual(post[2]['clientAlgoId'], old['clientAlgoId'])
                self.assertEqual(post[2]['triggerPrice'], old['triggerPrice'])
                self.assertEqual(self.x.amount, amount)
                self.assertEqual(self.runner.book.state(sid), 'COMMITTED')

    def test_consumed_stop_replaced_only_after_new_exposure(self):
        self._consumed_protection('STOP_MARKET')

    def test_consumed_target_replaced_only_after_new_exposure(self):
        self._consumed_protection('TAKE_PROFIT_MARKET')

    def _consumed_protection(self, kind):
        sid = self._pending_cancel()
        stop = next(a for a in self.x.algos.values() if a['type']==kind)
        child = self.x.request('POST','/fapi/v1/order',dict(newClientOrderId='child',
            symbol='BTCUSDT',side='SELL',positionSide=stop['positionSide'],type='MARKET',quantity=str(self.x.amount)))
        stop.update(algoStatus='FINISHED', actualOrderId=str(child['orderId']), updateTime=stop['updateTime']+1)
        self.assertEqual(self.runner.manage(sid, True)['state'], 'ENTRY_CANCEL_PENDING')
        self.assertEqual(self.runner.book.state(sid), 'COMMITTED')
        self.assertFalse(any(a['type']==kind and a['algoStatus']=='NEW' for a in self.x.algos.values()))
        self._finish_fill(next(iter(self.x.orders.values())))
        for _ in range(2):
            self.assertEqual(self.runner.manage(sid, True)['status'], 'protected')
        active = [a for a in self.x.algos.values() if a['type']==kind and a['algoStatus']=='NEW']
        self.assertEqual(len(active), 1)
        self.assertNotEqual(stop['clientAlgoId'], active[0]['clientAlgoId'])
        self.assertEqual(stop['triggerPrice'], active[0]['triggerPrice'])

    def test_live_plan_exit_is_not_cancelled_and_replaced_on_every_tick(self):
        self.authorize()
        sid = self.open()['session_id']
        self.x.price = '77000'
        self.x.partial = True
        self.runner.manage(sid, True)
        entry, sale = self.x.orders.values()
        before = list(self.x.calls)
        for _ in range(3):
            self.runner.manage(sid, True)
        self.assertEqual(self.x.calls, before)
        self._finish_fill(sale)
        self.runner.manage(sid, True)
        self.assertEqual(self.runner.book.state(sid), 'RELEASED')

    def test_interrupted_exit_with_live_sale_never_dispatches_again(self):
        sid = self._pending_cancel(crossed=True)
        entry, sale = self.x.orders.values()
        self.store.update(sale['clientOrderId'], 'SUBMITTING')
        writes = list(self.x.calls)
        self.assertEqual(self.runner.manage(sid,True)['state'], 'EXIT_REQUIRED')
        self.assertEqual(self.store.intent(sale['clientOrderId'])['state'], 'SUBMITTING')
        self._finish_fill(sale)
        self.assertEqual(self.runner.manage(sid,True)['state'], 'ENTRY_CANCEL_PENDING')
        self.assertEqual(self.store.intent(sale['clientOrderId'])['state'], 'FILLED')
        self.assertEqual(self.x.calls, writes)

    def test_late_entry_overlaps_pending_sale_and_cancel_then_reprices(self):
        sid = self._pending_cancel(crossed=True)
        self.runner.manage(sid, True)
        entry, sale = self.x.orders.values()
        late = number(entry['origQty']) - number(entry['executedQty'])
        self._finish_fill(entry)
        net = self.x.amount
        report = self.runner.manage(sid, False)
        leg = report['close_status'][0]
        self.assertIsNone(leg['blocker'])
        self.assertEqual(number(leg['next_quantity']), late)
        self.assertEqual(leg['pending_plan_exit'], dict(remaining=str(net-late), outside_order=str(late)))
        self.assertEqual([m for m,_,_ in self.x.calls], ['POST','DELETE','POST'])
        self.assertEqual(self.runner.manage(sid, True)['state'], 'EXIT_SUBMITTED')
        self.assertEqual(number(self.x.calls[-1][2]['quantity']), late)
        self.assertEqual(self.x.amount, net-late)
        self.assertEqual(self.runner.manage(sid, True)['close_status'][0]['next_quantity'], '0')
        self.assertEqual([m for m,_,_ in self.x.calls], ['POST','DELETE','POST','POST'])
        sale.update(status='CANCELED', updateTime=sale['updateTime']+1)
        self.assertEqual(self.runner.manage(sid, True)['state'], 'EXIT_SUBMITTED')
        self.assertEqual(number(self.x.calls[-1][2]['quantity']), net-late)
        self.assertEqual(self.x.amount, 0)

    def test_lost_exit_reply_waits_for_identity_then_only_sells_new_fill(self):
        sid = self._pending_cancel(crossed=True, lose_exit=True)
        entry, sale = self.x.orders.values()
        cid = sale['clientOrderId']
        self.assertEqual(self.store.intent(cid)['state'], 'UNKNOWN')
        self.assertTrue(self.store.halt_reason())
        late = number(entry['origQty']) - number(entry['executedQty'])
        self._finish_fill(entry)
        del self.x.orders[cid]
        self.assertEqual(self.runner.manage(sid, True)['state'], 'EXIT_DELIVERY_PENDING')
        self.assertEqual(len(self.x.calls), 3)
        self.x.orders[cid] = sale
        runner = SingleRunner(self.service, self.x, RiskLimits())
        self.assertEqual(runner.manage(sid, True)['state'], 'EXIT_SUBMITTED')
        self.assertEqual(number(self.x.calls[-1][2]['quantity']), late)
        self.assertEqual(self.store.intent(cid)['state'], 'UNKNOWN')
        self.assertEqual(runner.manage(sid, True)['state'], 'EXIT_REQUIRED')
        self.assertEqual(len(self.x.calls), 4)
        self._finish_fill(sale)
        runner.manage(sid, True)
        self.assertEqual(self.x.amount, 0)
        self.assertEqual(runner.book.state(sid), 'RELEASED')

    def test_flat_waits_for_each_sale_without_replaying_lost_cancels(self):
        sid = self._pending_cancel(crossed=True)
        entry, first = self.x.orders.values()
        self._finish_fill(entry)
        self.x.partial = True
        self.runner.manage(sid, True)
        entry, first, second = self.x.orders.values()
        self.x.partial = False
        self.x.price = '80000'
        self.runner.manage(sid, True)
        stop = next(a for a in self.x.algos.values() if a['type']=='STOP_MARKET')
        self.x.price = '77000'
        child = self.x.request('POST','/fapi/v1/order',dict(symbol='BTCUSDT',newClientOrderId='native',
            type='MARKET',positionSide='BOTH',side='SELL',quantity=str(self.x.amount)))
        stop.update(algoStatus='FINISHED',actualOrderId=str(child['orderId']),updateTime=2)
        for sale in (second,first):
            self.assertEqual(self.runner.manage(sid, True)['state'],'CLEANUP_REQUIRED')
            self.assertEqual(self.runner.book.state(sid),'COMMITTED')
            self.assertCountEqual([p['origClientOrderId'] for m,path,p in self.x.calls
                                   if m=='DELETE' and path.endswith('/order')],
                                  [o['clientOrderId'] for o in (entry, first, second)])
            sale.update(status='EXPIRED',updateTime=sale['updateTime']+1)
        self.runner.manage(sid, True)
        self.assertEqual(self.runner.book.state(sid),'RELEASED')

    def test_two_partial_sales_reserve_sum_until_one_cancels(self):
        sid = self._pending_cancel(crossed=True)
        entry, sale = self.x.orders.values()
        self._finish_fill(entry)
        self.x.partial = True
        self.runner.manage(sid, True)
        second = list(self.x.orders.values())[2]
        self.x.partial = False
        pending = sum(number(o['origQty'])-number(o['executedQty']) for o in (sale,second))
        self.assertEqual(pending, self.x.amount)
        for _ in range(2):
            leg = self.runner.manage(sid, True)['close_status'][0]
            self.assertEqual(number(leg['pending_plan_exit']['remaining']), pending)
            self.assertEqual(leg['blocker'], 'CLOSE_ORDER_PENDING')
        self.assertEqual([m for m,_,_ in self.x.calls], ['POST','DELETE','POST','POST'])
        self._finish_fill(second)
        sale.update(status='CANCELED',updateTime=sale['updateTime']+1)
        self.runner.manage(sid, True)
        self.assertEqual(self.x.amount, 0)
        self.assertEqual([m for m,_,_ in self.x.calls], ['POST','DELETE','POST','POST','POST'])

    def test_short_hedge_buys_only_the_additional_exposure(self):
        self.plan.update(direction='SHORT',position_mode='hedge',stop='81600',targets=[{'price':'78400','fraction':'1'}])
        self.snap['position_mode']='hedge'
        self.x.short=True
        self.x.hedge=True
        sid=self._pending_cancel(crossed=True)
        entry, buy = self.x.orders.values()
        late=number(entry['origQty'])-number(entry['executedQty'])
        self._finish_fill(entry)
        self.assertEqual(self.runner.manage(sid, True)['state'], 'EXIT_SUBMITTED')
        params=self.x.calls[-1][2]
        self.assertEqual((params['side'],params['positionSide'],number(params['quantity'])),('BUY','SHORT',late))
        self.assertNotIn('reduceOnly',params)
        self.assertEqual(-self.x.amount, number(buy['origQty'])-number(buy['executedQty']))
        self._finish_fill(buy)
        self.runner.manage(sid,True)
        self.assertEqual(self.runner.book.state(sid),'RELEASED')

    def test_conflicting_sale_listing_cannot_create_capacity(self):
        sid = self._pending_cancel(crossed=True)
        entry, sale = self.x.orders.values()
        self._finish_fill(entry)
        read = self.x.get
        def stale(path, params=None):
            rows = read(path,params)
            if path.endswith('/openOrders'):
                rows[0]['executedQty']=sale['origQty']
            return rows
        with patch.object(self.x,'get',side_effect=stale), self.assertRaises(ValueError):
            self.runner.manage(sid, True)
        self.assertEqual(len(self.x.calls), 3)
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')

    def test_new_open_order_at_dispatch_invalidates_reduction(self):
        sid = self._pending_cancel(crossed=True)
        self._finish_fill(next(iter(self.x.orders.values())))
        before = self.runner._post
        def race(*args, **kwargs):
            sale = list(self.x.orders.values())[1]
            self.x.orders['foreign'] = dict(sale,clientOrderId='foreign',orderId=501)
            return before(*args, **kwargs)
        with patch.object(self.runner, '_post', side_effect=race), self.assertRaises(ValueError):
            self.runner.manage(sid, True)
        self.assertEqual([m for m,_,_ in self.x.calls], ['POST','DELETE','POST'])
        self.assertEqual(self.runner.book.state(sid), 'COMMITTED')

    def test_price_recovery_discards_unsent_exit_without_halting(self):
        sid = self._pending_cancel(crossed=True)
        entry, sale = self.x.orders.values()
        self._finish_fill(entry)
        before = self.runner._post
        def race(*args, **kwargs):
            self.x.price = '80000'
            return before(*args, **kwargs)
        with patch.object(self.runner, '_post', side_effect=race):
            report = self.runner.manage(sid, True)
        self.assertFalse(report['executed'])
        self.assertFalse(self.store.halt_reason())
        self.assertEqual(len(self.runner._session(sid)['exits']),1)
        self.assertEqual(len(self.x.orders),2)
        self.assertEqual(self.runner.manage(sid, True)['status'],'protected')
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')

    def test_pending_exit_changed_before_send_blocks_new_sale(self):
        sid = self._pending_cancel(crossed=True)
        entry, sale = self.x.orders.values()
        self._finish_fill(entry)
        before = self.runner._post
        def race(*args, **kwargs):
            self._finish_fill(sale)
            return before(*args, **kwargs)
        with patch.object(self.runner, '_post', side_effect=race):
            report = self.runner.manage(sid, True)
        self.assertEqual([m for m,_,_ in self.x.calls], ['POST','DELETE','POST'])
        self.assertEqual(self.runner.book.state(sid), 'COMMITTED')
        self.assertFalse(self.store.halt_reason())
        self.assertFalse(report['executed'])
        self.assertEqual(len(self.runner._session(sid)['exits']),1)
        remaining = self.x.amount
        runner = SingleRunner(self.service, self.x, RiskLimits())
        self.assertEqual(runner.manage(sid, True)['state'],'EXIT_SUBMITTED')
        self.assertEqual(number(self.x.calls[-1][2]['quantity']),remaining)
        self.assertEqual(self.x.amount,0)
        runner.manage(sid, True)
        self.assertEqual(runner.book.state(sid),'RELEASED')

    def test_crossed_partial_exit_and_lost_entry_cancel(self):
        sid = self._pending_cancel(crossed=True)
        for _ in range(3):
            self.assertEqual(self.runner.manage(sid, True)['state'], 'EXIT_REQUIRED')
        entry, sale = self.x.orders.values()
        self.assertEqual([m for m,_,_ in self.x.calls], ['POST','DELETE','POST'])
        self.assertEqual(sale['origQty'], entry['executedQty'])
        self._finish_fill(sale)
        self.assertEqual(self.runner.manage(sid, True)['state'], 'ENTRY_CANCEL_PENDING')
        self.assertEqual(self.runner.book.state(sid), 'COMMITTED')
        self._finish_fill(entry)
        remaining = self.x.amount
        self.assertEqual(self.runner.manage(sid, True)['state'], 'EXIT_SUBMITTED')
        self.assertEqual(number(self.x.calls[-1][2]['quantity']), remaining)
        self.assertEqual(self.x.amount, 0)
        self.runner.manage(sid, True)
        self.assertEqual(self.runner.book.state(sid), 'RELEASED')
        self.assertEqual([m for m,_,_ in self.x.calls], ['POST','DELETE','POST','POST'])

    def test_unconfirmed_limit_cancel_protects_late_fill_without_resending(self):
        from agentrader.bot.uncertainty import uncertain_financial
        self.plan['entry'].update(condition='LIMIT', trigger_price='79900')
        self.x.partial = True
        self.authorize()
        send = self.x.request
        def lose_delete(method, path, params):
            if method == 'DELETE':
                self.x.calls.append((method, path, params))
                raise ExchangeError('lost', delivery_status='UNKNOWN')
            return send(method, path, params)

        with patch.object(self.x, 'request', side_effect=lose_delete):
            sid = self.open()['session_id']
        self.assertTrue(uncertain_financial(self.store))
        self.assertEqual(self.runner.book.state(sid), 'COMMITTED')
        self.assertEqual([a['algoStatus'] for a in self.x.algos.values() if a['type']=='STOP_MARKET'], ['NEW'])
        writes = list(self.x.calls)
        self.runner.manage(sid, True)
        order = next(iter(self.x.orders.values()))
        self.runner._cancel('/fapi/v1/order', {'symbol': order['symbol'], 'orderId': order['orderId']},
                            session=self.store.active_session(sid))
        self.assertEqual(self.x.calls, writes)
        more = number(order['origQty']) - number(order['executedQty'])
        self.x.amount += more
        self.x.trades.append(dict(orderId=order['orderId'], qty=str(more), side='BUY'))
        order.update(status='FILLED', executedQty=order['origQty'], updateTime=order['updateTime']+1)
        self.assertEqual(self.runner.manage(sid, True)['status'], 'protected')
        self.assertFalse(uncertain_financial(self.store))
        self.assertEqual(self.x.calls, writes)

    def test_partial_limit_is_protected_during_unsent_withdrawal(self):
        self.plan['entry'].update(condition='LIMIT', trigger_price='79900')
        self.x.partial = True
        self.authorize()
        send = self.x.request

        def defer_delete(method, path, params):
            if method == 'DELETE':
                raise ExchangeError('cancel unavailable before dispatch', delivery_status='NOT_SENT')
            return send(method, path, params)

        with patch.object(self.x, 'request', side_effect=defer_delete):
            self.open()
        session, = self.store.sessions()
        entry = self.x.orders[session['entry_id']]
        self.assertEqual(entry['status'], 'PARTIALLY_FILLED')
        self.assertEqual(self.runner.book.state(session['id']), 'COMMITTED')
        stops = [a for a in self.x.algos.values() if a['type'] == 'STOP_MARKET']
        self.assertEqual([a['algoStatus'] for a in stops], ['NEW'])
        self.runner.manage(session['id'], True)
        self.assertEqual(entry['status'], 'CANCELED')
        self.assertEqual(len(self.x.orders), 1)
        self.assertEqual(len(self.x.algos), 2)

    def test_limit_stop_crossing_cancels_pending_buy(self):
        self.limit_plan();sid=self.open()['session_id']
        self.x.price='78000'
        self.assertEqual(self.runner.manage(sid,True)['state'],'CLOSED')
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST']),1)

    def staged_plan(self, short=False):
        self.plan['targets']=[{'price':'81000','fraction':'.5'}, {'price':'82000','fraction':'.5'}]
        if short:
            self.plan.update(direction='SHORT',stop='81600',targets=[{'price':'79000','fraction':'.5'}, {'price':'78000','fraction':'.5'}])
            self.x.short=True
        self.authorize()

    def test_staged_long_exit_leaves_residual_and_keeps_final_target(self):
        self.staged_plan();sid=self.open()['session_id']
        self.x.price='81000'
        self.assertEqual(self.runner.manage(sid,True)['state'],'TARGET_EXIT_SUBMITTED')
        self.assertGreater(self.x.amount,0)
        self.assertEqual(self.x.calls[-1][2]['quantity'],'0.0003')
        self.assertEqual(self.runner.manage(sid,True)['state'],'MANAGING')
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/order']),2)
        targets=[a for a in self.x.algos.values() if a['type']=='TAKE_PROFIT_MARKET']
        self.assertEqual(targets[0]['triggerPrice'],'82000')

    def test_staged_short_exit_buys_only_the_target_share(self):
        self.staged_plan(short=True);sid=self.open()['session_id']
        self.x.price='79000'
        self.assertEqual(self.runner.manage(sid,True)['stage'],1)
        self.assertEqual(self.x.calls[-1][2]['side'],'BUY')
        self.assertLess(self.x.amount,0)

    def test_staged_partial_exit_waits_for_terminal_before_residual_retry(self):
        self.staged_plan();sid=self.open()['session_id']
        self.x.price='81000';self.x.partial=True
        self.runner.manage(sid,True)
        self.x.partial=False
        entry, sale = self.x.orders.values()
        writes = list(self.x.calls)
        report = self.runner.manage(sid,True)
        self.assertEqual(self.x.calls, writes)
        self.assertEqual(report['close_status'][0]['pending_plan_exit']['remaining'],'0.0002')
        sale.update(status='EXPIRED',updateTime=sale['updateTime']+1)
        self.runner.manage(sid,True)
        self.assertEqual(len(self.x.calls),len(writes)+1)
        self.assertEqual(self.x.calls[-1][2]['quantity'],'0.0002')

    def test_lost_stage_response_is_counted_without_duplicate_exit(self):
        self.staged_plan();sid=self.open()['session_id']
        self.x.price='81000';self.x.timeout=True
        with self.assertRaises(ExchangeError):self.runner.manage(sid,True)
        count=len(self.x.calls)
        self.assertEqual(self.runner.manage(sid,True)['state'],'MANAGING')
        self.assertEqual(len(self.x.calls),count)

    def break_even_plan(self, short=False):
        self.plan['management']['break_even_after_target']=1
        self.staged_plan(short=short)
        sid=self.open()['session_id']
        self.x.price='79000' if short else '81000'
        self.runner.manage(sid,True)
        return sid

    def test_break_even_verifies_new_quantity_stop_before_canceling_old(self):
        sid=self.break_even_plan()
        self.assertEqual(self.runner.manage(sid,True)['state'],'STOP_MOVED')
        old=self.store.sessions()[0]['protections'][0]['params']['clientAlgoId']
        self.assertEqual(self.x.algos[old]['algoStatus'],'CANCELED')
        new=self.x.calls[-2]
        self.assertEqual(new[0],'POST')
        self.assertEqual(new[2]['triggerPrice'],'80000')
        self.assertEqual(new[2]['quantity'],'0.0004')
        self.assertEqual(new[2]['reduceOnly'],'true')
        before=len(self.x.calls)
        self.assertEqual(self.runner.manage(sid,True)['state'],'MANAGING')
        self.assertEqual(len(self.x.calls),before)

    def test_lost_break_even_response_keeps_old_stop_until_read_verified(self):
        sid=self.break_even_plan();self.x.algo_timeout=True
        old=self.store.sessions()[0]['protections'][0]['params']['clientAlgoId']
        with self.assertRaises(ExchangeError):self.runner.manage(sid,True)
        self.assertEqual(self.x.algos[old]['algoStatus'],'NEW')
        posts=len([c for c in self.x.calls if c[0]=='POST' and c[2].get('quantity')=='0.0004'])
        self.assertEqual(self.runner.manage(sid,True)['state'],'STOP_MOVED')
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST' and c[2].get('quantity')=='0.0004']),posts)

    def test_short_break_even_stop_has_buy_direction(self):
        sid=self.break_even_plan(short=True)
        self.runner.manage(sid,True)
        new=self.x.calls[-2][2]
        self.assertEqual(new['side'],'BUY')
        self.assertEqual(new['triggerPrice'],'80000')

    def test_break_even_crossing_closes_using_effective_stop(self):
        sid=self.break_even_plan();self.runner.manage(sid,True)
        self.x.price='79900'
        self.assertEqual(self.runner.manage(sid,True)['state'],'EXIT_SUBMITTED')
        self.assertEqual(self.x.amount,0)
        self.assertEqual(self.runner.manage(sid,True)['state'],'CLOSED')

    def test_break_even_old_stop_cancel_timeout_does_not_repeat_delete(self):
        sid=self.break_even_plan();self.x.cancel_timeout=True
        with self.assertRaises(ExchangeError):self.runner.manage(sid,True)
        deletes=len([c for c in self.x.calls if c[0]=='DELETE'])
        self.assertEqual(self.runner.manage(sid,True)['state'],'STOP_MOVED')
        self.assertEqual(len([c for c in self.x.calls if c[0]=='DELETE']),deletes)

    def test_unverified_replacement_stop_does_not_retire_existing_stop(self):
        sid=self.break_even_plan()
        original_get=self.x.get
        old=self.store.sessions()[0]['protections'][0]['params']['clientAlgoId']
        def get(path, params=None):
            result=original_get(path,params)
            if path.endswith('algoOrder') and result.get('reduceOnly')=='true':
                result['quantity']='0'
            return result
        with patch.object(self.x,'get',side_effect=get):
            with self.assertRaises(ValueError):self.runner.manage(sid,True)
        self.assertEqual(self.x.algos[old]['algoStatus'],'NEW')
        self.assertFalse(any(c[0]=='DELETE' for c in self.x.calls))

    def test_unknown_conditional_cleanup_status_is_not_closed_proof(self):
        self.authorize();sid=self.open()['session_id']
        self.x.price='78000';self.runner.manage(sid,True)
        original_get=self.x.get
        def get(path,params=None):
            result=original_get(path,params)
            if path.endswith('algoOrder'):result['algoStatus']='TRIGGERING'
            return result
        with patch.object(self.x,'get',side_effect=get):
            with self.assertRaises(ValueError):self.runner.manage(sid,True)
        self.assertEqual(len(self.store.sessions()),1)

    def test_hedge_break_even_has_position_side_without_reduce_only(self):
        self.plan['position_mode']='hedge';self.snap['position_mode']='hedge';self.x.hedge=True
        sid=self.break_even_plan(short=True)
        self.runner.manage(sid,True)
        new=self.x.calls[-2][2]
        self.assertEqual(new['positionSide'],'SHORT')
        self.assertNotIn('reduceOnly',new)

    def test_later_target_resizes_break_even_stop_before_retiring_previous(self):
        self.plan['targets']=[{'price':'81000','fraction':'.3'}, {'price':'82000','fraction':'.3'}, {'price':'83000','fraction':'.4'}]
        self.plan['management']['break_even_after_target']=1
        self.authorize();sid=self.open()['session_id']
        self.x.price='81000';self.runner.manage(sid,True);self.runner.manage(sid,True)
        self.x.price='82000'
        self.assertEqual(self.runner.manage(sid,True)['state'],'TARGET_EXIT_SUBMITTED')
        self.assertEqual(self.runner.manage(sid,True)['state'],'STOP_MOVED')
        transitions=self.store.sessions()[0]['stop_transitions']
        self.assertEqual(len(transitions),2)
        self.assertEqual(transitions[-1]['proposal']['params']['quantity'],'0.0003')
        old=transitions[0]['proposal']['params']['clientAlgoId']
        self.assertEqual(self.x.algos[old]['algoStatus'],'CANCELED')
