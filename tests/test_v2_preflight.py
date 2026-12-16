import copy
import unittest
from decimal import Decimal

from agentrader.bot.risk import RiskLimits
from agentrader.bot.preflight_errors import PreflightRejection
from agentrader.bot.v2_preflight import collateral_usdt, collect_flat_snapshot, joint_step, prepare_single
from test_orders import SYMBOL
from test_plan_v2 import plan_v2


def snapshot():
    return {'symbol_info': copy.deepcopy(SYMBOL), 'mark': {'symbol':'BTCUSDT','markPrice':'80000','time':1000000},
            'settings': {'symbol':'BTCUSDT','leverage':20,'marginType':'CROSSED'},
            'position_mode':'one-way','multi_assets':True,'collateral':'5000','daily_loss':'0',
            'brackets':[{'notionalFloor':0,'notionalCap':10000,'initialLeverage':50,'maintMarginRatio':'.004','cum':'0'}],
            'observed_at':1000,'finished_at':1001,'now_ms':1001000,'flat_verified':True}


class SnapshotExchange:
    offset_ms = 0

    def __init__(self):
        self.data = {
            '/fapi/v1/accountConfig':{'canTrade':True,'dualSidePosition':False,'multiAssetsMargin':True},
            '/fapi/v1/positionSide/dual':{'dualSidePosition':False},
            '/fapi/v3/account':{'availableBalance':'10000','assets':[{'asset':'USDT','availableBalance':'5000','walletBalance':'5000','unrealizedProfit':'0','initialMargin':'0','marginAvailable':True}], 'positions':[]},
            '/fapi/v3/positionRisk':[], '/fapi/v1/openOrders':[], '/fapi/v1/openAlgoOrders':[],
            '/fapi/v1/symbolConfig':[snapshot()['settings']],
            '/fapi/v1/leverageBracket':[{'symbol':'BTCUSDT','brackets':snapshot()['brackets']}],
            '/fapi/v1/exchangeInfo':{'symbols':[SYMBOL]}, '/fapi/v1/income':[],
            '/fapi/v1/assetIndex':{'symbol':'USDTUSD','index':'1','askRate':'1.01','time':1000000},
            '/fapi/v1/premiumIndex':snapshot()['mark']}
        self.calls = []

    def sync_time(self): pass

    def get(self, path, params=None):
        self.calls.append((path, params))
        if path == '/fapi/v1/income':
            return [dict(row, time=params['endTime'], tranId=i+1)
                    if 'income' in row else row for i,row in enumerate(self.data[path])]
        return copy.deepcopy(self.data[path])


class V2PreflightTests(unittest.TestCase):
    def test_entry_history_depends_on_daily_cap(self):
        x = SnapshotExchange()
        del x.data['/fapi/v1/income']
        def collect(limits):
            return collect_flat_snapshot(x, 'BTCUSDT', limits, clock=lambda:1001, decision_only=True)
        result = collect(RiskLimits())
        self.assertIsNone(result['daily_loss'])
        self.assertNotIn('/fapi/v1/income', [path for path, _ in x.calls])
        self.assertEqual(prepare_single(self.plan, result, RiskLimits(), now=1001)['state'], 'READY')
        capped = RiskLimits(max_daily_loss=Decimal('10'))
        with self.assertRaises(ValueError):
            prepare_single(self.plan, result, capped, now=1001)
        with self.assertRaises(KeyError):
            collect(capped)
        x.data['/fapi/v1/income'] = [dict(asset='USDT', incomeType='COMMISSION', income='-12')]
        self.assertEqual(collect(capped)['daily_loss'], '12')

    def test_entry_requires_explicit_boolean_mode(self):
        x = SnapshotExchange()
        config = x.data['/fapi/v1/accountConfig']
        del config['dualSidePosition']
        for row in (config, dict(config, dualSidePosition=0)):
            x.data['/fapi/v1/accountConfig'] = row
            with self.assertRaises(PreflightRejection) as caught:
                collect_flat_snapshot(x, 'BTCUSDT', RiskLimits(), clock=lambda:1001, decision_only=True)
            self.assertEqual(caught.exception.reason, 'ACCOUNT_MODE_UNVERIFIED')

    def test_resting_limit_distance_is_not_market_slippage(self):
        entry = self.plan['entry']
        entry.update(condition='LIMIT', trigger_price='79000', reference_price='79000')
        for tif in ('GTC', 'GTD', 'GTX'):
            entry['order_options'] = {'time_in_force':tif}
            if tif == 'GTD':
                entry['order_options']['good_till_date'] = 1800000
            entry.pop('resting_price', None)
            with self.assertRaisesRegex(ValueError, 'tolerans'):
                self.prepare()
            entry['resting_price'] = True
            self.assertEqual(self.prepare()['entry']['params']['timeInForce'], tif)
        entry['reference_price'] = '80000'
        with self.assertRaisesRegex(ValueError, 'tolerans'):
            self.prepare()
        entry['reference_price'] = '79000'
        self.snap['mark']['markPrice']='78500'
        with self.assertRaisesRegex(ValueError, 'tolerans'):
            self.prepare()
        self.plan.update(direction='SHORT',stop='82000',targets=[{'price':'78000','fraction':'1'}])
        entry.update(trigger_price='81000', reference_price='81000')
        self.snap['mark']['markPrice']='80000'
        self.assertEqual(self.prepare()['entry']['params']['side'], 'SELL')
        self.snap['mark']['markPrice']='82100'
        with self.assertRaisesRegex(ValueError, 'stop'):
            self.prepare()
    def test_stopless_single_requires_isolated_margin_and_verified_auto_add_off(self):
        from agentrader.bot.preflight_errors import PreflightRejection
        plan = plan_v2()
        plan.update(stop=None, targets=[])
        snap = snapshot()
        with self.assertRaisesRegex(ValueError, 'Cross'):
            prepare_single(plan, snap, RiskLimits(), now=1001)
        plan['execution']['margin_mode'] = 'ISOLATED'
        snap['settings']['marginType'] = 'ISOLATED'
        for bad in (None, True, 'true', 0):
            snap['settings']['isAutoAddMargin'] = bad
            with self.assertRaises(PreflightRejection) as exc:
                prepare_single(plan, snap, RiskLimits(), now=1001)
            self.assertEqual(exc.exception.reason, 'ISOLATED_AUTO_MARGIN_UNVERIFIED')
        snap['settings']['isAutoAddMargin'] = 'false'
        ready = prepare_single(plan, snap, RiskLimits(), now=1001)
        self.assertEqual(ready['protections'], [])
        self.assertEqual(ready['targets'], [])
        self.assertFalse(ready['execution_authorized'])
        self.assertGreater(Decimal(ready['risk']['risk_with_fee_reserve']),
                           Decimal(ready['risk']['initial_margin']))
        plan['sizing']['kind'] = 'MAX_LOSS'
        with self.assertRaisesRegex(ValueError, 'Azami kayıp'):
            prepare_single(plan, snap, RiskLimits(), now=1001)

    def test_occupied_target_has_specific_rejection_before_ownership(self):
        from unittest.mock import Mock
        x=SnapshotExchange();x.data['/fapi/v3/positionRisk']=[dict(symbol='BTCUSDT',positionAmt='.0013')]
        ownership=Mock()
        for proof in (None, ownership):
            with self.assertRaises(PreflightRejection) as caught:
                collect_flat_snapshot(x,'BTCUSDT',RiskLimits(),ownership=proof)
            self.assertEqual(caught.exception.reason,'TARGET_SYMBOL_OCCUPIED')
        ownership.verify.assert_not_called()

    def test_parallel_readers_share_tls_and_governor_but_not_openers(self):
        import threading
        from types import SimpleNamespace
        from unittest.mock import patch
        from agentrader.shared.exchange import DemoExchange
        from agentrader.bot.v2_preflight import read_results
        from agentrader.shared.errors import ExchangeError
        exchange=DemoExchange(SimpleNamespace());exchange.offset_ms=123
        guard=threading.Lock();release=threading.Event();counts={'active':0,'maximum':0};readers=[]
        def get(reader,path,params=None):
            with guard:
                counts['active']+=1;counts['maximum']=max(counts['maximum'],counts['active']);readers.append(reader)
                if counts['active']==4:release.set()
            self.assertTrue(release.wait(2),'GET reads did not overlap')
            with guard:counts['active']-=1
            if path=='/read-1':raise ExchangeError('missing',-2013)
            return path
        with patch.object(DemoExchange,'get',get):
            results=read_results(exchange,tuple(('/read-'+str(i),None) for i in range(6)))
        with self.assertRaises(ExchangeError) as missing:results[1]()
        self.assertEqual(missing.exception.code,-2013)
        for i in (0,2,3,4,5):self.assertEqual(results[i](),'/read-'+str(i))
        self.assertEqual(counts['maximum'],4)
        self.assertEqual(len({id(r.opener) for r in [exchange,*readers]}),7)
        self.assertTrue(exchange._tls_context.check_hostname and all(r._tls_context is exchange._tls_context for r in readers))
        self.assertTrue(all(r is not exchange and r.transport is not exchange.transport and r.transport.governor is exchange.transport.governor and r.offset_ms==123 and r.store is None for r in readers))

    def test_parallel_collection_does_not_extend_or_reset_the_freshness_window(self):
        from agentrader.bot.preflight_errors import PreflightRejection
        x=SnapshotExchange()
        for path in ('/fapi/v1/premiumIndex','/fapi/v1/assetIndex'):x.data[path]['time']=1016000
        times=iter([1000,1016])
        with self.assertRaises(PreflightRejection) as caught:collect_flat_snapshot(x,'BTCUSDT',RiskLimits(),clock=lambda:next(times))
        self.assertEqual(caught.exception.reason,'SNAPSHOT_STALE')

    def setUp(self):
        self.plan = plan_v2()
        self.plan['entry'].update(condition='IMMEDIATE', trigger_price=None)
        self.snap = snapshot()
        self.limits = RiskLimits()

    def prepare(self):
        return prepare_single(self.plan, self.snap, self.limits, now=1001)

    def test_short_nominal_uses_high_price_even_when_entry_risk_uses_low_price(self):
        self.plan.update(direction='SHORT', stop='82000', targets=[{'price':'78000','fraction':'1'}])
        ceiling = Decimal('0.0007') * 80000 * Decimal('1.005') ** 2
        self.limits = RiskLimits(max_notional=ceiling)
        result = self.prepare()
        self.assertEqual(Decimal(result['risk']['notional']), ceiling)
        self.assertEqual(result['entry']['params']['side'], 'SELL')
        self.limits = RiskLimits(max_notional=ceiling - Decimal('0.00000001'))
        with self.assertRaises(PreflightRejection) as rejected:
            self.prepare()
        self.assertEqual(rejected.exception.reason, 'NOTIONAL_LIMIT')

    def test_nominal_is_not_multiplied_by_leverage(self):
        r = self.prepare()
        self.assertLessEqual(Decimal(r['notional_ceiling']), 60)
        self.assertEqual(r['entry']['params']['side'], 'BUY')
        self.assertFalse(r['execution_authorized'])
        self.assertEqual(len(r['protections']), 2)

    def test_response_preference_reaches_entry_without_changing_protection_or_risk(self):
        original=self.prepare()
        self.assertNotIn('newOrderRespType',original['entry']['params'])
        for condition,trigger in (('IMMEDIATE',None),('LIMIT','79900')):
            self.plan['entry'].update(condition=condition,trigger_price=trigger)
            baseline=self.prepare()
            for response in ('ACK','RESULT'):
                self.plan['entry']['order_response_type']=response
                prepared=self.prepare()
                self.assertEqual(prepared['entry']['params']['newOrderRespType'],response)
                self.assertEqual(prepared['risk'],baseline['risk'])
                self.assertEqual(prepared['protections'],baseline['protections'])
            del self.plan['entry']['order_response_type']

    def test_short_and_hedge_prepare_correct_sides(self):
        self.plan.update(direction='SHORT', stop='81600', targets=[{'price':'78400','fraction':'1'}],position_mode='hedge')
        self.snap['position_mode']='hedge'
        r = self.prepare()
        self.assertEqual(r['entry']['params']['side'], 'SELL')
        self.assertEqual(r['entry']['params']['positionSide'], 'SHORT')
        self.assertEqual(r['protections'][0]['params']['side'], 'BUY')
        self.assertCountEqual([(leg['params']['type'], leg['params']['side'], leg['params']['positionSide'])
                               for leg in r['protections']],
                              [('STOP_MARKET','BUY','SHORT'), ('TAKE_PROFIT_MARKET','BUY','SHORT')])
        self.assertFalse(r['execution_authorized'])

    def test_margin_budget_and_max_loss_include_fees(self):
        self.plan['sizing'].update(kind='MARGIN', amount='3')
        r = self.prepare()
        self.assertLessEqual(Decimal(r['risk']['initial_margin'])+Decimal(r['risk']['fee_reserve']), 3)
        self.plan['sizing'].update(kind='MAX_LOSS', amount='2')
        r = self.prepare()
        self.assertLessEqual(Decimal(r['risk']['risk_with_fee_reserve']), 2)

    def test_mode_leverage_and_margin_mismatch_block_without_change(self):
        for key, value in [('leverage',10), ('marginType','ISOLATED')]:
            self.snap = snapshot();self.snap['settings'][key]=value
            with self.assertRaises(ValueError):self.prepare()
        self.snap = snapshot();self.snap['position_mode']='hedge'
        with self.assertRaises(ValueError):self.prepare()

    def test_stale_or_unverified_snapshot_blocks(self):
        self.snap['observed_at']=900
        with self.assertRaises(ValueError):self.prepare()
        self.snap=snapshot();self.snap['flat_verified']=False
        with self.assertRaises(ValueError):self.prepare()

    def test_joint_step_uses_common_multiple(self):
        self.assertEqual(joint_step('.002','.003'), Decimal('.006'))

    def test_condition_waiting_and_limit_are_distinct(self):
        self.plan['entry'].update(condition='MARK_AT_OR_BELOW',trigger_price='79900')
        self.assertEqual(self.prepare()['state'],'WAITING_CONDITION')
        self.plan['entry']['condition']='LIMIT'
        self.assertEqual(self.prepare()['entry']['params']['price'],'79900')

    def test_bracket_cap_and_leverage_are_checked(self):
        self.snap['brackets'][0]['initialLeverage']=10
        with self.assertRaises(ValueError):self.prepare()
        self.snap['brackets'][0].update(initialLeverage=20,notionalCap=40)
        with self.assertRaises(ValueError):self.prepare()

    def test_multi_assets_capacity_is_bounded_by_verified_usdt(self):
        account={'availableBalance':'10000','assets':[{'asset':'USDT','availableBalance':'100','walletBalance':'100','unrealizedProfit':'0','initialMargin':'0','marginAvailable':True},
                    {'asset':'BTC','availableBalance':'3','marginAvailable':True}]}
        self.assertEqual(collateral_usdt(account,{'multiAssetsMargin':True},{'index':'1','askRate':'1.01'}),100)
        account['availableBalance']='50'
        self.assertLess(collateral_usdt(account,{'multiAssetsMargin':True},{'index':'1','askRate':'1.01'}),50)

    def test_missing_index_or_unavailable_collateral_blocks(self):
        account = SnapshotExchange().data['/fapi/v3/account']
        config = {'multiAssetsMargin': True}
        index = {'index': '1', 'askRate': '1'}
        self.assertEqual(collateral_usdt(account, config, index), 5000)
        with self.assertRaises(PreflightRejection) as missing:
            collateral_usdt(account, config)
        self.assertEqual(missing.exception.reason, 'COLLATERAL_UNVERIFIED')
        account['assets'][0]['marginAvailable'] = False
        with self.assertRaises(PreflightRejection) as unavailable:
            collateral_usdt(account, config, index)
        self.assertEqual(unavailable.exception.reason, 'COLLATERAL_UNVERIFIED')

    def test_collector_uses_only_reads_and_reports_flat_snapshot(self):
        import time
        from unittest.mock import patch
        x=SnapshotExchange()
        now=time.time()-0.25
        for path in ('/fapi/v1/assetIndex','/fapi/v1/premiumIndex'):
            x.data[path]['time']=int(now*1000)
        with patch('time.time',return_value=now):
            result=collect_flat_snapshot(x,'BTCUSDT',self.limits)
            self.assertEqual(prepare_single(self.plan,result,self.limits)['state'],'READY')
        self.assertTrue(result['flat_verified'])
        self.assertEqual(Decimal(result['collateral']),5000)
        self.assertEqual(result['position_mode'],'one-way')

    def test_collector_rejects_open_orders_foreign_positions_and_old_price(self):
        for path,reason in [('/fapi/v1/openOrders','ORDER_OWNERSHIP_UNVERIFIED'),
                            ('/fapi/v1/openAlgoOrders','ALGO_OWNERSHIP_UNVERIFIED'),
                            ('/fapi/v3/positionRisk','POSITION_OWNERSHIP_UNVERIFIED')]:
            x=SnapshotExchange();x.data[path]=[dict(symbol='ETHUSDT',positionAmt='1',clientOrderId='manual')]
            with self.assertRaises(PreflightRejection) as caught:collect_flat_snapshot(x,'BTCUSDT',self.limits)
            self.assertEqual(caught.exception.reason,reason)
        x=SnapshotExchange();x.data['/fapi/v1/premiumIndex']['time']=1
        with self.assertRaisesRegex(ValueError,'eski'):collect_flat_snapshot(x,'BTCUSDT',self.limits,clock=lambda:1001)

    def test_collector_rejects_incomplete_income_and_unconverted_pnl(self):
        from agentrader.bot.history import IncompleteHistory
        x = SnapshotExchange()
        def collect(rows):
            x.data['/fapi/v1/income'] = rows
            return collect_flat_snapshot(x, 'BTCUSDT', self.limits, clock=lambda:1001)

        row = {'asset':'USDT', 'incomeType':'COMMISSION', 'income':'-.001'}
        self.assertEqual(Decimal(collect([row])['daily_loss']), Decimal('.001'))
        with self.assertRaisesRegex(ValueError, 'varlık dönüşümü'):
            collect([row | {'asset':'BTC'}])
        with self.assertRaises(IncompleteHistory):
            collect([{}]*1000)
