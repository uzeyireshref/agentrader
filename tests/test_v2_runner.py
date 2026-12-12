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
from agentrader.bot.risk import RiskLimits, number
from agentrader.shared.state import StateStore
from agentrader.bot.v2_runner import V2Runner
from helpers.atomic_opening import assert_atomic_opening
from test_plan_v2 import plan_v2
from test_v2_preflight import snapshot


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
            if params['clientAlgoId'] not in self.algos:
                raise ExchangeError('missing', -2013)
            return copy.deepcopy(self.algos[params['clientAlgoId']])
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
        self.runner=V2Runner(self.service,self.x,RiskLimits())
        self.snap=snapshot()
        self.snap.update(observed_at=time.time(),finished_at=time.time(),now_ms=int(time.time()*1000))
        self.mock=patch('agentrader.bot.v2_runner.collect_flat_snapshot',side_effect=lambda *a:copy.deepcopy(self.snap))
        self.mock.start()

    def tearDown(self):
        self.mock.stop()
        self.store.close()
        self.temp.cleanup()

    def authorize(self):
        created=self.service.create(self.plan,'local:test')
        self.service.authorize(self.plan['plan_id'],1,created['authorization_token'],'approve','local:test')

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
        restarted = V2Runner(self.service, self.x, self.runner.limits)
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
        self.assertNotEqual(self.store.db.execute('SELECT state FROM risk_reservations').fetchone()[0], 'RELEASED')

    def test_preview_does_not_claim_or_send(self):
        self.authorize()
        self.assertEqual(self.open(False)['state'],'READY')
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

    def test_stale_send_reference_blocks_first_post_after_valid_preflight(self):
        original_get=self.x.get
        def get(path,params=None):
            result=original_get(path,params)
            if path=='/fapi/v1/premiumIndex':result['time']-=20000
            return result
        self.x.get=get
        self.authorize()
        with self.assertRaisesRegex(ValueError,'eskidi'):self.open()
        self.assertEqual(self.x.calls,[])

    def test_send_guard_read_failure_is_proven_unsent_not_unknown_delivery(self):
        import json
        original_get=self.x.get
        def get(path,params=None):
            if path=='/fapi/v1/exchangeInfo':raise ExchangeError('read timeout',delivery_status='READ_FAILED')
            return original_get(path,params)
        self.x.get=get
        self.authorize()
        with self.assertRaises(ExchangeError):self.open()
        intent=self.store.intent(self.store.sessions()[0]['entry_id'])
        self.assertEqual(intent['state'],'REJECTED')
        self.assertEqual(json.loads(intent['response']),
                         {'code': None, 'delivery_status': 'NOT_SENT', 'reason': 'ENTRY_PREFLIGHT_READ_FAILED'})
        self.assertIsNone(self.store.halt_reason())
        sid=self.store.sessions()[0]['id']
        self.assertEqual(self.service.show(self.plan['plan_id'],1)['state'],'NEEDS_REVIEW')
        self.x.get=original_get
        self.assertEqual(self.runner.manage(sid,False)['state'],'CLOSED')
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

    def test_authorized_long_protects_and_restart_never_reenters(self):
        self.authorize()
        result=self.open()
        self.assertEqual(result['state'],'MANAGING')
        self.assertEqual(result['protections_verified'],2)
        self.assertEqual(len(self.x.calls),3)
        sid=result['session_id']
        self.store.close();self.store=StateStore(self.path)
        self.service=PlanService(self.store,'local:test')
        self.runner=V2Runner(self.service,self.x,RiskLimits())
        self.assertEqual(self.runner.manage(sid,True)['state'],'MANAGING')
        self.assertEqual(len(self.x.calls),3)
        with self.assertRaises(ValueError):self.open()

    def test_short_hedge_uses_correct_entry_and_protection_sides(self):
        self.plan.update(direction='SHORT',position_mode='hedge',stop='81600',targets=[{'price':'78400','fraction':'1'}])
        self.snap['position_mode']='hedge'
        self.x.short=True;self.x.hedge=True
        self.authorize();self.open()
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

    def test_result_preference_survives_lost_reply_and_restart_without_reposting(self):
        import json
        self.plan['entry']['order_response_type']='RESULT'
        self.authorize();self.x.timeout=True
        with self.assertRaises(ExchangeError):self.open()
        sid=self.store.sessions()[0]['id']
        self.store.close();self.store=StateStore(self.path)
        self.service=PlanService(self.store,'local:test')
        self.runner=V2Runner(self.service,self.x,RiskLimits())
        self.assertEqual(self.runner.manage(sid,True)['state'],'MANAGING')
        entries=[c for c in self.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/order']
        self.assertEqual(len(entries),1)
        params=entries[0][2]
        self.assertEqual(params['newOrderRespType'],'RESULT')
        self.assertEqual(json.loads(self.store.intent(params['newClientOrderId'])['params'])['newOrderRespType'],'RESULT')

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

    def test_foreign_trade_prevents_automatic_management(self):
        self.authorize();result=self.open()
        self.x.trades.append({'orderId':999,'qty':'.001','side':'BUY'})
        before=len(self.x.calls)
        with self.assertRaises(ValueError):self.runner.manage(result['session_id'],True)
        self.assertEqual(len(self.x.calls),before)

    def test_crossed_stop_closes_reduce_only_then_cleans_protections(self):
        self.authorize();result=self.open();sid=result['session_id']
        self.x.price='78000'
        self.assertEqual(self.runner.manage(sid,True)['state'],'EXIT_SUBMITTED')
        self.assertEqual(self.x.calls[-1][2]['reduceOnly'],'true')
        self.assertEqual(self.runner.manage(sid,True)['state'],'CLOSED')
        self.assertEqual(self.store.sessions(),[])
        self.assertEqual(self.x.amount,0)
        self.assertTrue(all(a['algoStatus']=='CANCELED' for a in self.x.algos.values()))

    def test_read_only_manage_never_submits_missing_protection(self):
        self.authorize();self.x.timeout=True
        with self.assertRaises(ExchangeError):self.open()
        sid=self.store.sessions()[0]['id'];before=len(self.x.calls)
        self.assertEqual(self.runner.manage(sid,False)['state'],'PROTECTION_REQUIRED')
        self.assertEqual(len(self.x.calls),before)

    def test_wrong_key_cannot_resume_session(self):
        self.authorize();result=self.open()
        self.x.config=Config('another-key','secret')
        runner=V2Runner(self.service,self.x,RiskLimits())
        with self.assertRaises(ValueError):runner.manage(result['session_id'],True)

    def test_unapproved_and_unsupported_scope_never_submit(self):
        self.service.create(self.plan,'local:test')
        with self.assertRaises(ValueError):self.open()
        self.assertEqual(self.x.calls,[])

    def test_price_or_budget_change_after_claim_blocks_entry(self):
        self.authorize()
        changed=copy.deepcopy(self.snap);changed['mark']['markPrice']='81000'
        with patch('agentrader.bot.v2_runner.collect_flat_snapshot',side_effect=[self.snap,changed]):
            with self.assertRaises(ValueError):self.open()
        self.assertEqual(self.x.calls,[])

    def test_partial_close_is_canceled_before_residual_close(self):
        self.authorize();sid=self.open()['session_id']
        self.x.price='78000';self.x.partial=True
        self.runner.manage(sid,True)
        self.x.partial=False
        self.runner.manage(sid,True)
        self.assertEqual(self.x.calls[-2][0],'DELETE')
        self.assertEqual(self.x.calls[-1][2]['reduceOnly'],'true')
        self.assertEqual(self.x.amount,0)
        self.assertEqual(self.runner.manage(sid,True)['state'],'CLOSED')

    def test_revocation_after_claim_blocks_post(self):
        self.authorize()
        def revoke(*args):
            if self.store.sessions():
                self.service.cancel(self.plan['plan_id'],1,'local:test')
            return copy.deepcopy(self.snap)
        with patch('agentrader.bot.v2_runner.collect_flat_snapshot',side_effect=revoke):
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
        with patch('agentrader.bot.v2_runner.collect_flat_snapshot',side_effect=[self.snap,changed]):
            with self.assertRaises(ValueError):self.open()
        sid=self.store.sessions()[0]['id']
        self.assertEqual(self.runner.manage(sid,False)['state'],'CLOSED')
        self.assertEqual(self.x.calls,[])

    def test_lost_cancel_response_is_reconciled_without_second_delete(self):
        self.authorize();self.x.partial=True;self.x.cancel_timeout=True
        with self.assertRaises(ExchangeError):self.open()
        sid=self.store.sessions()[0]['id']
        self.assertEqual(self.runner.manage(sid,True)['state'],'MANAGING')
        self.assertEqual(len([c for c in self.x.calls if c[0]=='DELETE']),1)

    def test_limit_fill_racing_cancel_protects_and_reconciles_terminal_entry(self):
        from agentrader.bot.uncertainty import uncertain_financial

        self.limit_plan()
        self.x.limit_pending=False
        self.x.partial=True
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
        from agentrader.bot.v2_runner import validate_before_send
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

        with patch.object(self.x,'request',side_effect=count_dispatch), patch('agentrader.bot.v2_runner.validate_before_send',side_effect=guard):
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

    def test_unknown_missing_entry_is_not_retired_as_unsent(self):
        self.authorize();self.x.timeout=True
        with self.assertRaises(ExchangeError):self.open()
        sid=self.store.sessions()[0]['id']
        self.x.orders.clear()
        with self.assertRaises(ExchangeError):self.runner.manage(sid,False)
        self.assertEqual(len(self.store.sessions()),1)

    def limit_plan(self):
        self.plan['entry'].update(condition='LIMIT',trigger_price='79900')
        self.x.limit_pending=True
        self.authorize()

    def test_limit_pending_restart_does_not_cancel_or_reenter(self):
        self.limit_plan();sid=self.open()['session_id']
        self.assertEqual(len(self.x.calls),1)
        self.assertEqual(self.runner.manage(sid,True)['state'],'ENTRY_PENDING')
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
        self.plan['entry'].update(condition='LIMIT',trigger_price='79900')
        self.x.partial=True
        self.authorize();r=self.open()
        self.assertEqual(r['state'],'MANAGING')
        self.assertEqual(self.x.calls[1][0],'DELETE')
        self.assertEqual(len(self.x.algos),2)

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

    def test_staged_partial_exit_cancels_before_residual_retry(self):
        self.staged_plan();sid=self.open()['session_id']
        self.x.price='81000';self.x.partial=True
        self.runner.manage(sid,True)
        self.x.partial=False
        self.runner.manage(sid,True)
        self.assertEqual(self.x.calls[-2][0],'DELETE')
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
