import copy
import json
import tempfile
import time
import unittest
from helpers.clock import stable_wall_clock
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from agentrader.bot.account_ownership import AccountOwnership
from agentrader.bot.account_runtime import prepare_many,start_many,monitor_account,supervise_account
from agentrader.shared.config import Config
from agentrader.shared.exchange import ExchangeError
from agentrader.bot.grid_runner import GridRunner
from agentrader.bot.plans import PlanService
from agentrader.bot.risk import RiskLimits,number
from agentrader.bot.preflight_errors import PreflightRejection
from agentrader.shared.state import StateStore
from agentrader.bot.single_runner import SingleRunner
from test_orders import SYMBOL
from test_v2_runner import algo_detail
from test_plan_v2 import plan_v2


class MultiExchange:
    config=Config('multi-demo-key','not-a-real-secret')
    offset_ms=0
    def __init__(self):
        self.orders={};self.algos={};self.trades=[];self.calls=[]
        self.prices={'BTCUSDT':'80000','ETHUSDT':'80000'}
        self.amounts={s:number(0) for s in self.prices}
        self.available='5000';self.unrealized='0';self.limit_pending=False;self.lost=False
        self.caps={s:50 for s in self.prices}
        self.incomes=[]
    def sync_time(self):pass
    def get(self,path,params=None):
        params=params or {};symbol=params.get('symbol')
        if path.endswith('/accountConfig'):return {'canTrade':True,'dualSidePosition':False,'multiAssetsMargin':False}
        if path.endswith('/dual'):return {'dualSidePosition':False}
        if path.endswith('/account'):
            return {'availableBalance':self.available,'assets':[{'asset':'USDT','availableBalance':self.available,'unrealizedProfit':self.unrealized}],
                    'positions':[{'symbol':s,'positionSide':'BOTH','positionAmt':str(q)} for s,q in self.amounts.items()]}
        if path.endswith('/positionRisk'):
            return [{'symbol':s,'positionSide':'BOTH','positionAmt':str(q)} for s,q in self.amounts.items() if symbol is None or s==symbol]
        if path.endswith('/symbolConfig'):return [{'symbol':s,'leverage':20,'marginType':'CROSSED'}
                                                 for s in self.prices if symbol is None or s==symbol]
        if path.endswith('/leverageBracket'):
            return [{'symbol':s,'brackets':[{'notionalFloor':0,'notionalCap':100000,'initialLeverage':self.caps[s],'maintMarginRatio':'.004','cum':'0'}]}
                    for s in self.prices if symbol is None or s==symbol]
        if path.endswith('/exchangeInfo'):return {'symbols':[dict(copy.deepcopy(SYMBOL),symbol=s) for s in self.prices]}
        if path.endswith('/premiumIndex'):return {'symbol':symbol,'markPrice':self.prices[symbol],'time':int(time.time()*1000)}
        if path.endswith('/income'):
            return [dict(r,time=params['endTime'],tranId=i+1) for i,r in enumerate(self.incomes)]
        if path.endswith('/userTrades'):
            rows=[copy.deepcopy(t) for t in self.trades if t['symbol']==symbol]
            if 'fromId' in params:rows=[t for t in rows if t['id']>=params['fromId']]
            else:rows=[t for t in rows if params['startTime']<=t['time']<=params['endTime']]
            return rows[:params['limit']]
        if path.endswith('/openOrders'):
            return [copy.deepcopy(o) for o in self.orders.values() if o['status'] in ('NEW','PARTIALLY_FILLED') and (not symbol or o['symbol']==symbol)]
        if path.endswith('/openAlgoOrders'):
            return [copy.deepcopy(o) for o in self.algos.values() if o['algoStatus']=='NEW' and (not symbol or o['symbol']==symbol)]
        if path.endswith('/algoOrder'):return algo_detail(self.algos, params)
        if path.endswith('/order'):
            order=(self.orders.get(params['origClientOrderId']) if 'origClientOrderId' in params else
                   next((o for o in self.orders.values() if o['symbol']==symbol and o['orderId']==params['orderId']),None))
            if order is None or order['symbol']!=symbol:raise ExchangeError('missing',-2013)
            return copy.deepcopy(order)
        raise AssertionError(path)
    def request(self,method,path,params):
        self.calls.append((method,path,copy.deepcopy(params)))
        if path.endswith('/batchOrders'):
            if method=='POST':return [self.request(method,'/fapi/v1/order',p) for p in json.loads(params['batchOrders'])]
            if method=='DELETE':return [self.request(method,'/fapi/v1/order',{'symbol':params['symbol'],'origClientOrderId':cid}) for cid in json.loads(params['origClientOrderIdList'])]
        if method=='DELETE':
            if path.endswith('/algoOrder'):
                order = self.algos[params['clientAlgoId']]
                order.update(algoStatus='CANCELED', updateTime=order['updateTime'] + 1)
            else:
                cid=params.get('origClientOrderId')
                if cid is None:
                    cid=self.get('/fapi/v1/order',params)['clientOrderId']
                self.orders[cid]['status']='CANCELED'
            return {}
        if path.endswith('/algoOrder'):
            self.algos[params['clientAlgoId']]=params|{'algoStatus':'NEW','orderType':params['type'],'algoId':len(self.algos)+1,'updateTime':1}
            return copy.deepcopy(self.algos[params['clientAlgoId']])
        cid=params['newClientOrderId'];symbol=params['symbol']
        ident=1+sum(o['symbol']==symbol for o in self.orders.values())
        self.orders[cid]=params|{'clientOrderId':cid,'orderId':ident,'origQty':params['quantity'],
            'executedQty':'0','status':'NEW','avgPrice':'0','updateTime':int(time.time()*1000)}
        if params['type']=='MARKET' or not self.limit_pending:self.fill(cid)
        if self.lost:
            self.lost=False
            raise ExchangeError('lost',delivery_status='UNKNOWN')
        return copy.deepcopy(self.orders[cid])
    def fill(self,cid,*,cumulative=None):
        o=self.orders[cid];symbol=o['symbol']
        filled = cumulative or o['origQty']
        delta=number(filled)-number(o['executedQty'])
        o.update(status='FILLED' if number(filled)==number(o['origQty']) else 'PARTIALLY_FILLED',
                 executedQty=filled,avgPrice=self.prices[symbol],updateTime=int(time.time()*1000))
        self.amounts[symbol]+=delta*(1 if o['side']=='BUY' else -1)
        if delta:self.trades.append({'symbol':symbol,'id':1+sum(t['symbol']==symbol for t in self.trades),
            'orderId':o['orderId'],'time':int(time.time()*1000),'side':o['side'],'positionSide':o['positionSide'],'qty':str(delta)})


class MultiSessionTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(stable_wall_clock())
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'state.db'
        self.store=StateStore(self.path);self.addCleanup(self.store.close)
        self.service=PlanService(self.store,'local:test');self.x=MultiExchange()
        self.limits=replace(RiskLimits(),max_positions=2,max_notional=Decimal('150'))
        self.runner=SingleRunner(self.service,self.x,self.limits)
    def tearDown(self):
        # Shared pytest fixtures call tearDown directly, outside TestCase.run.
        self.doCleanups()
    def plan(self,symbol,grid=False):
        p=plan_v2();p.update(plan_id=symbol.lower(),symbol=symbol)
        p['entry'].update(condition='IMMEDIATE',trigger_price=None)
        if grid:
            p['execution']['strategy']='GRID';p['grid']=dict(lower='78000',upper='82000',intervals=2,spacing='ARITHMETIC')
            p['stop']='77000';p['targets']=[{'price':'84000','fraction':'1'}]
            p['management'].update(allow_scale_in=True,allow_reentry=True)
            p['sizing']['amount']='120'
        return p
    def authorize(self,symbol=None,grid=False,*,plan=None):
        p=self.plan(symbol,grid) if plan is None else plan
        created=self.service.create(p,'local:test')
        self.service.authorize(p['plan_id'],1,created['authorization_token'],'approve','local:test')
        return p
    def open(self,symbol):
        p=self.authorize(symbol)
        return self.runner.open(p['plan_id'],1,True)['session_id']

    def _web_settings(self):
        from agentrader.application.settings import WebSettings
        return WebSettings(application_database=self.path.with_name('app.db'),execution_database=self.path,
                             market_database=self.path.with_name('market.db'),owner='local:test',token='a'*40,bot_enabled=True)

    def _worker_pair(self):
        self.open('BTCUSDT')
        target=self.open('ETHUSDT')
        self.x.mutation_sequence=0
        return self._web_settings(),target

    def _review_close(self,settings,sid):
        from contextlib import nullcontext
        from agentrader.application.bot_engine import BotEngine
        from agentrader.application.bot_inbox import BotInbox
        from agentrader.application.bot_worker import run_bot_worker
        from agentrader.application.service import ApplicationService
        ApplicationService(settings).initialize()
        inbox=BotInbox(settings)
        def turn(action,**payload):
            inbox.accept(dict(request_id=action,action=action,payload=payload))
            return run_bot_worker(settings,execute=True,once=True,
                factory=lambda s:nullcontext(BotEngine(s,self.x,self.store,self.limits)))['result']
        review=turn('PREVIEW_COMMAND',operation='CLOSE_POSITION',scope={'symbol':'ETHUSDT'},parameters={'session_id':sid})
        return turn,inbox,review

    def test_closed_peer_settles_while_other_stop_is_missing(self):
        settings,sid=self._worker_pair()
        del self.x.algos[next(k for k,a in self.x.algos.items() if a['symbol']=='BTCUSDT' and a['type']=='STOP_MARKET')]
        count=len(self.x.calls)
        turn,inbox,review=self._review_close(settings,sid)
        result=turn('CONFIRM',review_id=inbox.recent()[0]['job_id'],review_digest=review['review_digest'],
                    account_ref=review['account_ref'],execute_demo=True)
        self.assertEqual(self.store.db.execute('SELECT state FROM exchange_commands WHERE command_id=?',
                                               (result['command_id'],)).fetchone()[0],'APPLIED')
        self.assertEqual(sum(m=='POST' for m,_,_ in self.x.calls[count:]),1)
        self.assertEqual(self.runner.book.state(sid),'RELEASED')
        self.assert_flat('ETHUSDT')
        self.assertTrue(self.store.halt_reason())

    def test_halted_close_settles_paused_target_without_reopening_entries(self):
        from unittest.mock import patch
        from agentrader.shared.transport import remaining_budget, RequestBudgetExpired
        settings,sid=self._worker_pair()
        turn,inbox,review=self._review_close(settings,sid)
        self.store.halt('monitor failed')
        with self.store.db:
            self.store.db.execute('INSERT INTO control VALUES(?,?)',('bot_monitor_paused:'+sid,'{"reason":"RECONCILIATION_REQUIRED"}'))
        send,read=self.x.request,self.x.get
        btc = self.x.amounts['BTCUSDT']
        peer = copy.deepcopy([a for a in self.x.algos.values() if a['symbol'] == 'BTCUSDT'])
        self.assertGreater(self.x.amounts['ETHUSDT'], 0)
        budgets=[]
        interrupted=False
        def get(path,params=None):
            nonlocal interrupted
            if budgets and not interrupted:
                interrupted=True
                raise RequestBudgetExpired('GET')
            return read(path,params)
        def observe(method,path,params):
            if method=='POST':budgets.append(remaining_budget(12))
            return send(method,path,params)
        with patch.object(self.x,'request',observe), patch.object(self.x,'get',get):
            result=turn('CONFIRM',review_id=inbox.recent()[0]['job_id'],review_digest=review['review_digest'],
                 account_ref=review['account_ref'],execute_demo=True)
        self.assertEqual(result['state'],'UNKNOWN')
        self.assertEqual(self.store.db.execute('SELECT state FROM exchange_commands WHERE command_id=?',
                                               (result['command_id'],)).fetchone()[0],'APPLIED')
        self.assertEqual(len(budgets),1)
        self.assertGreater(budgets[0],3)
        self.assertTrue(interrupted)
        self.assertEqual(self.x.amounts, {'BTCUSDT': btc, 'ETHUSDT': 0})
        self.assertEqual([a for a in self.x.algos.values() if a['symbol'] == 'BTCUSDT'], peer)
        self.assertFalse(self.x.get('/fapi/v1/openOrders', {'symbol': 'ETHUSDT'}))
        self.assertFalse(self.x.get('/fapi/v1/openAlgoOrders', {'symbol': 'ETHUSDT'}))
        self.assertEqual(self.store.halt_reason(),'monitor failed')
        self.assertEqual(self.runner.book.state(sid),'RELEASED')
        self.assertEqual([s['symbol'] for s in self.store.sessions()],['BTCUSDT'])

        confirmation = next(j for j in inbox.recent() if j['action']=='CONFIRM')
        self.assertEqual(inbox.status()['recorded_closes'], {confirmation['job_id']:result['command_id']})
        with self.store.db as db:
            db.execute("UPDATE risk_reservations SET state='COMMITTED' WHERE reservation_id=?", (sid,))
        self.assertFalse(inbox.status()['recorded_closes'])

    def test_idle_worker_wakes_for_new_job_and_checks_account_before_claim(self):
        scans = self._idle_scans(halted=False)
        self.assertEqual({symbol for t,symbol in scans if t==13},set(self.x.prices))
        self.assertLess(sum(symbol is None for _,symbol in scans),6)
        self.assertIsNone(self.store.halt_reason())

    def test_halted_idle_worker_still_wakes_on_stop_change_and_queued_job(self):
        scans = self._idle_scans(halted=True)
        # Each session checks the account. Replacing the expired BTC stop
        # also needs its own symbol check immediately before dispatch.
        self.assertCountEqual(scans, [(t, None) for t in (0,10,12,13)] * 2 + [(12, 'BTCUSDT')])
        self.assertEqual(self.store.halt_reason(), 'operator')

    def _idle_scans(self, *, halted):
        from contextlib import nullcontext
        from unittest.mock import patch
        from agentrader.application.bot_engine import BotEngine
        from agentrader.application.bot_inbox import BotInbox
        from agentrader.application.bot_worker import run_bot_worker
        settings,_=self._worker_pair()
        if halted:
            self.store.halt('operator')
        scans=[]
        get=self.x.get
        def read(path,params=None):
            if path.endswith('/openOrders'):scans.append((now,(params or {}).get('symbol')))
            return get(path,params)
        self.x.get=read
        stop=next(a for a in self.x.algos.values() if a['symbol']=='BTCUSDT' and a['type']=='STOP_MARKET')
        before=len(self.x.calls)
        # Integer ticks must stay exact across binary exponent boundaries.
        from math import ceil
        start,now=ceil(time.monotonic()),0
        def wait(seconds):
            nonlocal now
            now+=seconds
            self.assertLess(now,14)
            if now==12:
                stop.update(algoStatus='EXPIRED',updateTime=stop['updateTime']+1)
            if now==13:
                self.assertEqual(len(self.x.calls),before+1)
                self.assertEqual(sum(a['symbol']=='BTCUSDT' and a['type']=='STOP_MARKET' and a['algoStatus']=='NEW'
                                     for a in self.x.algos.values()),1)
                BotInbox(settings).accept(dict(request_id='idle-wake',action='SAVE_PLAN',payload={'draft':{}}))
        class Done(Exception):pass
        def done(row):raise Done()
        with patch('time.monotonic',lambda:start+now),self.assertRaises(Done):
            run_bot_worker(settings,execute=True,sleep=wait,emit=done,
                           factory=lambda s:nullcontext(BotEngine(s,self.x,self.store,self.limits)))
        self.assertIn((0,None),scans)
        self.assertTrue(any(0<t<=10 and symbol is None for t,symbol in scans))
        self.assertEqual([s['status'] for s in self.store.sessions()],['PROTECTED']*2)
        return scans

    def _eth_draft(self):
        return dict(symbol='ETHUSDT',kind='SINGLE',side='Long',entry='80000',stop='78000',
                     target='84000',amount='60',orderType='LIMIT',
                     execution=dict(leverage='20',margin='CROSSED',positionMode='one-way',
                                    condition='IMMEDIATE',trigger='80000',driftBps='50'))

    def test_web_preview_checks_existing_reservation_before_consent_without_income(self):
        from types import SimpleNamespace
        from agentrader.application.bot_engine import BotEngine
        sid = self.open('BTCUSDT')
        before = list(self.x.calls)
        reads = []
        original = self.x.get
        def read(path, params=None):
            reads.append(path)
            if path.endswith('/income'):
                raise AssertionError('unused history')
            return original(path, params)
        self.x.get = read
        draft=self._eth_draft()
        engine = BotEngine(SimpleNamespace(owner='local:test'), self.x, self.store,
                           replace(self.limits, max_positions=1))
        with self.assertRaises(PreflightRejection) as caught:
            engine.prepare_plan(draft, 'a'*32)
        self.assertEqual(caught.exception.reason, 'POSITION_COUNT_LIMIT')
        self.assertEqual(reads.count('/fapi/v1/leverageBracket'), 1)
        engine.limits = self.limits
        review = engine.prepare_plan(draft, 'b'*32)
        self.assertEqual(review['data']['preflight']['state'], 'READY')
        self.assertNotIn('/fapi/v1/income', reads)
        self.assertEqual(reads.count('/fapi/v1/leverageBracket'), 2)
        self.assertEqual(reads.count('/fapi/v1/accountConfig'), 2)
        self.assertNotIn('/fapi/v1/positionSide/dual', reads)
        self.x.caps['BTCUSDT']=10
        with self.assertRaises(PreflightRejection) as changed:
            engine.prepare_plan(draft, 'c'*32)
        self.assertEqual(changed.exception.reason,'BRACKET_LIMIT')
        self.assertEqual(self.x.calls, before)
        self.assertEqual(self.runner.book.state(sid), 'COMMITTED')

    def test_web_peer_tier_change_before_consent(self):
        from agentrader.application.bot_engine import BotEngine
        from contextlib import nullcontext
        from agentrader.application.bot_inbox import BotInbox
        from agentrader.application.bot_worker import process_bot_once
        from agentrader.application.service import ApplicationService
        sid=self.open('BTCUSDT')
        before=list(self.x.calls)
        draft=self._eth_draft()
        settings=self._web_settings()
        ApplicationService(settings).initialize()
        inbox=BotInbox(settings)
        engine=BotEngine(settings,self.x,self.store,self.limits)
        def turn(action,rid,**payload):
            inbox.accept(dict(request_id=rid,action=action,payload=payload))
            return process_bot_once(inbox,execute=True,factory=lambda s:nullcontext(engine))
        def confirm(review,rid):
            r=review['result']
            return turn('CONFIRM',rid,review_id=review['job_id'],review_digest=r['review_digest'],
                        account_ref=r['account_ref'],execute_demo=True)
        review=turn('PREVIEW_PLAN','first',draft=draft)
        self.assertEqual(review['state'],'SUCCEEDED',review)
        self.x.caps['BTCUSDT']=10
        rejected=confirm(review,'blocked')
        self.assertEqual(rejected['state'],'SUCCEEDED',rejected)
        result=rejected['result']
        self.assertEqual((result['state'],result['delivery_status'],result['reason']),('NOT_SENT','NOT_SENT','BRACKET_LIMIT'))
        self.assertFalse(result['automatic_resend'])
        summary=next(j for j in inbox.recent(summary=True) if j['job_id']==rejected['job_id'])
        self.assertEqual((summary['result_state'],summary['preflight_reason']),('NOT_SENT','BRACKET_LIMIT'))
        self.assertFalse(self.store.halt_reason())
        self.assertEqual(self.x.calls,before)
        self.assertEqual([s['id'] for s in self.store.sessions()],[sid])
        self.assertEqual([r[0] for r in self.store.db.execute('SELECT reservation_id FROM risk_reservations')],[sid])
        self.x.caps['BTCUSDT']=50
        retry=confirm(turn('PREVIEW_PLAN','fresh',draft=draft),'retry')
        self.assertEqual(retry['state'],'SUCCEEDED',retry)
        self.assertEqual(sum(o['symbol']=='ETHUSDT' for o in self.x.orders.values()),1)
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')

    def test_two_symbols_open_and_manage_without_adopting_each_others_orders(self):
        btc=self.open('BTCUSDT')
        reads=[]
        get=self.x.get
        def read(path,params=None):
            if path.endswith(('/symbolConfig','/order','/userTrades')):reads.append((path,(params or {}).get('symbol')))
            return get(path,params)
        self.x.get=read
        eth=self.open('ETHUSDT')
        self.assertEqual(reads.count(('/fapi/v1/userTrades','ETHUSDT')),1)
        for sid in (btc,eth):
            reads.clear()
            self.assertEqual(self.runner.manage(sid,True)['state'],'MANAGING')
            self.assertCountEqual(reads,[('/fapi/v1/symbolConfig',None),
                *[(path,symbol) for path in ('/fapi/v1/order','/fapi/v1/userTrades') for symbol in self.x.prices]])
        self.assertEqual(len(self.store.sessions()),2)
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST']),6)
        proof=AccountOwnership(self.runner).verify()
        self.assertEqual(len(proof['sessions']),2)
        # Order IDs are scoped by symbol, not globally unique.
        self.assertEqual({o['orderId'] for o in self.x.orders.values()},{1})

        from types import SimpleNamespace
        from unittest.mock import patch
        from agentrader.application.bot_engine import BotEngine
        from agentrader.application.bot_worker import monitor
        engine=BotEngine(SimpleNamespace(owner='local:test'),self.x,self.store,self.limits)
        # Give priority to the session that would otherwise run second, once.
        first,second=sorted((btc,eth))
        self.x.mutation_sequence=0
        with patch.object(engine,'owned_session',wraps=engine.owned_session) as observed:
            for priority in (second,None):
                reads.clear()
                monitor(engine,{},first_session=priority)
                self.assertCountEqual([symbol for path,symbol in reads if path.endswith('/order')],self.x.prices.keys())
            self.assertEqual([call.args[0] for call in observed.call_args_list],[second,first,first,second])
        symbols={s['id']:s['symbol'] for s in self.store.sessions()}
        def after_write(sid):
            if sid==second:
                self.assertEqual([symbol for path,symbol in reads if path.endswith('/order')],[symbols[first]])
                self.x.mutation_sequence+=1
            return owned(sid)
        owned=engine.owned_session
        reads.clear()
        with patch.object(engine,'owned_session',side_effect=after_write):
            monitor(engine,{},first_session=first)
        self.assertEqual([symbol for path,symbol in reads if path.endswith('/order')],[symbols[first],symbols[second]])
        self.assertEqual(len(self.x.calls),6)
        # Same net position, but the two offsetting fills belong to neither plan.
        from agentrader.bot.history import UnboundTradeOrder
        fill=next(t for t in self.x.trades if t['symbol']=='ETHUSDT')
        self.x.trades.extend(dict(fill,id=i,orderId=100+i,side=side) for i,side in enumerate(('BUY','SELL'),2))
        before=list(self.x.calls)
        with self.assertRaises(UnboundTradeOrder):
            self.runner.manage(eth,True)
        self.assertEqual(self.x.calls,before)

    def assert_protected_single(self, symbol):
        self.assertEqual(self.x.amounts[symbol], Decimal('.0007'))
        active = self.x.get('/fapi/v1/openAlgoOrders', {'symbol': symbol})
        self.assertCountEqual([(a['type'], a['side'], number(a['triggerPrice'])) for a in active],
                              [('STOP_MARKET', 'SELL', 78400), ('TAKE_PROFIT_MARKET', 'SELL', 81600)])

    def assert_flat(self, symbol):
        self.assertEqual(self.x.amounts[symbol], 0)
        for path in ('/fapi/v1/openOrders', '/fapi/v1/openAlgoOrders'):
            self.assertFalse(self.x.get(path, {'symbol': symbol}))

    def assert_draining_grid(self, symbol):
        remaining = self.x.get('/fapi/v1/openOrders', {'symbol': symbol})
        self.assertGreater(self.x.amounts[symbol], 0)
        self.assertTrue(remaining)
        self.assertTrue(all(o['side'] == 'SELL' and o['reduceOnly'] == 'true' for o in remaining))
        self.assertEqual(sum(number(o['origQty']) - number(o['executedQty']) for o in remaining),
                         self.x.amounts[symbol])

    def assert_second_rejected(self, limits, reason, *, first_limits=None):
        self.runner = SingleRunner(self.service,self.x,first_limits or limits)
        self.open('BTCUSDT')
        plan = self.authorize('ETHUSDT')
        before = list(self.x.calls)
        with self.assertRaises(PreflightRejection) as raised:
            SingleRunner(self.service, self.x, limits).open(plan['plan_id'], 1, True)
        self.assertEqual(raised.exception.reason, reason)
        self.assertEqual(self.x.calls, before)
        self.assert_protected_single('BTCUSDT')
        self.assert_flat('ETHUSDT')
        self.assertEqual([s['symbol'] for s in self.store.sessions()], ['BTCUSDT'])
        self.assertEqual(self.service.show(plan['plan_id'], 1)['state'], 'AUTHORIZED')

    def test_explicit_position_limit_still_blocks_second_before_post(self):
        self.assert_second_rejected(RiskLimits(max_positions=1),'POSITION_COUNT_LIMIT',first_limits=self.limits)

    def test_historical_notional_limit_precedes_position_count(self):
        """The historical profile hits notional before position count."""
        limits = RiskLimits(max_positions=1, max_notional=Decimal('100'), max_trade_loss=Decimal('5'),
                            max_total_loss=Decimal('10'), max_daily_loss=Decimal('25'))
        self.assert_second_rejected(limits,'NOTIONAL_LIMIT',first_limits=self.limits)

    def test_individually_valid_plans_cannot_exceed_shared_notional(self):
        self.assert_second_rejected(replace(self.limits,max_notional=Decimal('100')),'NOTIONAL_LIMIT')

    def test_closing_one_session_preserves_peer_protections_and_reservation(self):
        btc=self.open('BTCUSDT');eth=self.open('ETHUSDT')
        peer={cid:copy.deepcopy(a) for cid,a in self.x.algos.items() if a['symbol']=='ETHUSDT'}
        self.x.prices['BTCUSDT']='82000'
        self.assertEqual(self.runner.manage(btc,True)['state'],'EXIT_SUBMITTED')
        from agentrader.shared.transport import RequestBudgetExpired
        original=self.x.get
        def timeout(path,params=None):
            if path.endswith('/positionRisk') and any(m=='DELETE' for m,_,_ in self.x.calls):
                raise RequestBudgetExpired('GET')
            return original(path,params)
        self.x.get=timeout
        self.assertEqual(self.runner.manage(btc,True)['state'],'CLEANUP_REQUIRED')
        self.assertEqual(self.runner.book.state(btc),'COMMITTED')
        self.assertIsNone(self.store.halt_reason())
        self.x.get=original
        writes=list(self.x.calls)
        self.assertEqual(self.runner.manage(btc,True)['state'],'CLOSED')
        self.assertEqual(self.x.calls,writes)
        self.assertEqual(self.runner.book.state(btc),'RELEASED')
        self.assertEqual(self.runner.book.state(eth),'COMMITTED')
        self.assert_flat('BTCUSDT')
        self.assert_protected_single('ETHUSDT')
        self.assertEqual({cid:a for cid,a in self.x.algos.items() if a['symbol']=='ETHUSDT'},peer)
        self.assertEqual(self.runner.manage(eth,True)['state'],'MANAGING')

    def _reduce_eth(self, sid, key='reduce-eth'):
        from agentrader.bot.exchange_commands import ExchangeCommands
        commands=ExchangeCommands(self.x,self.store,'local:test')
        request=dict(schema_version=1,client_command_id=key,environment='demo',exchange='binance',product='USD-M',
                     account_ref=commands.account_ref,operation='REDUCE_POSITION',scope={'symbol':'ETHUSDT'},
                     parameters=dict(session_id=sid,reduction=dict(kind='QUANTITY',value='0.0002')))
        plan=commands.prepare(request)
        return commands.apply(plan['command_id'],plan['digest'],execute=True)['state']

    def test_missing_peer_stop_keeps_entry_halt_and_healthy_reduction(self):
        from agentrader.application.bot_engine import BotEngine
        from agentrader.application.bot_worker import monitor
        settings,eth=self._worker_pair()
        btc=next(s['id'] for s in self.store.sessions() if s['symbol']=='BTCUSDT')
        del self.x.algos[next(k for k,a in self.x.algos.items() if a['symbol']=='BTCUSDT' and a['type']=='STOP_MARKET')]
        before=copy.deepcopy(self.x.algos)
        count=len(self.x.calls)
        monitor(BotEngine(settings,self.x,self.store,self.limits),{},first_session=btc)
        health=dict(self.store.db.execute("SELECT name,json_extract(value,'$.state') FROM control WHERE name LIKE 'runtime_health:%'"))
        self.assertEqual(health['runtime_health:'+btc],'CRITICAL_UNPROTECTED')
        self.assertEqual(health['runtime_health:'+eth],'MANAGING')
        self.assertIsNone(self.store.db.execute('SELECT 1 FROM control WHERE name=?',('bot_monitor_paused:'+eth,)).fetchone())
        self.assertTrue(self.store.halt_reason())
        self.assertEqual(self._reduce_eth(eth),'APPLIED')
        self.assertEqual(self.x.amounts,{'BTCUSDT':Decimal('.0007'),'ETHUSDT':Decimal('.0005')})
        self.assertEqual(len(self.x.calls),count+1)
        self.assertEqual(self.x.algos,before)
        self.assertTrue(self.store.halt_reason())
        self.assertEqual(self.runner.book.state(eth),'COMMITTED')

    def test_foreign_open_order_cannot_reuse_other_symbols_broker_id(self):
        self.open('BTCUSDT');eth=self.open('ETHUSDT');count=len(self.x.calls)
        self.x.orders['manual']=dict(symbol='XRPUSDT',clientOrderId='manual',orderId=1,status='NEW',
                                    side='BUY',positionSide='BOTH',type='LIMIT',origQty='1',executedQty='0',price='1')
        with self.assertRaises(PreflightRejection) as caught:self.runner.manage(eth,True)
        self.assertEqual(caught.exception.reason,'ORDER_OWNERSHIP_UNVERIFIED')
        self.assertEqual(len(self.x.calls),count)
        self.x.orders['manual']['symbol']='ETHUSDT'
        self.assertEqual(self._reduce_eth(eth,'same'),'NOT_SENT')
        self.assertEqual(len(self.x.calls),count)
        self.x.orders['manual']['symbol']='BTCUSDT'
        from unittest.mock import patch
        get=self.x.get
        def malformed(path,params=None):
            return {} if path.endswith('/openOrders') else get(path,params)
        with patch.object(self.x,'get',side_effect=malformed):
            self.assertEqual(self._reduce_eth(eth,'malformed'),'NOT_SENT')
        self.assertEqual(len(self.x.calls),count)
        self.assertEqual(self._reduce_eth(eth,'peer'),'APPLIED')
        self.assertEqual(self.x.amounts['ETHUSDT'],Decimal('.0005'))
        self.assertEqual(self.x.orders['manual']['status'],'NEW')

    def test_foreign_position_or_mismatched_peer_fill_blocks_management(self):
        self.open('BTCUSDT');eth=self.open('ETHUSDT');count=len(self.x.calls)
        for amount in (self.x.amounts['BTCUSDT']+number('.001'),number(0)):
            self.x.amounts['BTCUSDT']=amount
            with self.assertRaises(PreflightRejection) as caught:self.runner.manage(eth,True)
            self.assertEqual(caught.exception.reason,'POSITION_QUANTITY_MISMATCH')
        self.assertEqual(len(self.x.calls),count)

    def test_restart_preserves_ownership_and_full_reservations(self):
        btc=self.open('BTCUSDT');eth=self.open('ETHUSDT');count=len(self.x.calls)
        self.store.close();self.store=StateStore(self.path);self.service=PlanService(self.store,'local:test')
        self.runner=SingleRunner(self.service,self.x,self.limits)
        self.assertEqual(self.runner.manage(btc,True)['state'],'MANAGING')
        self.assertEqual(self.runner.manage(eth,True)['state'],'MANAGING')
        self.assertEqual(len(self.x.calls),count)
        for sid, symbol in [(btc, 'BTCUSDT'), (eth, 'ETHUSDT')]:
            self.assertEqual(self.runner.book.state(sid), 'COMMITTED')
            self.assert_protected_single(symbol)

    def test_isolated_no_stop_peer_requires_a_bound_wallet_and_terminal_entry(self):
        original = self.x.get
        auto, wallet, maintenance, pending = False, '1.19', '0.12', '0'
        mismatch=False
        trade_reads=[]
        terminal_reads=[]
        def read(path, params=None):
            if path.endswith('/userTrades'):trade_reads.append(params['symbol'])
            if path.endswith('/order'):terminal_reads.append(params.get('origClientOrderId'))
            rows = original(path, params)
            if path.endswith('/symbolConfig'):
                for row in rows:
                    if row['symbol']=='BTCUSDT':row.update(marginType='ISOLATED', isAutoAddMargin=auto)
            if path.endswith(('/positionRisk','/account')):
                for row in rows['positions'] if path.endswith('/account') else rows:
                    if row['symbol']=='BTCUSDT':
                        row.update(entryPrice='80000', isolatedWallet='1.18' if mismatch and path.endswith('/account') else wallet, positionInitialMargin='1.2',
                                   unRealizedProfit='-0.15', maintMargin=maintenance, openOrderInitialMargin=pending, marginAsset='USDT')
            return rows
        self.x.get=read
        runner=SingleRunner(self.service,self.x,self.limits,decision_only=True)
        plan=self.plan('BTCUSDT')
        plan.update(stop=None,targets=[])
        plan['execution']['margin_mode']='ISOLATED'
        plan['entry'].update(condition='LIMIT',trigger_price='80000',partial_fill='KEEP')
        self.x.limit_pending=True
        sid=runner.open(self.authorize(plan=plan)['plan_id'],1,True)['session_id']
        cid,=self.x.orders
        self.x.fill(cid,cumulative='0.0003')
        target=self.authorize('ETHUSDT')['plan_id']
        before=list(self.x.calls)
        for status,auto,wallet,mismatch,maintenance,pending in [
                ('PARTIALLY_FILLED',False,'1.2',False,'0.12','0'),('CANCELED',True,'1.19',False,'0.12','0'),
                ('CANCELED',False,'4',False,'0.12','0'),('CANCELED',False,'1.19',True,'0.12','0'),
                ('CANCELED',False,'0.27',False,'0.12','0'),('CANCELED',False,'0.26',False,'0.12','0'),
                ('CANCELED',False,'1.19',False,'0','0'),('CANCELED',False,'1.19',False,'1.2','0'),
                ('CANCELED',False,'1.19',False,'0.12','0.01')]:
            self.x.orders[cid]['status']=status
            with self.assertRaises(PreflightRejection) as raised:runner.open(target,1,True)
            self.assertEqual(raised.exception.reason,'SESSION_STOP_DISABLED')
            self.assertEqual(self.x.calls,before)
        self.x.orders[cid]['status']='CANCELED'
        auto,wallet,mismatch,maintenance,pending=False,'1.19',False,'0.12','0'
        from agentrader.application.bot_engine import BotEngine
        from agentrader.application.settings import WebSettings
        from agentrader.shared.mutation_deadline import MutationDeadline
        engine=BotEngine(WebSettings(owner='local:test'),self.x,self.store,self.limits)
        def resume():
            return engine._confirm_control(dict(kind='RESUME_MONITOR',session_id=sid),MutationDeadline.from_duration(30))
        self.store.halt('operator')
        self.assertFalse(resume()['entry_halt_cleared'])
        self.assertEqual(self.store.halt_reason(),'operator')
        self.store.halt('V2 yönetim kontrolü başarısız; oturum uzlaştırılmalı.')
        mismatch=True
        self.assertFalse(resume()['entry_halt_cleared'])
        mismatch=False
        self.assertTrue(resume()['entry_halt_cleared'])
        self.assertIsNone(self.store.halt_reason())
        runner.limits=replace(self.limits,max_positions=1)
        with self.assertRaises(PreflightRejection) as raised:runner.open(target,1,True)
        self.assertEqual(raised.exception.reason,'POSITION_COUNT_LIMIT')
        self.assertEqual(self.x.calls,before)
        runner.limits=self.limits
        self.assertEqual(runner.open(target,1,True)['status'],'protected')
        self.assertEqual(runner.book.state(sid),'COMMITTED')
        trade_reads.clear()
        terminal_reads.clear()
        self.assertEqual(runner.manage(sid,True)['status'],'without_stop')
        self.assertEqual(trade_reads.count('BTCUSDT'),1)
        self.assertEqual(terminal_reads.count(cid),1)
        self.assertEqual(self.x.amounts['BTCUSDT'],Decimal('0.0003'))
        from agentrader.application.bot_worker import monitor
        self.x.mutation_sequence=0
        terminal_reads.clear()
        eth=next(s['id'] for s in self.store.sessions() if s['id']!=sid)
        self.assertTrue(monitor(engine,{},first_session=eth))
        self.assertEqual(terminal_reads.count(cid),1)
        self.assertEqual(self._reduce_eth(eth),'APPLIED')
        self.assertEqual(self.x.amounts,{'BTCUSDT':Decimal('.0003'),'ETHUSDT':Decimal('.0005')})
        self.assertIsNone(self.store.halt_reason())

    def test_unprotected_peer_cannot_admit_new_entry(self):
        self.open('BTCUSDT');p=self.authorize('ETHUSDT');count=len(self.x.calls)
        for a in self.x.algos.values():
            if a['type']=='STOP_MARKET':a['algoStatus']='CANCELED'
        with self.assertRaises(ValueError):self.runner.open(p['plan_id'],1,True)
        self.assertEqual(len(self.x.calls),count)

    def test_account_settings_must_cover_each_active_symbol_exactly_once(self):
        self.open('BTCUSDT')
        eth=self.open('ETHUSDT')
        self.x.prices['SOLUSDT']='80000'
        self.x.caps['SOLUSDT']=50
        runner=SingleRunner(self.service,self.x,self.limits,decision_only=True)
        original=self.x.get
        before=list(self.x.calls)
        for copies in (0,2):
            def read(path,params=None):
                rows=original(path,params)
                if path.endswith('/symbolConfig') and not params:
                    return [row for row in rows for _ in range(copies if row['symbol']==affected else 1)]
                return rows
            self.x.get=read
            affected='BTCUSDT'
            with self.assertRaises(PreflightRejection) as caught:
                self.runner.manage(eth,False)
            self.assertEqual(caught.exception.reason,'PEER_SETTINGS_UNVERIFIED')
            affected='SOLUSDT'
            with self.assertRaises(PreflightRejection) as caught:
                runner._snapshot(affected)
            self.assertEqual(caught.exception.reason,'SYMBOL_SETTINGS_UNVERIFIED')
        self.assertEqual(self.x.calls,before)

    def test_peer_conflict_at_final_check_releases_only_unsent_entry(self):
        self._reject_final_peer('SESSION_PROTECTION_UNVERIFIED')

    def test_changed_peer_tier_rejects_before_claim(self):
        btc=self.open('BTCUSDT')
        plan=self.authorize('ETHUSDT')
        before=list(self.x.calls)
        self.x.caps['BTCUSDT']=10
        for execute in (False,True):
            with self.assertRaises(PreflightRejection) as caught:
                self.runner.open(plan['plan_id'],1,execute)
            self.assertEqual(caught.exception.reason,'BRACKET_LIMIT')
            self.assertEqual([r[0] for r in self.store.db.execute('SELECT reservation_id FROM risk_reservations')],[btc])
            self.assertEqual([s['id'] for s in self.store.sessions()],[btc])
            self.assertEqual(self.x.calls,before)

    def test_final_ladder_must_cover_peer_at_current_leverage(self):
        self._reject_final_peer('BRACKET_LIMIT')

    def _reject_final_peer(self, reason):
        btc=self.open('BTCUSDT')
        plan=self.authorize('ETHUSDT')
        runner=SingleRunner(self.service,self.x,self.limits,decision_only=True)
        original=self.x.get
        def read(path,params=None):
            row=original(path,params)
            if reason=='BRACKET_LIMIT' and path.endswith('/leverageBracket') and not params and len(self.store.sessions())==2:
                next(r for r in row if r['symbol']=='BTCUSDT')['brackets'][0]['initialLeverage']=10
            elif reason=='SESSION_PROTECTION_UNVERIFIED' and path.endswith('/algoOrder') and row['type']=='STOP_MARKET' and len(self.store.sessions())==2:
                row['triggerPrice']='70000'
            return row
        self.x.get=read
        before=list(self.x.calls)
        with self.assertRaises(PreflightRejection) as caught:runner.open(plan['plan_id'],1,True)
        self.assertEqual(caught.exception.reason,reason)
        eth=next(s for s in self.store.sessions() if s['symbol']=='ETHUSDT')
        self.assertEqual(runner.manage(eth['id'],True)['state'],'CLOSED')
        self.assertEqual((runner.book.state(btc),runner.book.state(eth['id'])),('COMMITTED','RELEASED'))
        self.assertEqual(self.x.calls,before)

    def test_newer_canceled_stop_is_not_an_intentional_opt_out(self):

        self.open('BTCUSDT')
        p = self.authorize('ETHUSDT')
        count = len(self.x.calls)
        for order in self.x.algos.values():
            if order['type'] == 'STOP_MARKET':
                order.update(algoStatus='CANCELED', updateTime=order['updateTime'] + 1)
        with self.assertRaises(PreflightRejection) as raised:
            self.runner.open(p['plan_id'],1,True)
        self.assertEqual(raised.exception.reason, 'SESSION_PROTECTION_UNVERIFIED')
        self.assertEqual(len(self.x.calls),count)

    def test_two_pending_entries_reserve_capacity_even_with_no_fills(self):
        self.x.limit_pending=True
        for symbol in ('BTCUSDT','ETHUSDT'):
            p=self.plan(symbol);p['entry'].update(condition='LIMIT',trigger_price='79900')
            self.authorize(plan=p)
            self.runner.open(p['plan_id'],1,True)
        self.assertTrue(all(q==0 for q in self.x.amounts.values()))
        self.assertEqual(len(self.store.sessions()),2)
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM risk_reservations WHERE state='COMMITTED'").fetchone()[0],2)
        pending = self.x.get('/fapi/v1/openOrders')
        self.assertCountEqual([(o['symbol'], o['status'], number(o['price'])) for o in pending],
                              [('BTCUSDT', 'NEW', 79900), ('ETHUSDT', 'NEW', 79900)])

    def test_changed_api_account_is_not_allowed_to_adopt_active_sessions(self):
        self.open('BTCUSDT');p=self.authorize('ETHUSDT');count=len(self.x.calls)
        self.x.config=Config('other-key','other-secret')
        other=SingleRunner(self.service,self.x,self.limits)
        with self.assertRaises(ValueError):other.open(p['plan_id'],1,True)
        self.assertEqual(len(self.x.calls),count)

    def wide_limits(self):
        self.limits=replace(self.limits,max_notional=Decimal('400'),max_trade_loss=Decimal('100'),
                            max_total_loss=Decimal('100'),max_daily_loss=Decimal('100'))
        self.runner=SingleRunner(self.service,self.x,self.limits)

    def open_grid(self,symbol):
        p=self.authorize(symbol,grid=True);runner=GridRunner(self.service,self.x,self.limits)
        sid=runner.open(p['plan_id'],1,True)['session_id']
        for _ in range(4):
            state = runner.manage(sid, True)['state']
            if state == 'GRID_RUNNING':
                return runner,sid
        self.fail(f'GRID did not start, last state {state}')

    def test_single_and_grid_coexist_and_stop_only_cancels_grid_symbol(self):
        self.wide_limits();btc=self.open('BTCUSDT');self.x.limit_pending=True
        grid,eth=self.open_grid('ETHUSDT')
        self.assertEqual(self.runner.manage(btc,True)['state'],'MANAGING')
        protected={cid:copy.deepcopy(a) for cid,a in self.x.algos.items() if a['symbol']=='BTCUSDT'}
        start=len(self.x.calls)
        grid.stop(eth,close_position=False,execute=True)
        self.assert_draining_grid('ETHUSDT')
        self.assertEqual(grid.book.state(eth), 'COMMITTED')
        changed=self.x.calls[start:]
        self.assertTrue(all(c[2].get('symbol','ETHUSDT')!='BTCUSDT' for c in changed))
        self.assertEqual({cid:a for cid,a in self.x.algos.items() if a['symbol']=='BTCUSDT'},protected)
        self.assertGreater(self.x.amounts['BTCUSDT'],0)
        self.assertEqual(self.runner.manage(btc,True)['state'],'MANAGING')

    def test_grid_entry_stop_under_halt_keeps_position_until_price_stop(self):
        self.wide_limits()
        self.x.limit_pending=True
        grid,sid=self.open_grid('BTCUSDT')
        self.store.halt('entry only')
        amount=self.x.amounts['BTCUSDT']
        grid.stop(sid,close_position=False,execute=True)
        self.assert_draining_grid('BTCUSDT')
        self.assertEqual(self.x.amounts['BTCUSDT'],amount)
        self.x.prices['BTCUSDT']='76000'
        grid.manage(sid,True)
        self.assertEqual(self.x.amounts['BTCUSDT'],0)
        self.assertEqual(self.store.halt_reason(),'entry only')

    def test_grid_foreign_order_does_not_block_single_reduction(self):
        self.wide_limits()
        eth=self.open('ETHUSDT')
        self.x.limit_pending=True
        grid,btc=self.open_grid('BTCUSDT')
        self.x.orders['manual']=dict(symbol='BTCUSDT',clientOrderId='manual',orderId=100,status='NEW',
                                     side='BUY',positionSide='BOTH',type='LIMIT',origQty='1',executedQty='0',price='1')
        before=len(self.x.calls)
        self.assertEqual(self._reduce_eth(eth),'APPLIED')
        self.assertEqual(self.x.amounts['ETHUSDT'],Decimal('.0005'))
        self.assertEqual(len(self.x.calls),before+1)
        self.assertEqual(self.x.orders['manual']['status'],'NEW')
        with self.assertRaises(PreflightRejection) as caught:
            grid.stop(btc,close_position=True,execute=True)
        self.assertEqual(caught.exception.reason,'ORDER_OWNERSHIP_UNVERIFIED')
        self.assertEqual(len(self.x.calls),before+1)
        self.assertEqual(grid.book.state(btc),'COMMITTED')

    def test_two_grids_manage_and_close_independently(self):
        self.wide_limits();self.x.limit_pending=True
        btc,bid=self.open_grid('BTCUSDT');eth,eid=self.open_grid('ETHUSDT')
        self.assertEqual(btc.manage(bid,True)['state'],'GRID_RUNNING')
        self.assertEqual(eth.manage(eid,True)['state'],'GRID_RUNNING')
        peer_orders={cid:copy.deepcopy(o) for cid,o in self.x.orders.items() if o['symbol']=='ETHUSDT'}
        btc.stop(bid,close_position=True,execute=True)
        for _ in range(4):
            if btc.manage(bid,True)['state']=='CLOSED':break
        self.assertEqual(btc.book.state(bid),'RELEASED')
        self.assert_flat('BTCUSDT')
        self.assertEqual(eth.book.state(eid),'COMMITTED')
        self.assertEqual({cid:o for cid,o in self.x.orders.items() if o['symbol']=='ETHUSDT'},peer_orders)
        self.assertEqual(eth.manage(eid,True)['state'],'GRID_RUNNING')

    def test_grid_only_requires_income_with_daily_cap(self):
        self.wide_limits()
        self.x.limit_pending=True
        self.x.incomes=[{'asset':'BTC','incomeType':'COMMISSION','income':'-1'}]
        with self.assertRaisesRegex(ValueError,'varlık dönüşümü'):
            self.open_grid('BTCUSDT')
        self.assertFalse(self.x.calls)
        self.limits=replace(self.limits,max_daily_loss=None)
        grid,sid=self.open_grid('ETHUSDT')
        self.assertEqual(grid.manage(sid,True)['state'],'GRID_RUNNING')
        self.assertEqual(grid.book.state(sid),'COMMITTED')
        self.assertTrue(any(o['type']=='LIMIT' for o in self.x.orders.values()))

    def test_peer_leverage_tier_change_blocks_joint_refill(self):
        self.wide_limits();self.open('BTCUSDT');self.x.limit_pending=True
        grid,sid=self.open_grid('ETHUSDT')
        session=next(s for s in self.store.sessions() if s['id']==sid)
        opening=next(r for r in session['orders'] if r['kind']=='OPEN')
        self.x.fill(opening['proposal']['params']['newClientOrderId'])
        grid.manage(sid,True)
        session=next(s for s in self.store.sessions() if s['id']==sid)
        reducing=[r for r in session['orders'] if r['cell']==opening['cell'] and r['kind']=='REDUCE'][-1]
        self.x.fill(reducing['proposal']['params']['newClientOrderId'])
        self.x.caps['BTCUSDT']=10
        count=len([c for c in self.x.calls if c[0]=='POST' and c[2].get('symbol')=='ETHUSDT' and c[2].get('side')=='BUY'])
        grid.manage(sid,True)
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST' and c[2].get('symbol')=='ETHUSDT' and c[2].get('side')=='BUY']),count)

    def test_multi_preflight_checks_shared_budget_before_any_entry(self):
        self.authorize('BTCUSDT');self.authorize('ETHUSDT')
        with self.assertRaises(ValueError):
            start_many(self.service,self.x,RiskLimits(max_notional=Decimal('100')),[('btcusdt',1),('ethusdt',1)],execute=True)
        self.assertEqual(self.x.calls,[])
        self.assertEqual(self.store.sessions(),[])

    def test_multi_preview_does_not_claim_or_reserve_then_explicit_start_works(self):
        self.authorize('BTCUSDT');self.authorize('ETHUSDT');refs=[('btcusdt',1),('ethusdt',1)]
        from unittest.mock import patch
        with patch.object(self.x,'get',wraps=self.x.get) as reads:
            result=prepare_many(self.service,self.x,self.limits,refs)
        self.assertEqual(sum(c.args[0].endswith('/leverageBracket') for c in reads.call_args_list),3)
        self.assertEqual(result['state'],'READY');self.assertEqual(self.x.calls,[])
        self.assertEqual(self.store.db.execute('SELECT COUNT(*) FROM risk_reservations').fetchone()[0],0)
        result=start_many(self.service,self.x,self.limits,refs,execute=True)
        self.assertEqual(result['state'],'STARTED');self.assertEqual(len(self.store.sessions()),2)
        for session in self.store.sessions():
            self.assert_protected_single(session['symbol'])
            self.assertEqual(self.runner.book.state(session['id']), 'COMMITTED')

    def test_account_scheduler_manages_both_without_reopening(self):
        self.open('BTCUSDT');self.open('ETHUSDT');before=len(self.x.calls)
        rows=list(monitor_account(self.service,self.x,self.limits,execute=True,iterations=2,sleep=lambda _:None))
        self.assertEqual(len(rows),4)
        self.assertEqual(len({r['session_id'] for r in rows}),2)
        for symbol in self.x.prices:
            self.assert_protected_single(symbol)
        self.assertEqual(len(self.x.calls),before)

    def test_one_service_stop_does_not_resume_or_stop_peer(self):
        from agentrader.cli.service_cli import request_stop
        btc=self.open('BTCUSDT');eth=self.open('ETHUSDT');before=len(self.x.calls)
        request_stop(self.store,btc,'local:test')
        rows=list(monitor_account(self.service,self.x,self.limits,execute=True,iterations=2,sleep=lambda _:None))
        self.assertEqual(sum(r['session_id']==btc for r in rows),1)
        self.assertEqual(sum(r['session_id']==eth for r in rows),2)
        self.assertTrue(rows[0]['service_stopped'])
        self.assertEqual(len(self.x.calls),before)

    def test_partial_start_does_not_repeat_unknown_second_entry(self):
        self.authorize('BTCUSDT');self.authorize('ETHUSDT')
        original=self.x.request
        def request(method,path,params):
            if method=='POST' and path=='/fapi/v1/order' and params.get('symbol')=='ETHUSDT':self.x.lost=True
            return original(method,path,params)
        self.x.request=request
        result=start_many(self.service,self.x,self.limits,[('btcusdt',1),('ethusdt',1)],execute=True)
        self.assertEqual(result['state'],'PARTIAL_START_REVIEW_REQUIRED')
        self.assertEqual(len(result['opened']),1)
        self.assertEqual(len([c for c in self.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/order' and c[2]['symbol']=='ETHUSDT']),1)
        self.assertTrue(any(a['symbol']=='BTCUSDT' and a['type']=='STOP_MARKET' and a['algoStatus']=='NEW' for a in self.x.algos.values()))
        self.assert_protected_single('BTCUSDT')
        self.assertEqual(self.x.amounts['ETHUSDT'], Decimal('.0007'))
        entry, = [cid for cid, o in self.x.orders.items() if o['symbol'] == 'ETHUSDT']
        self.assertEqual(self.store.intent(entry)['state'], 'UNKNOWN')
        self.assertEqual(len(self.store.sessions()), 2)
        for session in self.store.sessions():
            self.assertEqual(self.runner.book.state(session['id']), 'COMMITTED')

    def test_finite_account_monitor_drains_each_grid_without_flattening(self):
        self.wide_limits();self.x.limit_pending=True
        _, btc = self.open_grid('BTCUSDT')
        _, eth = self.open_grid('ETHUSDT')
        amounts=dict(self.x.amounts);rows=[]
        self.assertTrue(supervise_account(self.service,self.x,self.limits,execute=True,iterations=1,emit=rows.append))
        self.assertCountEqual([(s['id'], s['phase']) for s in self.store.sessions()],
                              [(btc, 'DRAINING'), (eth, 'DRAINING')])
        for sid in (btc, eth):
            self.assertEqual(self.runner.book.state(sid), 'COMMITTED')
        self.assertEqual(self.x.amounts,amounts)
        for symbol in self.x.prices:
            self.assert_draining_grid(symbol)

    def test_corrupted_peer_risk_envelope_cannot_reduce_shared_budget(self):
        from agentrader.shared.records import canonical, digest
        btc=self.open('BTCUSDT');eth=self.open('ETHUSDT');before=len(self.x.calls)
        row=self.store.db.execute('SELECT body FROM risk_reservations WHERE reservation_id=?',(btc,)).fetchone()
        body=json.loads(row['body']);body['exposures'][0]['quantity']='0.0001'
        with self.store.db:self.store.db.execute('UPDATE risk_reservations SET body=?,digest=? WHERE reservation_id=?',(canonical(body),digest(body),btc))
        with self.assertRaises(ValueError):self.runner.manage(eth,True)
        self.assertEqual(len(self.x.calls),before)

    def test_joint_stop_loss_and_daily_loss_are_account_wide(self):
        self.assert_second_rejected(replace(self.limits,max_total_loss=Decimal('2')),'TOTAL_RISK_LIMIT')

    def test_daily_income_is_counted_once_against_combined_exposure(self):
        self.x.incomes=[{'asset':'USDT','incomeType':'REALIZED_PNL','income':'-23'}]
        self.assert_second_rejected(replace(self.limits,max_daily_loss=Decimal('25')),'DAILY_LOSS_LIMIT')

    def test_pre_claim_crash_can_release_unused_budget_and_cancel_plan_atomically(self):
        from agentrader.bot.v2_preflight import prepare_single
        from agentrader.bot.portfolio import Exposure
        p=self.authorize('BTCUSDT');row=self.service.show(p['plan_id'],1)
        snap=self.runner._snapshot(p['symbol']);prepared=prepare_single(p,snap,self.limits)
        self.runner.book.reserve('unused',self.service.owner,row['digest'],[Exposure(**e) for e in prepared['exposures']],snap,self.limits)
        listed=self.runner.book.list_reservations(self.service.owner)
        self.assertEqual(len(listed),1);self.assertFalse(listed[0]['has_session'])
        self.assertEqual(self.runner.book.list_reservations('foreign'),[])
        result=self.runner.book.release_unused('unused',self.service.owner,AccountOwnership(self.runner))
        self.assertEqual(result['state'],'UNUSED_RESERVATION_RELEASED')
        self.assertEqual(self.service.show(p['plan_id'],1)['state'],'CANCELED')
        self.assertEqual(self.runner.book.state('unused'),'RELEASED')
        with self.assertRaises(ValueError):self.service.claim(p['plan_id'],1,'unused')
        self.assertEqual(self.x.calls,[])

    def test_submitted_or_uncertain_budget_is_never_released_as_unused(self):
        sid=self.open('BTCUSDT');before=len(self.x.calls)
        with self.assertRaises(ValueError):self.runner.book.release_unused(sid,self.service.owner,AccountOwnership(self.runner))
        self.assertEqual(self.runner.book.state(sid),'COMMITTED');self.assertEqual(len(self.x.calls),before)

    def test_modified_peer_stop_is_not_accepted_as_protection(self):
        self.open('BTCUSDT');eth=self.open('ETHUSDT');before=len(self.x.calls)
        for a in self.x.algos.values():
            if a['symbol']=='BTCUSDT' and a['type']=='STOP_MARKET':a['triggerPrice']='70000'
        with self.assertRaises(ValueError):self.runner.manage(eth,True)
        self.assertEqual(len(self.x.calls),before)

    def test_hedge_long_and_short_on_distinct_symbols_reconcile_by_position_side(self):
        original=self.x.get
        def get(path,params=None):
            if path.endswith('/dual'):return {'dualSidePosition':True}
            result=original(path,params)
            if path.endswith('/accountConfig'):result['dualSidePosition']=True
            if path.endswith('/positionRisk'):
                for p in result:p['positionSide']='LONG' if p['symbol']=='BTCUSDT' else 'SHORT'
            if path.endswith('/account'):
                for p in result['positions']:p['positionSide']='LONG' if p['symbol']=='BTCUSDT' else 'SHORT'
            return result
        self.x.get=get
        sessions=[]
        for symbol in ('BTCUSDT','ETHUSDT'):
            p=self.plan(symbol);p['position_mode']='hedge'
            if symbol=='ETHUSDT':p.update(direction='SHORT',stop='81600',targets=[{'price':'78400','fraction':'1'}])
            self.authorize(plan=p)
            sessions.append(self.runner.open(p['plan_id'],1,True)['session_id'])
        self.assertGreater(self.x.amounts['BTCUSDT'],0);self.assertLess(self.x.amounts['ETHUSDT'],0)
        for sid in sessions:self.assertEqual(self.runner.manage(sid,True)['state'],'MANAGING')

    def test_unresolved_peer_read_stops_scheduler_without_financial_retry(self):
        self.open('BTCUSDT');self.open('ETHUSDT');before=len(self.x.calls)
        original=self.x.get
        def get(path,params=None):
            if path=='/fapi/v1/order' and params['symbol']=='BTCUSDT':raise ExchangeError('offline',delivery_status='READ_FAILED')
            return original(path,params)
        self.x.get=get
        rows=list(monitor_account(self.service,self.x,self.limits,execute=True,iterations=0))
        self.assertEqual(rows[-1]['state'],'ACCOUNT_REVIEW_REQUIRED')
        self.assertEqual(len(self.x.calls),before)
        self.assertEqual(len(self.store.sessions()),2)
        self.assertCountEqual([(a['symbol'], a['orderType']) for a in self.x.algos.values()],
                              [(symbol, kind) for symbol in ('BTCUSDT', 'ETHUSDT')
                               for kind in ('STOP_MARKET', 'TAKE_PROFIT_MARKET')])
        self.assertTrue(all(a['algoStatus']=='NEW' for a in self.x.algos.values()))

    def test_missing_legacy_envelope_is_not_silently_adopted_for_multi_entry(self):
        btc=self.open('BTCUSDT');p=self.authorize('ETHUSDT');before=len(self.x.calls)
        s=self.store.sessions()[0];s['prepared'].pop('exposures');self.store.save_session(s)
        with self.store.db:self.store.db.execute('DELETE FROM risk_reservations WHERE reservation_id=?',(btc,))
        with self.assertRaises(ValueError):self.runner.open(p['plan_id'],1,True)
        self.assertEqual(len(self.x.calls),before)

    def test_peer_unrealized_loss_blocks_new_entry_without_touching_peer(self):
        self.runner=SingleRunner(self.service,self.x,replace(self.limits,max_daily_loss=Decimal('25')))
        self.open('BTCUSDT');p=self.authorize('ETHUSDT');before=len(self.x.calls)
        self.x.unrealized='-24'
        with self.assertRaises(ValueError):self.runner.open(p['plan_id'],1,True)
        self.assertEqual(len(self.x.calls),before)

    def test_cross_peer_requires_reconciled_wallet(self):
        self._cross_peer_entry()

    def test_standard_single_matches_cross_margin_with_the_same_evidence(self):
        self._cross_peer_entry(decision_only=False)

    def test_cross_peer_profit_cannot_fund_fees(self):
        self._cross_peer_entry(profit=Decimal('0.01'))

    def test_cross_peer_missing_final_evidence_blocks_send(self):
        self._cross_peer_entry(final_loss=True)

    def test_canceled_partial_peer_counts_posted_margin_and_late_fill(self):
        self._cross_peer_entry(partial='canceled')

    def test_unfilled_limit_keeps_full_reservation_without_double_charge(self):
        self._cross_peer_entry(partial='new')

    def test_open_partial_peer_keeps_full_reservation_without_double_charge(self):
        self._cross_peer_entry(partial='open',profit=Decimal('0.01'))

    def test_open_partial_peer_loses_margin_proof_before_send(self):
        self._cross_peer_entry(partial='open',final_loss=True)

    def test_conflicting_entry_does_not_stop_healthy_peer_management(self):
        self._partial_peer(self.runner,'canceled')
        eth=self.open('ETHUSDT')
        next(iter(self.x.orders.values()))['status']='PARTIALLY_FILLED'
        self.assertEqual(self.runner.manage(eth,True)['state'],'MANAGING')
        self.assertEqual(len(self.x.calls),6)

    def _partial_peer(self,runner,partial):
        self.x.limit_pending=True
        plan=self.plan('BTCUSDT')
        plan['entry'].update(condition='LIMIT',trigger_price='80000',partial_fill='KEEP')
        prior=runner.open(self.authorize(plan=plan)['plan_id'],1,True)['session_id']
        if partial=='new':return prior
        cid,=self.x.orders
        self.x.fill(cid,cumulative='0.0003')
        runner.manage(prior,True)
        if partial=='canceled':
            self.x.orders[cid]['status']='CANCELED'
            runner.manage(prior,True)
        return prior

    def _cross_peer_entry(self, final_loss=False, partial=None, profit=Decimal(0), decision_only=True):
        runner = SingleRunner(self.service,self.x,self.limits,decision_only=decision_only)
        prior = self._partial_peer(runner,partial) if partial else self.open('BTCUSDT')
        target = self.authorize('ETHUSDT')['plan_id']
        before = list(self.x.calls)
        original = self.x.get
        # One LIMIT or MARKET peer and a new MARKET, 20x and two fees.
        position = '0' if partial=='new' else '1.2' if partial else '2.8'
        pending = {'new':'2.8','open':'1.6'}.get(partial,'0')
        posted = Decimal(position) + Decimal(pending)
        market = Decimal('0.0007') * 80802
        peer = Decimal('0.0003' if partial=='canceled' else '0.0007') * 80400 if partial else market
        required = (market + peer) * Decimal('0.052')
        reads = []
        def read(path, params=None):
            result = original(path,params)
            if path.endswith(('/account','/positionRisk')):
                account = path.endswith('/account')
                if account:
                    reads.append(len(self.x.calls))
                    asset = result['assets'][0]
                    wallet = required - (Decimal('0.00000001') if fault=='below' else 0)
                    asset.update(crossWalletBalance=str(wallet), crossUnPnl=str(profit), unrealizedProfit=str(profit),
                                 positionInitialMargin=position,openOrderInitialMargin=pending)
                    if fault == 'order':
                        asset['openOrderInitialMargin']='0.1'
                    if fault == 'total':
                        asset['initialMargin']='3'
                    if fault == 'wallet':
                        asset['crossWalletBalance']=str(required - Decimal('0.01'))
                    if fault == 'final' and len(reads)==2:
                        del asset['positionInitialMargin']
                    if fault == 'missing':
                        result['positions'] = []
                for row in result['positions'] if account else result:
                    if row['symbol']=='BTCUSDT':
                        row.update(initialMargin=str(posted),isolatedWallet='0')
                        if account:
                            row.update(unrealizedProfit=str(profit))
                        else:
                            row.update(unRealizedProfit=str(profit),marginAsset='USDT',openOrderInitialMargin=pending,
                                       positionInitialMargin='2.7' if fault=='position' else position)
            return result
        self.x.get = read
        faults = ('order','wallet','position','total','below') + (('missing',) if partial=='new' else ())
        for fault in (('final',) if final_loss else faults):
            self.x.available = str(required + profit - posted - (Decimal('0.00000001') if fault=='below' else 0))
            reads.clear()
            with self.subTest(fault=fault), self.assertRaises(PreflightRejection) as caught:
                runner.open(target,1,True)
            self.assertEqual(caught.exception.reason,'COLLATERAL_INSUFFICIENT')
            self.assertEqual(self.x.calls,before)
            if fault=='final':
                self.assertEqual(reads,[len(before)]*2)
                self.assertEqual(runner.book.state(prior),'COMMITTED')
                return
        self.x.available = str(required + profit - posted)
        fault = None
        reads.clear()
        if partial in ('new','open'):
            with self.assertRaises(PreflightRejection) as caught:
                SingleRunner(self.service,self.x,replace(self.limits,max_notional=Decimal('100')),decision_only=True).open(target,1,False)
            self.assertEqual(caught.exception.reason,'NOTIONAL_LIMIT')
            reads.clear()
        if partial=='canceled':
            runner.limits=replace(self.limits,max_notional=Decimal('100'))
            self.assertEqual(runner.open(target,1,False)['state'],'READY')
            self.x.get=original
            self.x.available='20'
            entry = next(iter(self.x.orders.values()))
            entry['status']='PARTIALLY_FILLED'
            with self.assertRaises(PreflightRejection) as conflict:
                runner.open(target,1,False)
            self.assertEqual(conflict.exception.reason,'SESSION_ENTRY_CONFLICT')
            self.x.fill(next(iter(self.x.orders)))
            with self.assertRaises(PreflightRejection) as caught:
                runner.open(target,1,True)
            self.assertEqual(caught.exception.reason,'NOTIONAL_LIMIT')
            self.assertEqual(self.x.calls,before)
            return
        self.assertEqual(runner.open(target,1,True)['status'],'protected')
        self.assertEqual(reads[:2],[len(before)]*2)
        self.assertEqual(runner.book.state(prior),'COMMITTED')
        self.assertEqual(len(self.x.calls),len(before)+3)
        self.assert_protected_single('ETHUSDT')
        if partial in ('new','open'):
            self.assertEqual(self.x.amounts['BTCUSDT'],Decimal('0.0003') if partial=='open' else 0)
            self.assertEqual(self.x.amounts['ETHUSDT'],Decimal('0.0007'))
            self.assertEqual(next(iter(self.x.orders.values()))['status'],'PARTIALLY_FILLED' if partial=='open' else 'NEW')

    def test_only_matching_fully_funded_isolated_peer_offsets_its_own_margin(self):
        original = self.x.get
        wallet = {'account':'2.8', 'positionRisk':'2.8'}
        def read(path, params=None):
            rows = original(path, params)
            if path.endswith('/symbolConfig'):
                for row in rows:row.update(marginType='ISOLATED', isAutoAddMargin=False)
            if path.endswith(('/account','/positionRisk')):
                source = path.split('/')[-1]
                for row in rows['positions'] if source=='account' else rows:
                    if number(row['positionAmt']):
                        row.update(entryPrice='80000', isolatedWallet=wallet[source] if row['symbol']=='BTCUSDT' else '2.8',
                                   initialMargin='2.8', isolatedMargin='2.8')
                        row['unrealizedProfit' if source=='account' else 'unRealizedProfit']='0'
            return rows
        self.x.get = read
        def authorize(symbol):
            plan = self.plan(symbol)
            plan['execution']['margin_mode']='ISOLATED'
            self.authorize(plan=plan)
            return plan['plan_id']
        runner = SingleRunner(self.service,self.x,self.limits,decision_only=True)
        prior = runner.open(authorize('BTCUSDT'),1,True)['session_id']
        self.assertEqual(self.x.amounts['BTCUSDT'],Decimal('0.0007'))
        target = authorize('ETHUSDT')
        before = list(self.x.calls)
        for available, observed in [('3.5','0'), ('3.5','2.9'), ('2.9','2.8')]:
            self.x.available, wallet['account'] = available, observed
            with self.assertRaises(PreflightRejection) as failed:
                runner.open(target,1,True)
            self.assertEqual(failed.exception.reason,'COLLATERAL_INSUFFICIENT')
            self.assertEqual(self.x.calls,before)
        self.x.available = '3.5'
        self.assertEqual(self.runner.open(target,1,False)['state'],'READY')
        self.x.prices['SOLUSDT']='80000'
        self.x.amounts['SOLUSDT']=Decimal(0)
        self.x.caps['SOLUSDT']=50
        refs=[(target,1),(authorize('SOLUSDT'),1)]
        self.x.available='6.1'
        limits=replace(self.limits,max_positions=3,max_notional=Decimal('200'))
        self.assertEqual(prepare_many(self.service,self.x,limits,refs)['state'],'READY')
        balances=iter(('2.8','2.7'))
        def changed_wallet(path,params=None):
            if path.endswith('/account'):wallet['account']=next(balances)
            return read(path,params)
        self.x.get=changed_wallet
        with self.assertRaises(PreflightRejection) as conflict:
            prepare_many(self.service,self.x,limits,refs)
        self.assertEqual(conflict.exception.reason,'COLLATERAL_INSUFFICIENT')
        self.x.get=read
        wallet['account']='2.8'
        self.x.available='3.5'
        self.assertEqual(self.x.calls,before)
        with self.assertRaises(PreflightRejection) as blocked:
            SingleRunner(self.service,self.x,replace(self.limits,max_positions=1),decision_only=True).open(target,1,True)
        self.assertEqual(blocked.exception.reason, 'POSITION_COUNT_LIMIT')
        self.assertEqual(self.x.calls,before)
        self.assertEqual(runner.open(target,1,True)['status'],'protected')
        self.assertEqual(runner.book.state(prior),'COMMITTED')
        self.assertEqual(len(self.x.calls)-len(before),3)

    def test_isolated_peers_require_real_wallet_coverage(self):
        original=self.x.get;wallet={'BTCUSDT':'20','ETHUSDT':'20'}
        def get(path,params=None):
            result=original(path,params)
            if path.endswith('/symbolConfig'):
                for r in result:r['marginType']='ISOLATED'
            if path.endswith('/positionRisk'):
                for r in result:r.update(entryPrice='80000',isolatedWallet=wallet[r['symbol']])
            return result
        self.x.get=get
        sessions=[]
        for symbol in ('BTCUSDT','ETHUSDT'):
            p=self.plan(symbol);p['execution']['margin_mode']='ISOLATED'
            self.authorize(plan=p)
            sessions.append(self.runner.open(p['plan_id'],1,True)['session_id'])
        before=len(self.x.calls);wallet['BTCUSDT']='0.01'
        with self.assertRaises(ValueError):self.runner.manage(sessions[1],True)
        self.assertEqual(len(self.x.calls),before)

    def test_condition_change_after_bundle_preflight_does_not_start_later_plan(self):
        p=self.plan('BTCUSDT');p['entry'].update(condition='MARK_AT_OR_BELOW',trigger_price='80000')
        self.authorize(plan=p)
        self.authorize('ETHUSDT');original=self.x.get;reads=0
        def get(path,params=None):
            nonlocal reads
            if path.endswith('/premiumIndex') and params['symbol']=='BTCUSDT':
                reads+=1
                if reads>1:self.x.prices['BTCUSDT']='80010'
            return original(path,params)
        self.x.get=get
        result=start_many(self.service,self.x,self.limits,[('btcusdt',1),('ethusdt',1)],execute=True)
        self.assertEqual(result['state'],'PARTIAL_START_REVIEW_REQUIRED')
        self.assertEqual(result['failure']['kind'],'CONDITION_CHANGED')
        self.assertEqual(self.store.sessions(), [])
        self.assertFalse(self.store.db.execute('SELECT 1 FROM risk_reservations').fetchone())
        self.assertEqual(self.x.calls,[])
