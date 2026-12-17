import copy
import io
import json
from contextlib import redirect_stdout
import tempfile
import time
import unittest
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from helpers.clock import stable_wall_clock

from agentrader.bot.account_ownership import AccountOwnership
from agentrader.shared.errors import ExchangeError
from agentrader.bot.neutral_plan import compile_neutral
from agentrader.bot.plan_v2 import validate_neutral
from agentrader.bot.neutral_runner import NeutralGridRunner
from agentrader.bot.plan_execution import run_plan
from agentrader.bot.plans import PlanService
from agentrader.bot.risk import RiskLimits,number
from agentrader.shared.state import StateStore
from agentrader.bot.account_runtime import monitor_account,prepare_many
from agentrader.cli.service_cli import request_stop
from agentrader.shared.runtime import supervise_session
from agentrader.bot.v2_preflight import collect_flat_snapshot
from test_multi_session import MultiExchange
from helpers.atomic_opening import assert_atomic_opening
from test_plan_v2 import plan_v2


def neutral_plan():
    p=plan_v2();p.update(plan_id='neutral-test',direction='NEUTRAL',position_mode='hedge',targets=[],
                        stop={'lower':'76000','upper':'84000'})
    p['execution']['strategy']='NEUTRAL_GRID';p['sizing']['amount']='300'
    p['entry'].update(condition='IMMEDIATE',trigger_price=None)
    p['grid']=dict(lower='78000',upper='82000',intervals=4,spacing='ARITHMETIC',anchor_price='80000',
                   long_fraction='.5',short_fraction='.5')
    p['management'].update(allow_scale_in=True,allow_reentry=True)
    return p


def neutral_limits():
    return replace(RiskLimits(),max_positions=2,max_notional=Decimal('400'),max_trade_loss=Decimal('100'),
                   max_total_loss=Decimal('100'),max_daily_loss=Decimal('100'))


class NeutralExchange(MultiExchange):
    def __init__(self):
        super().__init__();self.limit_pending=True
        self.legs={(sym,side):number(0) for sym in self.prices for side in ('LONG','SHORT')}
        self.late_fill=None;self.algo_lost=False;self.cancel_lost=False
    def get(self,path,params=None):
        params=params or {}
        if path.endswith('/dual'):return {'dualSidePosition':True}
        if path.endswith('/accountConfig'):return dict(super().get(path,params),dualSidePosition=True)
        if path.endswith('/positionRisk'):
            return [{'symbol':sym,'positionSide':side,'positionAmt':str(q),'entryPrice':'80000','isolatedWallet':'50'}
                    for (sym,side),q in self.legs.items() if not params.get('symbol') or params['symbol']==sym]
        result=super().get(path,params)
        if path.endswith('/account'):
            result['positions']=[{'symbol':sym,'positionSide':side,'positionAmt':str(q)} for (sym,side),q in self.legs.items()]
        return result
    def fill(self,cid,quantity=None):
        o=self.orders[cid];target=number(o['origQty']) if quantity is None else number(quantity)
        delta=target-number(o['executedQty']);assert delta >= 0 and target <= number(o['origQty'])
        key=o['symbol'],o['positionSide'];amount=self.legs[key]+delta*(1 if o['side']=='BUY' else -1)
        assert amount>=0 if key[1]=='LONG' else amount<=0
        self.legs[key]=amount;self.amounts[key[0]]=sum(q for (sym,_),q in self.legs.items() if sym==key[0])
        o.update(executedQty=str(target),status='FILLED' if target==number(o['origQty']) else 'PARTIALLY_FILLED',
                 updateTime=int(time.time()*1000),avgPrice=o.get('price',self.prices[key[0]]))
        if delta:self.trades.append(dict(symbol=key[0],positionSide=key[1],id=1+sum(t['symbol']==key[0] for t in self.trades),
            orderId=o['orderId'],time=int(time.time()*1000),side=o['side'],qty=str(delta)))
    def request(self,method,path,params):
        if method=='DELETE' and path.endswith('/order') and self.late_fill and params.get('origClientOrderId')==self.late_fill:
            self.calls.append((method, path, dict(params)))
            self.fill(self.late_fill)
            self.late_fill = None
            return {'code': -2011, 'msg': 'Already filled'}
        reply=super().request(method,path,params)
        if method=='POST' and path.endswith('/algoOrder') and self.algo_lost:
            self.algo_lost=False;raise ExchangeError('lost',delivery_status='UNKNOWN')
        if method=='DELETE' and self.cancel_lost:
            self.cancel_lost=False;raise ExchangeError('lost',delivery_status='UNKNOWN')
        return reply
    def fire(self,side,kind='STOP_MARKET'):
        a=next(a for a in self.algos.values() if a['positionSide']==side and a['type']==kind and a['algoStatus']=='NEW')
        symbol=a['symbol'];q=abs(self.legs[symbol,side]);oid=1+sum(o['symbol']==symbol for o in self.orders.values())
        cid='native-child-'+str(oid)
        self.orders[cid]=dict(symbol=symbol,positionSide=side,side=a['side'],type='MARKET',clientOrderId=cid,
                              orderId=oid,origQty=str(q),executedQty='0',status='NEW',updateTime=int(time.time()*1000))
        self.fill(cid);a.update(algoStatus='FINISHED',actualOrderId=str(oid),actualQty=str(q))


class NeutralTests(unittest.TestCase):
    def test_opening_rolls_back_all_local_records_and_commits_before_order_work(self):
        assert_atomic_opening(self)

    def test_changed_final_review_is_rejected_before_claim(self):
        from agentrader.bot.preflight_identity import PreflightChanged
        self.authorize()
        with self.assertRaises(PreflightChanged):
            self.runner.open(self.plan['plan_id'],1,True,expected_preflight='0'*64)
        self.assert_no_claim()

    def assert_no_claim(self):
        self.assertEqual(self.x.calls, [])
        self.assertEqual(self.store.sessions(), [])
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM risk_reservations').fetchone()[0], 0)

    def setUp(self):
        self.enterContext(stable_wall_clock())
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'state.db'
        self.store=StateStore(self.path);self.addCleanup(self.store.close)
        self.service=PlanService(self.store,'local:test')
        self.x=NeutralExchange();self.limits=neutral_limits();self.plan=neutral_plan()
        self.runner=NeutralGridRunner(self.service,self.x,self.limits)
    def tearDown(self):
        # Shared pytest fixtures call tearDown directly, outside TestCase.run.
        self.doCleanups()
    def snapshot(self):return collect_flat_snapshot(self.x,self.plan['symbol'],self.limits)
    def authorize(self):
        created=self.service.create(self.plan,'local:test')
        self.service.authorize(self.plan['plan_id'],1,created['authorization_token'],'approve','local:test')
    def start(self):
        self.authorize();sid=self.runner.open(self.plan['plan_id'],1,True)['session_id']
        for _ in range(10):
            state = self.runner.manage(sid, True)['state']
            if state == 'NEUTRAL_RUNNING':
                return sid
        self.fail(f'NEUTRAL did not start, last state {state}')
    def order(self,cell,kind='OPEN'):
        s=self.store.sessions()[0]
        return [r['proposal']['params']['newClientOrderId'] for r in s['orders'] if r['cell']==cell and r['kind']==kind][-1]

    def test_halt_cancels_resting_openers_on_both_legs(self):
        from agentrader.bot.halted_entries import cancel_halted_entries
        sid=self.start()
        s=self.store.active_session(sid)
        opening=[self.x.orders[r['proposal']['params']['newClientOrderId']] for r in s['orders'] if r['kind']=='OPEN']
        self.assertEqual({o['positionSide'] for o in opening},{'SHORT','LONG'})
        self.store.halt('halt')
        cancel_halted_entries(self.runner,s)
        self.assertTrue(all(o['status']=='CANCELED' for o in opening))
        self.assertEqual(self.x.get('/fapi/v1/openOrders'), [])
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')

    def assert_cell(self, cell, kind='OPEN', qty='.0008'):
        order = self.x.orders[self.order(cell, kind)]
        leg = 'LONG' if cell < 2 else 'SHORT'
        if kind == 'OPEN':
            side, prices = ('BUY' if leg == 'LONG' else 'SELL'), (78000, 79000, 81000, 82000)
        else:
            side, prices = ('SELL' if leg == 'LONG' else 'BUY'), (79000, 80000, 80000, 81000)
        self.assertEqual((order['positionSide'], order['side'], order['type']), (leg, side, 'LIMIT'))
        self.assertEqual((order['status'], number(order['executedQty'])), ('NEW', 0))
        self.assertEqual((number(order['price']), number(order['origQty'])), (prices[cell], number(qty)))
        self.assertNotIn('reduceOnly', order)

    def assert_openings(self, count=4):
        self.assertEqual(len(self.x.orders), count)
        self.assertEqual(len(self.x.get('/fapi/v1/openOrders')), count)
        for cell in range(count):
            self.assert_cell(cell)

    def assert_protected(self, leg):
        side, stop, target = ('SELL', 76000, 84000) if leg == 'LONG' else ('BUY', 84000, 76000)
        active = [a for a in self.x.get('/fapi/v1/openAlgoOrders', {'symbol': 'BTCUSDT'})
                  if a['positionSide'] == leg]
        self.assertCountEqual([(a['type'], number(a['triggerPrice'])) for a in active],
                              [('STOP_MARKET', stop), ('TAKE_PROFIT_MARKET', target)])
        for a in active:
            self.assertEqual((a['side'], a['closePosition'], a['workingType']), (side, 'true', 'MARK_PRICE'))
            self.assertNotIn('quantity', a)
            self.assertNotIn('reduceOnly', a)

    def until_order(self,sid,cell,kind='REDUCE', *, previous=None):
        for _ in range(8):
            self.runner.manage(sid,True)
            matches=[r for r in self.store.sessions()[0]['orders'] if r['cell']==cell and r['kind']==kind]
            if matches:
                cid = matches[-1]['proposal']['params']['newClientOrderId']
                if cid != previous:
                    return cid
        self.fail('Beklenen hücre emri oluşmadı.')

    def test_compiler_splits_one_budget_and_counts_both_legs_without_netting(self):
        compiled=compile_neutral(self.plan,self.snapshot(),self.limits)
        self.assertEqual(compiled['budgets'],{'LONG':'150.0','SHORT':'150.0'})
        self.assertEqual([c['position_side'] for c in compiled['slots']],['LONG','LONG','SHORT','SHORT'])
        self.assertLessEqual(number(compiled['notional_ceiling']),300)
        self.assertEqual(len(compiled['exposures']),2)
        self.assertEqual(number(compiled['notional_ceiling']), number('268.8'))
        self.assertCountEqual([(e['direction'], number(e['quantity'])) for e in compiled['exposures']],
                              [('LONG', number('.0016')), ('SHORT', number('.0016'))])
        self.assertGreater(number(compiled['risk']['risk_with_fee_reserve']),0)

    def test_200_nominal_does_not_invent_more_budget_to_meet_cell_minimum(self):
        self.plan['sizing']['amount']='200'
        from agentrader.bot.preflight_errors import PreflightRejection
        with self.assertRaises(PreflightRejection) as rejected:
            compile_neutral(self.plan, self.snapshot(), self.limits)
        self.assertEqual(rejected.exception.reason, 'GRID_BUDGET_TOO_SMALL')
        self.assertEqual(self.x.calls,[])

    def test_hedge_anchor_and_explicit_fraction_rules(self):
        for mutate in (lambda p:p.update(position_mode='one-way'),lambda p:p['grid'].update(long_fraction='.7'),
                       lambda p:p['grid'].update(anchor_price='80100'),lambda p:p['stop'].update(lower='79000')):
            p=copy.deepcopy(self.plan);mutate(p)
            with self.assertRaises(ValueError):compile_neutral(p,self.snapshot(),self.limits)

    def test_explicit_position_limit_rejects_two_sides_before_claim_or_orders(self):
        from agentrader.bot.preflight_errors import PreflightRejection

        self.authorize()
        runner = NeutralGridRunner(self.service, self.x, replace(self.limits, max_positions=1))
        with self.assertRaisesRegex(PreflightRejection, 'Pozisyon') as rejected:
            runner.open(self.plan['plan_id'], 1, True)
        self.assertEqual(rejected.exception.reason, 'POSITION_COUNT_LIMIT')
        self.assert_no_claim()
        self.assertEqual(self.service.show(self.plan['plan_id'], 1)['state'], 'AUTHORIZED')

    def test_preview_and_existing_run_plan_routing(self):
        self.authorize();result=run_plan(self.service,self.x,self.limits,self.plan['plan_id'],1,False)
        self.assertEqual(result['state'],'READY');self.assertFalse(result['executed'])
        self.assert_no_claim()
        self.assertEqual(self.service.show(self.plan['plan_id'], 1)['state'], 'AUTHORIZED')

    def test_neutral_only_requires_income_with_daily_cap(self):
        self.x.incomes=[{'asset':'BTC','incomeType':'COMMISSION','income':'-1'}]
        self.authorize()
        with self.assertRaisesRegex(ValueError,'varlık dönüşümü'):
            self.runner.open(self.plan['plan_id'],1,True)
        self.assertFalse(self.x.calls)
        self.runner.limits=replace(self.limits,max_daily_loss=None)
        sid=self.runner.open(self.plan['plan_id'],1,True)['session_id']
        for _ in range(10):
            if self.runner.manage(sid,True)['state']=='NEUTRAL_RUNNING':break
        else:
            self.fail('Neutral did not become active without a daily limit')
        self.assert_openings()
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')

    def test_initial_limits_have_correct_sides_no_market_seed_and_one_reservation(self):
        sid=self.start();self.assertEqual(len(self.store.sessions()),1)
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')
        self.assert_openings()
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM risk_reservations').fetchone()[0], 1)
        self.assertTrue(all(o['selfTradePreventionMode']=='EXPIRE_BOTH' for o in self.x.orders.values()))
        self.assertTrue(all(q==0 for q in self.x.legs.values()))

    def test_open_evaluates_risk_once_and_keeps_final_ownership_check(self):
        self.authorize()
        clock = [time.time()]

        def slow_risk(session):
            clock[0] += 8

        with patch('agentrader.bot.neutral_runner.time', SimpleNamespace(time=lambda: clock[0])), \
                patch.object(self.runner, '_risk', side_effect=slow_risk) as risk, \
                patch.object(self.runner, '_owned', wraps=self.runner._owned) as ownership:
            result = self.runner.open(self.plan['plan_id'], 1, True)

        self.assertEqual(result['state'], 'NEUTRAL_ORDER_SUBMITTED')
        self.assertEqual(risk.call_count, 1)
        self.assertEqual(ownership.call_count, 3)
        self.assert_openings(1)
        self.assertEqual(len([call for call in self.x.calls if call[0] == 'POST']), 1)

    def test_worker_claim_waits_for_monitor_and_honours_revocation(self):
        self.authorize()
        report = self.runner.open(self.plan['plan_id'], 1, True, defer_management=True)
        self.assertEqual(report['state'], 'NEUTRAL_OPENING')
        self.assertFalse(self.x.calls)
        self.store.halt('manual halt after claim')
        self.assertEqual(self.runner.manage(report['session_id'], True)['state'], 'CLOSED')
        self.assert_closed(report['session_id'])
        self.assertFalse(self.x.calls)

    def test_reviewed_claim_uses_one_snapshot_and_checks_digest_before_consent(self):
        from agentrader.bot.preflight_identity import PreflightChanged, preflight_fingerprint
        from agentrader.shared.mutation_deadline import MutationDeadline
        created = self.service.create(self.plan, 'local:test')
        def authorize():
            self.service.authorize(self.plan['plan_id'], 1, created['authorization_token'], 'approve', 'local:test')

        options = dict(entry_deadline=MutationDeadline(time.time()+30), _authorize=authorize, defer_management=True)
        fingerprint = preflight_fingerprint(compile_neutral(self.plan, self.snapshot(), self.limits))
        with self.assertRaises(PreflightChanged):
            self.runner.open(self.plan['plan_id'], 1, True, expected_preflight='0'*64, **options)
        self.assertEqual(self.service.show(self.plan['plan_id'], 1)['state'], 'PENDING_APPROVAL')
        self.assertFalse(self.store.sessions())
        with patch.object(self.runner, '_snapshot', wraps=self.runner._snapshot) as snapshot:
            result = self.runner.open(self.plan['plan_id'], 1, True, expected_preflight=fingerprint, **options)
        self.assertEqual(snapshot.call_count, 1)
        self.assertEqual(result['state'], 'NEUTRAL_OPENING')
        self.assertFalse(self.x.orders)

    def test_isolated_wallet_only_credits_verified_open_fees_on_remaining_inventory(self):
        from agentrader.bot.account_ownership import _remaining_open_fees
        def trade(i, side, qty, fee, asset='USDT'):
            return dict(id=i, positionSide='LONG', side=side, qty=qty, commission=fee, commissionAsset=asset)
        rows = [trade(1,'BUY','2','0.02'), trade(2,'SELL','1','0.03')]
        self.assertEqual(_remaining_open_fees(rows,'LONG'), Decimal('0.01'))
        self.assertEqual(_remaining_open_fees(rows,'SHORT'), 0)
        rows += [trade(3,'SELL','1','0.03'), trade(4,'BUY','1','2','BNB'), trade(5,'BUY','1','-0.02')]
        self.assertEqual(_remaining_open_fees(rows,'LONG'), 0)

    def test_fill_during_position_read_rechecks_wallet_with_matching_trade_fees(self):
        from agentrader.shared.errors import MarketDataDeferred
        self.plan['execution'].update(margin_mode='ISOLATED', leverage=10)
        original = self.x.get

        def isolated_get(path, params=None):
            rows = original(path, params)
            if path.endswith('/symbolConfig'):
                for row in rows:
                    row.update(marginType='ISOLATED', leverage=10)
            return rows

        self.x.get = isolated_get
        self.start()
        session = self.store.sessions()[0]
        orders, algos = self.runner._results(session), self.runner._algos(session)
        cid = self.order(0)
        leverage = session['plan']['execution']['leverage']
        get = self.x.get
        fee = Decimal('0.01')
        debit = fee

        def broker_read(path, params=None):
            if path.endswith('/positionRisk') and self.x.orders[cid]['status'] == 'NEW':
                self.x.fill(cid)
                self.x.trades[-1].update(commission=str(fee), commissionAsset='USDT')
            rows = get(path, params)
            if path.endswith('/positionRisk'):
                for row in rows:
                    qty = abs(Decimal(row['positionAmt']))
                    if qty:
                        row['isolatedWallet'] = str(qty * Decimal(row['entryPrice']) / leverage - debit)
            return rows

        with patch.object(self.x, 'get', side_effect=broker_read):
            with self.assertRaises(MarketDataDeferred):
                self.runner._owned(session, orders, algos)
            fresh = self.runner._results(session)
            self.assertGreater(self.runner._owned(session, fresh, algos)['LONG'], 0)
            debit += Decimal('0.01')
            with self.assertRaisesRegex(ValueError, 'gerçek cüzdanı'):
                self.runner._owned(session, fresh, algos)

    def test_first_approval_expires_during_final_market_guard(self):
        from agentrader.shared.mutation_deadline import MutationDeadline
        self.authorize()
        sid = self.runner.open(self.plan['plan_id'], 1, True, defer_management=True)['session_id']
        original = self.runner._entry_mark

        def expire_at_final_mark(session, params, mark):
            with patch.object(self.runner, '_opening_deadline', return_value=MutationDeadline(time.time()-1)):
                return original(session, params, mark)

        with patch.object(self.runner, '_entry_mark', side_effect=expire_at_final_mark):
            result = self.runner.manage(sid, True)
        self.assertEqual(result['state'], 'NEUTRAL_DRAINING')
        evidence = json.loads(self.store.intent(self.order(0))['response'])
        self.assertEqual(evidence['reason'], 'AUTHORITY_EXPIRED')
        self.assertEqual(evidence['pre_dispatch_check'], 'FINAL_MARK_AND_FILTERS')
        self.assertEqual(evidence['delivery_status'], 'NOT_SENT')
        self.assertFalse(self.x.orders)

    def test_worker_claim_first_monitor_submits_one_open(self):
        self.authorize()
        report = self.runner.open(self.plan['plan_id'], 1, True, defer_management=True)
        self.assertFalse(self.x.calls)
        self.assertEqual(self.runner.manage(report['session_id'], True)['state'], 'NEUTRAL_ORDER_SUBMITTED')
        self.assert_openings(1)

    def test_monitor_readiness_expires_with_valid_plan(self):
        from agentrader.shared.mutation_deadline import MutationDeadline, monitor_entry_window
        self.authorize()
        sid = self.runner.open(self.plan['plan_id'], 1, True, defer_management=True)['session_id']
        window = MutationDeadline.from_duration(30)
        original = self.runner._entry_mark

        def expire_readiness(*args):
            mark = original(*args)
            window.monotonic_until = 0
            return mark

        with monitor_entry_window(window), patch.object(self.runner, '_entry_mark', side_effect=expire_readiness):
            result = self.runner.manage(sid, True)
        self.assertEqual(result['state'], 'MARKET_DATA_DEFERRED')
        self.assertFalse(self.x.orders)
        self.assertEqual(self.store.sessions()[0]['phase'], 'ACTIVE')
        with monitor_entry_window(MutationDeadline.from_duration(30)):
            self.assertEqual(self.runner.manage(sid, True)['state'], 'NEUTRAL_ORDER_SUBMITTED')
        self.assert_openings(1)

    def test_changed_final_ownership_prevents_open_submission(self):
        self.authorize()
        real_owned = self.runner._owned

        def ownership(session, results=None, algos=None, **kwargs):
            proof = real_owned(session, results, algos, **kwargs)
            if self.store.intents() and self.store.sessions()[0]['phase'] == 'ACTIVE':
                return proof | {'LONG': Decimal('0.001')}
            return proof

        with patch.object(self.runner, '_owned', side_effect=ownership):
            report = self.runner.open(self.plan['plan_id'], 1, True)

        self.assertEqual(report['state'], 'CLOSED')
        self.assertFalse(self.x.calls)
        rejected, = [row for row in self.store.intents() if row['state'] == 'REJECTED']
        evidence = json.loads(rejected['response'])
        self.assertEqual(evidence['delivery_status'], 'NOT_SENT')
        self.assertEqual(evidence['pre_dispatch_check'], 'OWNERSHIP_AND_INVENTORY')

    def test_long_fill_gets_native_protection_then_profit_order_and_refill(self):
        sid=self.start();original=self.order(0);self.x.fill(original)
        self.assertEqual(self.runner.manage(sid,True)['state'],'NEUTRAL_CONFLICT_CANCELED')
        self.assert_protected('LONG')
        self.assertEqual(self.x.orders[self.order(1)]['status'], 'CANCELED')
        self.restart(self.limits)
        read = self.x.get
        missing = set(self.x.algos)
        recovered = set()

        def lagged(path, params=None):
            if path.endswith('/algoOrder'):
                if params.get('clientAlgoId') in missing:
                    missing.remove(params['clientAlgoId'])
                    raise ExchangeError('missing', -2013)
                if 'algoId' in params:
                    recovered.add(params['algoId'])
            return read(path, params)

        with patch.object(self.x, 'get', side_effect=lagged):
            reduce = self.until_order(sid, 0)
        self.assertFalse(missing)
        self.assertEqual(recovered, {a['algoId'] for a in self.x.algos.values()})
        self.assert_protected('LONG')
        self.assert_cell(0, 'REDUCE')
        self.x.fill(reduce)
        self.until_order(sid, 0, 'OPEN', previous=original)
        self.assert_cell(0)
        self.assertEqual(self.x.legs['BTCUSDT','LONG'],0)
        self.assertNotEqual(self.order(0),original)

    def test_neutral_grid_reports_both_legs_without_counting_open_orders(self):
        sid=self.start()
        before=len(self.x.calls)
        metrics=self.runner.manage(sid,False)['grid']
        self.assertEqual([(row['side'],row['cells']) for row in metrics['legs']],[('LONG',2),('SHORT',2)])
        self.assertEqual((metrics['pending'],metrics['filled_exits'],metrics['net']),(4,0,'0'))
        self.assertEqual(len(self.x.calls),before)
        self.x.fill(self.order(3))
        self.until_order(sid,3)
        for _ in range(10):
            report=self.runner.manage(sid,True)
            if report['state']=='NEUTRAL_RUNNING':
                break
        self.assertLess(Decimal(report['positions']['SHORT']),0)
        self.assertEqual(report['grid']['filled_exits'],0)
        self.assertIsNone(report['grid']['net'])

    def test_short_fill_reduces_with_buy_on_short_position_side(self):
        sid=self.start();self.x.fill(self.order(3));reduction=self.x.orders[self.until_order(sid,3)]
        self.assertLess(self.x.legs['BTCUSDT','SHORT'],0)
        self.assert_cell(3, 'REDUCE')
        self.assert_protected('SHORT')
        self.x.fill(reduction['clientOrderId'])
        self.assertEqual(self.x.legs['BTCUSDT', 'SHORT'], 0)

    def test_native_stop_conflicting_fills_fail_neutral_ownership(self):
        sid=self.start()
        self.x.fill(self.order(0))
        self.runner.manage(sid,True)
        self.x.fire('LONG')
        fill=self.x.trades[-1]
        self.x.trades.extend([dict(fill,id=fill['id']+1,side='BUY',qty='.0001'),
                              dict(fill,id=fill['id']+2,qty='.0001')])
        before=list(self.x.calls)
        with self.assertRaisesRegex(ValueError,'gerçekleşme'):
            self.runner.manage(sid,True)
        self.assertEqual(self.x.calls,before)
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')
        self.assertNotIn('closed_trade_proof',self.store.active_session(sid))

    def test_partial_open_cancels_remaining_before_reducing_actual_fill(self):
        sid=self.start();cid=self.order(0);self.x.fill(cid,'.0003')
        self.assertEqual(self.runner.manage(sid,True)['state'],'NEUTRAL_PARTIAL_CANCELED')
        self.assertEqual(self.x.orders[cid]['status'], 'CANCELED')
        reduction = self.until_order(sid, 0)
        self.assert_cell(0, 'REDUCE', '.0003')
        self.assert_protected('LONG')
        self.assertEqual(self.runner.book.state(sid), 'COMMITTED')
        self.x.fill(reduction)
        self.assertEqual(self.x.legs['BTCUSDT', 'LONG'], 0)

    def test_stop_cancels_both_side_entries_and_closes_gross_legs_even_if_net_zero(self):
        sid=self.start();self.x.fill(self.order(0));self.x.fill(self.order(3));self.runner.manage(sid,True)
        self.assertEqual(self.x.amounts['BTCUSDT'],0)
        self.assertEqual(self.x.legs['BTCUSDT','LONG'], number('.0008'))
        self.assertEqual(self.x.legs['BTCUSDT','SHORT'], number('-.0008'))
        self.assert_protected('LONG')
        self.assert_protected('SHORT')
        self.x.prices['BTCUSDT']='75000'
        self.runner.manage(sid,True)
        self.close_until_flat(sid, attempts=8)
        self.assertTrue(all(q==0 for q in self.x.legs.values()))
        self.assert_market_exits([('LONG', 'SELL', number('.0008')), ('SHORT', 'BUY', number('.0008'))])
        self.assertEqual(self.store.sessions(),[])
        closed,=self.store.sessions(False)
        self.assertEqual(set(closed['closed_trade_proof']['trades']),{str(t['id']) for t in self.x.trades})

    def restart(self, limits):
        self.store.close()
        self.store = StateStore(self.path)
        self.addCleanup(self.store.close)
        self.service = PlanService(self.store, 'local:test')
        self.runner = NeutralGridRunner(self.service, self.x, limits)

    def test_restart_never_reposts_existing_cell_orders(self):
        sid=self.start();before=len(self.x.calls)
        self.restart(self.limits)
        self.assertEqual(self.runner.manage(sid,True)['state'],'NEUTRAL_RUNNING')
        self.assert_openings()
        self.assertEqual(len(self.x.calls),before)

    def test_native_trigger_latches_global_stop_and_reconciles_child_fill(self):
        sid=self.start();self.x.fill(self.order(0));self.runner.manage(sid,True)
        self.x.fire('LONG')
        self.close_until_flat(sid, attempts=8)
        self.assertEqual(self.store.sessions(),[])
        self.assert_market_exits([])

    def test_native_fill_between_parent_and_trade_reads_restarts_proof(self):
        sid = self.start()
        self.x.fill(self.order(0))
        self.runner.manage(sid, True)
        original = self.x.get
        fired = False

        def observe(path, params=None):
            nonlocal fired
            if path.endswith('/userTrades') and not fired:
                fired = True
                self.x.fire('LONG')
            return original(path, params)

        before = list(self.x.calls)
        with patch.object(self.x, 'get', side_effect=observe):
            outcome = self.runner.manage(sid, True)
        self.assertTrue(fired)
        self.assertEqual(outcome['state'], 'MARKET_DATA_DEFERRED')
        self.assertEqual(self.x.calls, before)
        self.assertFalse(self.store.halt_reason())
        self.assertEqual(self.runner.book.state(sid), 'COMMITTED')
        self.close_until_flat(sid)

    def assert_closed(self, sid):
        symbol = self.plan['symbol']
        self.assertIsNone(self.store.active_session(sid))
        for side in ('LONG', 'SHORT'):
            self.assertEqual(self.x.legs[symbol, side], 0)
        for path in ('/fapi/v1/openOrders', '/fapi/v1/openAlgoOrders'):
            self.assertEqual(self.x.get(path, {'symbol': symbol}), [])
        self.assertEqual(self.runner.book.state(sid), 'RELEASED')

    def close_until_flat(self, sid, attempts=12):
        for _ in range(attempts):
            if self.runner.manage(sid, True)['state'] == 'CLOSED':
                self.assert_closed(sid)
                return
        self.fail('Neutral güvenli kapanış tamamlanmadı.')

    def assert_market_exits(self, expected):
        self.assertCountEqual([(p['positionSide'], p['side'], number(p['quantity']))
                               for m, path, p in self.x.calls
                               if m == 'POST' and path.endswith('/order') and p['type'] == 'MARKET'], expected)

    def test_geometric_grid_keeps_exact_center_and_uses_one_gross_budget(self):
        self.plan['grid'].update(lower='64000',upper='100000',spacing='GEOMETRIC')
        self.plan['stop'].update(lower='60000',upper='104000');self.plan['sizing']['amount']='500'
        limits=replace(self.limits,max_notional=Decimal('600'),max_trade_loss=Decimal('300'),max_total_loss=Decimal('300'),max_daily_loss=Decimal('300'))
        result=compile_neutral(self.plan,self.snapshot(),limits)
        self.assertEqual(number(result['slots'][1]['upper']),80000)
        self.assertEqual([number(c['lower']) for c in result['slots']], [64000, number('71554.1'), 80000, number('89442.7')])
        self.assertEqual([number(c['upper']) for c in result['slots']], [number('71554.1'), 80000, number('89442.7'), 100000])
        self.assertLessEqual(number(result['notional_ceiling']),500)

    def test_asymmetric_shares_do_not_double_total_nominal(self):
        self.plan['grid'].update(long_fraction='.7',short_fraction='.3');self.plan['sizing']['amount']='500'
        result=compile_neutral(self.plan,self.snapshot(),replace(self.limits,max_notional=Decimal('600')))
        self.assertEqual(number(result['budgets']['LONG']),350);self.assertEqual(number(result['budgets']['SHORT']),150)
        self.assertLessEqual(number(result['notional_ceiling']),500)
        self.assertGreater(number(result['exposures'][0]['quantity']),number(result['exposures'][1]['quantity']))

    def test_isolated_liquidation_before_global_stop_is_rejected(self):
        self.plan['execution']['margin_mode']='ISOLATED';snap=self.snapshot();snap['settings']['marginType']='ISOLATED'
        with self.assertRaises(ValueError):compile_neutral(self.plan,snap,self.limits)
        self.assertEqual(self.x.calls,[])

    def test_partial_reduce_cancels_remainder_and_places_only_residual(self):
        sid=self.start();self.x.fill(self.order(0));first=self.until_order(sid,0)
        self.x.fill(first,'.0003')
        self.assertEqual(self.runner.manage(sid,True)['state'],'NEUTRAL_PARTIAL_CANCELED')
        second = self.until_order(sid, 0, previous=first)
        self.assertNotEqual(first,second)
        self.assertEqual(self.x.orders[first]['status'], 'CANCELED')
        self.assert_cell(0, 'REDUCE', '.0005')
        self.assertEqual(self.x.legs['BTCUSDT', 'LONG'], number('.0005'))
        self.x.fill(second)
        self.assertEqual(self.x.legs['BTCUSDT', 'LONG'], 0)

    def test_flat_native_expiry_allows_a_new_distinct_generation(self):
        sid=self.start();self.x.fill(self.order(0));reduction=self.until_order(sid,0);self.x.fill(reduction)
        old={cid for cid,a in self.x.algos.items() if a['positionSide']=='LONG'}
        self.assertEqual(len(old), 2)
        for cid in old:self.x.algos[cid]['algoStatus']='EXPIRED'
        original=self.order(0)
        self.until_order(sid, 0, 'OPEN', previous=original)
        self.assert_cell(0)
        self.x.fill(self.order(0));self.runner.manage(sid,True)
        new={cid for cid,a in self.x.algos.items() if a['positionSide']=='LONG' and a['algoStatus']=='NEW'}
        self.assertEqual(len(new),2);self.assertFalse(old&new)
        current = [(p['params']['clientAlgoId'], p['generation'])
                   for p in self.store.active_session(sid)['protections'] if p['params']['clientAlgoId'] in new]
        self.assertCountEqual(current, [(cid, 1) for cid in new])
        self.assert_protected('LONG')

    def test_live_native_expiry_stops_whole_plan_without_recreating_protection(self):
        sid=self.start();self.x.fill(self.order(0));self.runner.manage(sid,True)
        before=len([c for c in self.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/algoOrder'])
        next(a for a in self.x.algos.values() if a['type']=='STOP_MARKET')['algoStatus']='EXPIRED'
        self.close_until_flat(sid)
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/algoOrder']),before)

    def test_lost_entry_response_never_reposts_entry(self):
        self.authorize();self.x.lost=True
        with self.assertRaises(ExchangeError):self.runner.open(self.plan['plan_id'],1,True)
        sid=self.store.sessions()[0]['id'];posts=len([c for c in self.x.calls if c[0]=='POST'])
        self.close_until_flat(sid)
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST']),posts)

    def test_lost_native_response_does_not_duplicate_native_post(self):
        sid=self.start();self.x.fill(self.order(0));self.x.algo_lost=True
        with self.assertRaises(ExchangeError):self.runner.manage(sid,True)
        before=len([c for c in self.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/algoOrder'])
        self.close_until_flat(sid)
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/algoOrder']),before)

    def test_cancel_race_closes_late_fill_instead_of_releasing_inventory(self):
        sid=self.start();self.x.late_fill=self.order(0)
        send = self.x.request

        def lost_batch(method, path, params):
            result = send(method, path, params)
            if method == 'DELETE' and path.endswith('/batchOrders'):
                self.assertEqual([r['code'] for r in result if 'code' in r], [-2011])
                raise ExchangeError('lost batch reply', delivery_status='UNKNOWN')
            return result

        with patch.object(self.x, 'request', side_effect=lost_batch), self.assertRaises(ExchangeError):
            self.runner.stop(sid, close_position=True, execute=True)
        self.assertEqual(self.x.orders[self.order(0)]['status'], 'FILLED')
        self.assertEqual(self.x.legs['BTCUSDT', 'LONG'], number('.0008'))
        self.assertEqual(self.runner.book.state(sid), 'COMMITTED')
        self.restart(self.limits)
        self.close_until_flat(sid)
        self.assert_market_exits([('LONG', 'SELL', number('.0008'))])
        self.assertEqual(sum(path.endswith('/batchOrders') and m == 'DELETE' for m,path,_ in self.x.calls), 1)

    def test_net_zero_but_wrong_gross_legs_is_not_owned(self):
        sid=self.start();self.x.fill(self.order(0));self.x.fill(self.order(3))
        self.x.legs['BTCUSDT','LONG']=number('.0001');self.x.legs['BTCUSDT','SHORT']=number('-.0001')
        before=len(self.x.calls)
        with self.assertRaises(ValueError):self.runner.manage(sid,True)
        self.assertEqual(len(self.x.calls),before)

    def test_read_only_management_does_not_create_protection_or_close_orders(self):
        sid=self.start();self.x.fill(self.order(0));before=len(self.x.calls)
        self.assertEqual(self.runner.manage(sid,False)['state'],'NEUTRAL_PROTECTION_REQUIRED')
        self.assertFalse(self.x.algos)
        self.assertEqual(self.x.legs['BTCUSDT', 'LONG'], number('.0008'))
        self.assertEqual(len(self.x.calls),before)

    def test_last_moment_entry_revocation_prevents_initial_post(self):
        self.authorize();original=self.x.get
        def get(path,params=None):
            if path.endswith('/premiumIndex') and self.store.sessions():
                s=self.store.sessions()[0]
                if any(r['state']=='SUBMITTING' for r in self.store.intents()):
                    with self.store.db:self.store.db.execute('INSERT OR REPLACE INTO control VALUES (?,?)',('entry_revoked:'+s['entry_id'],'true'))
            return original(path,params)
        self.x.get=get
        self.assertEqual(self.runner.open(self.plan['plan_id'],1,True)['state'],'CLOSED')
        self.assertEqual(self.x.calls,[])

    def test_trade_leg_metadata_is_required_even_when_net_matches(self):
        sid=self.start();self.x.fill(self.order(0));self.x.trades[-1]['positionSide']='SHORT';before=len(self.x.calls)
        with self.assertRaises(ValueError):self.runner.manage(sid,True)
        self.assertEqual(len(self.x.calls),before)

    def test_margin_and_max_loss_budgets_include_both_leg_costs(self):
        for kind in ('MARGIN','MAX_LOSS'):
            p=copy.deepcopy(self.plan);p['sizing'].update(kind=kind,amount='20')
            compiled=compile_neutral(p,self.snapshot(),self.limits)
            key='risk_with_fee_reserve' if kind=='MAX_LOSS' else 'initial_margin'
            cost=number(compiled['risk'][key])
            if kind=='MARGIN':cost+=number(compiled['risk']['fee_reserve'])
            self.assertLessEqual(cost,20)

    def test_initial_send_consumes_only_initial_approval_ttl_not_cycle_authority(self):
        self.authorize();sid=self.runner.open(self.plan['plan_id'],1,True)['session_id']
        with self.store.db:self.store.db.execute('UPDATE plan_versions SET approval_until=?',(time.time()-1,))
        self.assertEqual(self.runner.manage(sid,True)['state'],'NEUTRAL_ORDER_SUBMITTED')
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/order']),2)
        self.assert_openings(2)

    def test_native_change_at_send_time_latches_stop_without_new_normal_post(self):
        sid=self.start();self.x.fill(self.order(0));self.runner.manage(sid,True)
        before=len([c for c in self.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/order']);original=self.x.get
        def get(path,params=None):
            if path.endswith('/algoOrder') and any(i['state']=='SUBMITTING' and i['path']=='/fapi/v1/order' for i in self.store.intents()):
                self.x.algos[params['clientAlgoId']]['algoStatus']='TRIGGERED'
            return original(path,params)
        self.x.get=get
        self.assertEqual(self.runner.manage(sid,True)['state'],'NEUTRAL_NATIVE_PENDING')
        self.assertEqual(self.runner.book.state(sid), 'COMMITTED')
        self.assert_market_exits([])
        self.assertEqual(self.store.sessions()[0]['phase'],'STOPPING')
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/order']),before)

    def test_malformed_normal_reply_stays_unknown_without_resending(self):
        self.authorize();original=self.x.request
        def request(method,path,params):
            reply=original(method,path,params)
            return [] if method=='POST' and path=='/fapi/v1/order' else reply
        self.x.request=request
        with self.assertRaises(ExchangeError):self.runner.open(self.plan['plan_id'],1,True)
        self.assertEqual(self.store.intents()[0]['state'],'UNKNOWN')
        self.x.request=original;sid=self.store.sessions()[0]['id'];self.close_until_flat(sid)
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST']),1)

    def test_malformed_native_reply_does_not_repeat_native_post(self):
        sid=self.start();self.x.fill(self.order(0));original=self.x.request
        def request(method,path,params):
            reply=original(method,path,params)
            return [] if method=='POST' and path=='/fapi/v1/algoOrder' else reply
        self.x.request=request
        with self.assertRaises(ExchangeError):self.runner.manage(sid,True)
        self.x.request=original;before=len([c for c in self.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/algoOrder'])
        self.close_until_flat(sid)
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/algoOrder']),before)

    def test_definitely_rejected_protection_cleans_up_actual_inventory(self):
        sid=self.start();self.x.fill(self.order(0));original=self.x.request
        def request(method,path,params):
            if method=='POST' and path=='/fapi/v1/algoOrder':raise ExchangeError('reject',-2019,400,delivery_status='REJECTED')
            return original(method,path,params)
        self.x.request=request
        self.runner.manage(sid,True);self.close_until_flat(sid)
        self.assertTrue(all(q==0 for q in self.x.legs.values()))
        self.assert_market_exits([('LONG', 'SELL', number('.0008'))])

    def test_stop_service_preserves_both_native_protections_and_disables_openers(self):
        sid=self.start();self.x.fill(self.order(0));self.x.fill(self.order(3));self.runner.manage(sid,True)
        amounts=dict(self.x.legs);request_stop(self.store,sid,'local:test');reports=[]
        supervise_session(self.runner,sid,emit=reports.append,execute=True,iterations=0,drain_on_exit=True)
        self.assertTrue(reports[-1]['service_stopped']);self.assertEqual(self.x.legs,amounts)
        self.assertEqual(self.store.sessions()[0]['phase'],'DRAINING')
        self.assertEqual(len([a for a in self.x.algos.values() if a['algoStatus']=='NEW']),4)
        self.assert_protected('LONG')
        self.assert_protected('SHORT')
        self.assertEqual(self.runner.book.state(sid), 'COMMITTED')
        for order in self.x.get('/fapi/v1/openOrders'):
            self.assertIn((order['positionSide'], order['side']), [('LONG', 'SELL'), ('SHORT', 'BUY')])

    def test_own_normal_stop_and_read_only_account_scheduler_routing(self):
        sid=self.start();before=len(self.x.calls)
        reports=list(monitor_account(self.service,self.x,self.limits,iterations=1,execute=False))
        self.assertEqual(reports[0]['state'],'NEUTRAL_RUNNING')
        self.assertEqual(reports[0]['session_id'],sid);self.assertEqual(len(self.x.calls),before)
        self.assert_openings()

    def test_parent_plan_owns_one_symbol_and_cannot_split_into_second_same_symbol_plan(self):
        self.start();p=plan_v2();p['plan_id']='conflicting-plan';p['position_mode']='hedge'
        created=self.service.create(p,'local:test')
        with self.assertRaises(ValueError):self.service.authorize(p['plan_id'],1,created['authorization_token'],'approve','local:test')

    def test_common_bundle_preview_includes_two_neutral_exposures(self):
        self.authorize();result=prepare_many(self.service,self.x,self.limits,[(self.plan['plan_id'],1)])
        self.assertEqual(result['state'],'READY');self.assertEqual(len(result['portfolio_risk']['positions']),2)
        self.assert_no_claim()

    def test_newly_filled_side_is_protected_before_flat_side_retirement(self):
        sid=self.start();self.x.fill(self.order(0));reduction=self.until_order(sid,0);self.x.fill(reduction)
        self.x.fill(self.order(3))
        send = self.x.request
        retired = []

        def verify_order(method, path, params):
            if method == 'DELETE' and path.endswith('/algoOrder'):
                self.assert_protected('SHORT')
                retired.append(self.x.algos[params['clientAlgoId']]['positionSide'])
            return send(method, path, params)

        with patch.object(self.x, 'request', side_effect=verify_order):
            self.assertEqual(self.runner.manage(sid,True)['state'],'NEUTRAL_PROTECTION_RETIRED')
        self.assertEqual(retired, ['LONG'])
        self.assert_protected('SHORT')

    def test_lost_cancel_response_is_not_repeated_on_resume(self):
        sid=self.start();self.x.fill(self.order(0));conflict=self.order(1);self.x.cancel_lost=True
        with self.assertRaises(ExchangeError):self.runner.manage(sid,True)
        self.close_until_flat(sid)
        calls=[c for c in self.x.calls if c[0]=='DELETE' and c[1]=='/fapi/v1/order' and c[2]['origClientOrderId']==conflict]
        self.assertEqual(len(calls),1)

    def test_stp_or_manual_expiry_does_not_silently_recreate_open_cell(self):
        sid=self.start();cid=self.order(0);self.x.orders[cid]['status']='EXPIRED_IN_MATCH'
        before=len([c for c in self.x.calls if c[0]=='POST'])
        self.close_until_flat(sid)
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST']),before)

    def test_changed_record_side_or_quantity_cannot_submit_or_close_foreign_inventory(self):
        sid=self.start();original=self.store.sessions()[0];before=len(self.x.calls)
        for change in ({'position_side':'SHORT'},{'quantity':'1'}):
            s=copy.deepcopy(original)
            if 'position_side' in change:s['orders'][0]['position_side']=change['position_side']
            else:s['orders'][0]['proposal']['params']['quantity']=change['quantity']
            self.store.save_session(s)
            with self.assertRaises(ValueError):self.runner.manage(sid,True)
        self.assertEqual(len(self.x.calls),before);self.store.save_session(original)

    def _neutral_with_single(self):
        from agentrader.bot.single_runner import SingleRunner
        self.limits=replace(self.limits,max_positions=3,max_notional=Decimal('600'))
        self.runner=NeutralGridRunner(self.service,self.x,self.limits);sid=self.start()
        p=plan_v2();p.update(plan_id='eth-peer',symbol='ETHUSDT',position_mode='hedge',
                             created_at=self.plan['created_at'],expires_at=self.plan['expires_at'])
        p['entry'].update(condition='IMMEDIATE',trigger_price=None)
        created=self.service.create(p,'local:test');self.service.authorize(p['plan_id'],1,created['authorization_token'],'approve','local:test')
        peer=SingleRunner(self.service,self.x,self.limits);peer_id=peer.open(p['plan_id'],1,True)['session_id']
        return sid,peer,peer_id

    def test_halted_entry_stop_keeps_hedge_leg_until_explicit_close(self):
        sid,peer,peer_id=self._neutral_with_single()
        self.x.fill(self.order(0));self.runner.manage(sid,True)
        self.store.halt('entry only')
        before=dict(self.x.legs)
        self.runner.stop(sid,close_position=False,execute=True)
        self.assertEqual(self.x.legs,before)
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')
        self.assertTrue(all(o['side']=='SELL' and o['positionSide']=='LONG'
                            for o in self.x.get('/fapi/v1/openOrders',{'symbol':'BTCUSDT'})))
        self.assertTrue(any(a['type']=='STOP_MARKET' for a in self.x.get('/fapi/v1/openAlgoOrders',{'symbol':'BTCUSDT'})))
        self.runner.stop(sid,close_position=True,execute=True)
        self.close_until_flat(sid)
        self.assertEqual(peer.book.state(peer_id),'COMMITTED')
        self.assertEqual(self.store.halt_reason(),'entry only')

    def test_neutral_close_with_missing_single_stop(self):
        sid,peer,peer_id=self._neutral_with_single()
        self.x.fill(self.order(0));self.runner.manage(sid,True)
        del self.x.algos[next(k for k,a in self.x.algos.items() if a['symbol']=='ETHUSDT' and a['type']=='STOP_MARKET')]
        before=len(self.x.calls)
        self.runner.stop(sid,close_position=True,execute=True)
        self.close_until_flat(sid)
        self.assertEqual(self.x.amounts['ETHUSDT'],Decimal('.0007'))
        self.assertEqual(peer.book.state(peer_id),'COMMITTED')
        self.assertEqual([p['symbol'] for m,path,p in self.x.calls[before:] if m=='POST'],['BTCUSDT'])

    def test_same_account_peer_single_remains_untouched_on_neutral_close(self):
        sid,peer,peer_id=self._neutral_with_single()
        protected={cid:copy.deepcopy(a) for cid,a in self.x.algos.items() if a['symbol']=='ETHUSDT'}
        self.x.fill(self.order(0));self.runner.manage(sid,True)
        self.runner.stop(sid,close_position=True,execute=True);self.close_until_flat(sid)
        self.assertEqual(peer.manage(peer_id,True)['state'],'MANAGING')
        self.assertEqual({cid:a for cid,a in self.x.algos.items() if a['symbol']=='ETHUSDT'},protected)
        self.assertEqual(peer.book.state(peer_id),'COMMITTED')
        self.assertTrue(protected)

    def test_two_sides_still_share_one_trade_loss_limit_after_restart(self):
        sid=self.start();self.x.fill(self.order(0));reduction=self.until_order(sid,0);self.x.fill(reduction)
        before=len([c for c in self.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/order'])
        self.restart(replace(self.limits, max_trade_loss=Decimal('10')))
        self.close_until_flat(sid)
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/order']),before)

    def test_neutral_example_prints_requested_budget_without_account_or_authorization(self):
        from agentrader.cli.plan_cli import main
        stream=io.StringIO()
        with patch('agentrader.cli.plan_cli.Config.load') as load,redirect_stdout(stream):
            self.assertEqual(main(['neutral-example','--amount','200']),0)
        data=json.loads(stream.getvalue())
        self.assertEqual(data['sizing']['amount'],'200');self.assertEqual(data['execution']['strategy'],'NEUTRAL_GRID')
        load.assert_not_called();self.assertEqual(self.x.calls,[])

    def test_actual_one_way_account_is_not_automatically_switched_to_hedge(self):
        self.authorize();original=self.x.get
        self.x.get=lambda path,params=None: {'dualSidePosition':False} if path.endswith(('/dual','/accountConfig')) else original(path,params)
        with self.assertRaises(ValueError):self.runner.open(self.plan['plan_id'],1,True)
        self.assert_no_claim()

    def test_stopping_flat_neutral_releases_one_reservation_without_creating_market_orders(self):
        sid=self.start();result=self.runner.stop(sid,close_position=False,execute=True)
        self.assertEqual(result['state'],'CLOSED')
        self.assert_closed(sid)
        self.assertFalse(any(c[0]=='POST' and c[2].get('type')=='MARKET' for c in self.x.calls))
