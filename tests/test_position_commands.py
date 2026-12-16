import copy
import tempfile
import time
import unittest
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from pathlib import Path
from functools import partial
from unittest.mock import patch

from agentrader.bot.exchange_commands import ExchangeCommands,validate_command
from agentrader.bot.position_commands import INCREASE,REDUCE,CLOSE,REVERSE
from agentrader.bot.plans import PlanService
from agentrader.bot.risk import RiskLimits,number
from agentrader.bot.single_runner import SingleRunner
from agentrader.shared.exchange import ExchangeError
from agentrader.shared import mutation_deadline as clocks
from agentrader.shared.state import StateStore
from test_plan_v2 import plan_v2
from test_multi_session import MultiExchange


def limits_json(cap='200'):
    return dict(max_trade_loss='5',max_total_loss='10',max_daily_loss='25',max_notional=cap,max_positions=1,max_age_seconds=15)


@contextmanager
def fixed_trade_clock(instant):
    from agentrader.bot.reservations import ReservationBook
    from agentrader.bot.v2_preflight import collect_flat_snapshot

    # The injectable preflight and reservation defaults capture the original
    # wall clock. Keep them aligned with session creation and exchange fills.
    snapshot=partial(collect_flat_snapshot,clock=lambda:instant)
    initialize_book=ReservationBook.__init__

    def build_book(book,store,account_ref,clock=None):
        initialize_book(book,store,account_ref,clock=clock or (lambda:instant))

    with (patch('time.time',return_value=instant),
          patch('agentrader.bot.execution_runner.collect_flat_snapshot',side_effect=snapshot),
          patch('agentrader.bot.v2_preflight.collect_flat_snapshot',side_effect=snapshot),
          patch.object(ReservationBook,'__init__',build_book)):
        yield


class PositionExchange(MultiExchange):
    def __init__(self):
        super().__init__();self.partial_change=False;self.partial_next=False;self.reject_change=False;self.reject_next=False
    def request(self,method,path,params):
        cid=params.get('newClientOrderId','');change=method=='POST' and path.endswith('/order') and cid.startswith('agt-pos-')
        if change and self.reject_change or method=='POST' and self.reject_next and cid.startswith('agt-') and not change and params.get('reduceOnly')!='true':
            self.calls.append((method,path,copy.deepcopy(params)));raise ExchangeError('rejected',-2019,400,delivery_status='REJECTED')
        if change and self.partial_change or method=='POST' and self.partial_next and cid.startswith('agt-') and not change and params.get('reduceOnly')!='true':
            q=number(params['quantity']);filled=(q/2/number('.0001')).to_integral_value(rounding='ROUND_FLOOR')*number('.0001')
            self.calls.append((method,path,copy.deepcopy(params)));symbol=params['symbol'];ident=1+sum(o['symbol']==symbol for o in self.orders.values())
            self.orders[cid]=params|dict(clientOrderId=cid,orderId=ident,origQty=str(filled),executedQty='0',status='NEW',avgPrice='0',updateTime=int(time.time()*1000))
            self.fill(cid);self.orders[cid].update(origQty=str(q),status='EXPIRED');return copy.deepcopy(self.orders[cid])
        return super().request(method,path,params)


class HedgePositionExchange(PositionExchange):
    def __init__(self):super().__init__();self.leg='SHORT'
    def get(self,path,params=None):
        if path.endswith('/dual'):return {'dualSidePosition':True}
        result=super().get(path,params)
        if path.endswith('/accountConfig'):result['dualSidePosition']=True
        if path.endswith('/account'):
            for p in result['positions']:p['positionSide']=self.leg
        if path.endswith('/positionRisk'):
            for p in result:p['positionSide']=self.leg
        return result
    def request(self,method,path,params):
        if method=='POST' and path.endswith('/order') and params['side']==('BUY' if params['positionSide']=='LONG' else 'SELL'):
            self.leg=params['positionSide']
        return super().request(method,path,params)


class SourceCancellationTests(unittest.TestCase):
    def setUp(self):
        from test_cancel_scope_commands import CancelScopeTests
        self.fixture=CancelScopeTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        f=self.fixture
        self.runner,self.session=f.managed(True)
        self.entry=self.session['entry_id']
        target=copy.deepcopy(self.session['plan'])
        target.update(plan_id='reverse-after-cancel',direction='SHORT',stop='81600',
                      targets=[{'price':'78400','fraction':'1'}],
                      expires_at=(datetime.now(timezone.utc)+timedelta(seconds=30)).isoformat())
        target['entry'].update(condition='IMMEDIATE',trigger_price=None)
        created=self.runner.service.create(target,f.owner)
        self.request=dict(schema_version=1,client_command_id='reverse-pending-source',environment='demo',
                          exchange='binance',product='USD-M',account_ref=f.commands.account_ref,operation=REVERSE,
                          scope={'symbol':'BTCUSDT'},parameters=dict(session_id=self.session['id'],
                          next_plan_id=target['plan_id'],next_version=1,next_digest=created['digest'],risk_limits=limits_json()))

    def test_lost_source_cancel_is_reconcilable_without_resending_after_restart(self):
        f=self.fixture
        prepared=f.commands.prepare(self.request)
        f.x.lost_ids.add(self.entry)
        report=f.commands.apply(prepared['command_id'],prepared['digest'],execute=True)
        self.assertEqual(f.x.orders[self.entry]['status'],'CANCELED')
        self.assertEqual([r[0] for r in f.store.db.execute('SELECT state FROM v2_cancellations')],['UNKNOWN'])
        self.assertEqual(len(f.deletes()),1)
        before=list(f.x.calls)
        f.store.close()
        f.store=StateStore(f.path)
        f.commands=ExchangeCommands(f.x,f.store,f.owner)
        resolved=f.commands.reconcile(prepared['command_id'])
        self.assertEqual(report['state'],'UNKNOWN')
        self.assertEqual(report['result']['source_cancel']['delivery_state'],'UNKNOWN')
        self.assertEqual(resolved['state'],'FINAL_WITH_ERRORS')
        self.assertEqual(resolved['result']['source_cancel']['order_status'],'CANCELED')
        self.assertEqual(resolved['result']['source_cancel']['delivery_state'],'UNKNOWN')
        self.assertEqual(f.x.calls,before)
        f.commands.apply(prepared['command_id'],prepared['digest'],execute=True)
        self.assertEqual(f.x.calls,before)

    def test_legacy_unlinked_source_cancel_can_be_reconciled_after_restart(self):
        from agentrader.bot.uncertainty import uncertain_financial

        f=self.fixture
        prepared=f.commands.prepare(self.request)
        f.x.lost_ids.add(self.entry)
        report=f.commands.apply(prepared['command_id'],prepared['digest'],execute=True)
        self.assertEqual(report['state'],'UNKNOWN')
        # The previous implementation did not persist a parent/child link and
        # incorrectly finalized the parent before the terminal read.
        with f.store.db:
            f.store.db.execute('DELETE FROM position_source_cancellations WHERE command_id=?',(prepared['command_id'],))
            f.store.db.execute("UPDATE exchange_commands SET state='NOT_SENT' WHERE command_id=?",(prepared['command_id'],))
            f.store.db.execute("DELETE FROM control WHERE name LIKE 'cancel_account:%'")
        f.store.close();f.store=StateStore(f.path);f.commands=ExchangeCommands(f.x,f.store,f.owner)
        self.assertTrue(uncertain_financial(f.store))
        before=list(f.x.calls)
        self.assertEqual(f.commands.reconcile(prepared['command_id'])['state'],'NOT_SENT')
        self.assertEqual(f.x.calls,before)
        self.assertFalse(uncertain_financial(f.store))

    def test_legacy_unlinked_open_or_wrong_broker_order_remains_uncertain(self):
        from agentrader.bot.uncertainty import uncertain_financial

        f=self.fixture
        prepared=f.commands.prepare(self.request)
        f.x.no_effect_ids.add(self.entry)
        self.assertEqual(f.commands.apply(prepared['command_id'],prepared['digest'],execute=True)['state'],'UNKNOWN')
        with f.store.db:
            f.store.db.execute('DELETE FROM position_source_cancellations WHERE command_id=?',(prepared['command_id'],))
            f.store.db.execute("UPDATE exchange_commands SET state='NOT_SENT' WHERE command_id=?",(prepared['command_id'],))
        before=list(f.x.calls)
        self.assertEqual(f.commands.reconcile(prepared['command_id'])['state'],'NOT_SENT')
        self.assertTrue(uncertain_financial(f.store))
        f.x.orders[self.entry]['status']='CANCELED'
        f.x.orders[self.entry]['orderId']+=100
        with self.assertRaisesRegex(ValueError,'kanıtı'):
            f.commands.reconcile(prepared['command_id'])
        self.assertTrue(uncertain_financial(f.store))
        self.assertEqual(f.x.calls,before)

    def test_legacy_unlinked_cancel_rejects_different_api_key_binding(self):
        from agentrader.bot.uncertainty import uncertain_financial
        from agentrader.shared.records import digest
        import json

        f=self.fixture
        prepared=f.commands.prepare(self.request)
        f.x.lost_ids.add(self.entry)
        self.assertEqual(f.commands.apply(prepared['command_id'],prepared['digest'],execute=True)['state'],'UNKNOWN')
        journal=digest(json.dumps(['/fapi/v1/order',{'symbol':self.session['symbol'],'origClientOrderId':self.entry}],sort_keys=True))
        with f.store.db:
            f.store.db.execute('DELETE FROM position_source_cancellations WHERE command_id=?',(prepared['command_id'],))
            f.store.db.execute("UPDATE exchange_commands SET state='NOT_SENT' WHERE command_id=?",(prepared['command_id'],))
            f.store.db.execute("UPDATE control SET value='different-key' WHERE name=?",('cancel_account:'+journal,))
        before=list(f.x.calls)
        with self.assertRaisesRegex(ValueError,'API anahtarına'):
            f.commands.reconcile(prepared['command_id'])
        self.assertTrue(uncertain_financial(f.store))
        self.assertEqual(f.x.calls,before)

    def test_expired_target_at_first_delete_is_definitely_not_sent(self):
        f=self.fixture
        prepared=f.commands.prepare(self.request)
        cancel=SingleRunner._cancel
        uptime=[clocks.continuous_time()]

        def expire_then_cancel(runner,*args,**kwargs):
            uptime[0]+=31
            return cancel(runner,*args,**kwargs)

        before=list(f.x.calls)
        with (patch.object(clocks,'continuous_time',side_effect=lambda:uptime[0]),
              patch.object(SingleRunner,'_cancel',expire_then_cancel)):
            report=f.commands.apply(prepared['command_id'],prepared['digest'],execute=True)
        self.assertEqual(report['state'],'NOT_SENT')
        self.assertEqual(report['result']['source_cancel']['delivery_state'],'NOT_SENT')
        self.assertEqual(f.x.calls,before)
        self.assertEqual(f.x.orders[self.entry]['status'],'NEW')

    def test_acknowledged_cancel_without_position_close_is_final_with_errors(self):
        f=self.fixture
        before=len(f.x.calls)
        _,report=f.execute(self.request)
        self.assertEqual(report['state'],'FINAL_WITH_ERRORS')
        self.assertEqual(report['result']['source_cancel']['delivery_state'],'ACKNOWLEDGED')
        self.assertEqual(report['result']['source_cancel']['order_status'],'CANCELED')
        self.assertEqual([call[0] for call in f.x.calls[before:]],['DELETE'])

    def test_open_source_order_leaves_reconciliation_pending_without_resend(self):
        f=self.fixture
        f.x.no_effect_ids.add(self.entry)
        prepared,report=f.execute(self.request)
        before=list(f.x.calls)
        self.assertEqual(report['state'],'UNKNOWN')
        observed=f.commands.reconcile(prepared['command_id'])
        self.assertEqual(observed['state'],'UNKNOWN')
        self.assertEqual(observed['result']['source_cancel']['order_status'],'NEW')
        self.assertEqual(f.x.calls,before)

    def test_process_interruption_after_delete_can_be_reconciled_without_resend(self):
        f=self.fixture
        prepared=f.commands.prepare(self.request)
        send=f.x.request

        def delete_then_interrupt(method,path,params):
            result=send(method,path,params)
            if method=='DELETE':raise KeyboardInterrupt
            return result

        with patch.object(f.x,'request',side_effect=delete_then_interrupt), self.assertRaises(KeyboardInterrupt):
            f.commands.apply(prepared['command_id'],prepared['digest'],execute=True)
        self.assertEqual(f.commands.show(prepared['command_id'])['state'],'SUBMITTING')
        self.assertEqual([r[0] for r in f.store.db.execute('SELECT state FROM v2_cancellations')],['SUBMITTING'])
        f.store.close()
        f.store=StateStore(f.path)
        f.commands=ExchangeCommands(f.x,f.store,f.owner)
        report=f.commands.reconcile(prepared['command_id'])
        self.assertEqual(report['state'],'FINAL_WITH_ERRORS')
        self.assertEqual(report['result']['source_cancel']['order_status'],'CANCELED')
        self.assertEqual(len(f.deletes()),1)
        self.assertEqual(f.store.db.execute('SELECT state FROM risk_reservations WHERE reservation_id=?',
                                            (self.session['id'],)).fetchone()[0],'COMMITTED')

    def test_source_cancel_intent_transaction_failure_rolls_back_before_delete(self):
        import sqlite3

        f=self.fixture
        prepared=f.commands.prepare(self.request)
        f.store.db.execute("""CREATE TEMP TRIGGER interrupt_source_link
            BEFORE INSERT ON position_source_cancellations
            BEGIN SELECT RAISE(ABORT,'interrupt intent'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError,'interrupt intent'):
            f.commands.apply(prepared['command_id'],prepared['digest'],execute=True)
        f.store.close();f.store=StateStore(f.path);f.commands=ExchangeCommands(f.x,f.store,f.owner)
        self.assertEqual(f.store.db.execute('SELECT count(*) FROM v2_cancellations').fetchone()[0],0)
        self.assertEqual(f.store.db.execute('SELECT count(*) FROM position_source_cancellations').fetchone()[0],0)
        self.assertEqual(f.commands.show(prepared['command_id'])['state'],'SUBMITTING')
        self.assertEqual(f.store.db.execute('SELECT state FROM risk_reservations WHERE reservation_id=?',
                                            (self.session['id'],)).fetchone()[0],'COMMITTED')
        before=list(f.x.calls)
        self.assertEqual(f.commands.reconcile(prepared['command_id'])['state'],'NOT_SENT')
        self.assertEqual(f.x.calls,before)

    def test_source_cancel_after_intent_commit_before_delete_remains_unknown(self):
        f=self.fixture
        prepared=f.commands.prepare(self.request)
        original=f.x.request
        def interrupt_before_delete(method,path,params):
            if method=='DELETE':raise KeyboardInterrupt
            return original(method,path,params)
        with patch.object(f.x,'request',side_effect=interrupt_before_delete),self.assertRaises(KeyboardInterrupt):
            f.commands.apply(prepared['command_id'],prepared['digest'],execute=True)
        f.store.close();f.store=StateStore(f.path);f.commands=ExchangeCommands(f.x,f.store,f.owner)
        self.assertEqual(f.commands.show(prepared['command_id'])['state'],'SUBMITTING')
        self.assertEqual(f.store.db.execute('SELECT state FROM v2_cancellations').fetchone()[0],'SUBMITTING')
        self.assertEqual(f.store.db.execute('SELECT delivery_state FROM position_source_cancellations').fetchone()[0],'SUBMITTING')
        self.assertEqual(f.store.db.execute('SELECT state FROM risk_reservations WHERE reservation_id=?',
                                            (self.session['id'],)).fetchone()[0],'COMMITTED')
        before=list(f.x.calls)
        self.assertEqual(f.commands.reconcile(prepared['command_id'])['state'],'UNKNOWN')
        self.assertEqual(f.x.calls,before)

    def test_source_cancel_reconcile_interruption_before_and_after_commit(self):
        import sqlite3

        f=self.fixture
        prepared=f.commands.prepare(self.request)
        f.x.lost_ids.add(self.entry)
        self.assertEqual(f.commands.apply(prepared['command_id'],prepared['digest'],execute=True)['state'],'UNKNOWN')
        f.store.db.execute("""CREATE TEMP TRIGGER interrupt_terminal_observation
            BEFORE UPDATE OF state ON v2_cancellations WHEN NEW.state='TERMINAL_OBSERVED'
            BEGIN SELECT RAISE(ABORT,'interrupt reconcile'); END""")
        before=list(f.x.calls)
        with self.assertRaisesRegex(sqlite3.IntegrityError,'interrupt reconcile'):
            f.commands.reconcile(prepared['command_id'])
        f.store.close();f.store=StateStore(f.path);f.commands=ExchangeCommands(f.x,f.store,f.owner)
        self.assertEqual(f.store.db.execute('SELECT state FROM v2_cancellations').fetchone()[0],'UNKNOWN')
        self.assertEqual(f.commands.show(prepared['command_id'])['state'],'UNKNOWN')
        self.assertEqual(f.store.db.execute('SELECT state FROM risk_reservations WHERE reservation_id=?',
                                            (self.session['id'],)).fetchone()[0],'COMMITTED')
        with patch.object(f.commands,'_finish',side_effect=KeyboardInterrupt),self.assertRaises(KeyboardInterrupt):
            f.commands.reconcile(prepared['command_id'])
        f.store.close();f.store=StateStore(f.path);f.commands=ExchangeCommands(f.x,f.store,f.owner)
        self.assertEqual(f.store.db.execute('SELECT state FROM v2_cancellations').fetchone()[0],'TERMINAL_OBSERVED')
        self.assertEqual(f.commands.show(prepared['command_id'])['state'],'UNKNOWN')
        self.assertEqual(f.commands.reconcile(prepared['command_id'])['state'],'FINAL_WITH_ERRORS')
        self.assertEqual(f.commands.reconcile(prepared['command_id'])['state'],'FINAL_WITH_ERRORS')
        self.assertEqual(f.store.db.execute('SELECT state FROM risk_reservations WHERE reservation_id=?',
                                            (self.session['id'],)).fetchone()[0],'COMMITTED')
        self.assertEqual(f.x.calls,before)

    def test_target_expiry_after_acknowledged_delete_keeps_original_partial_fill(self):
        f=self.fixture
        order=f.x.orders[self.entry]
        quantity=order['origQty']
        order['origQty']='0.0003'
        f.x.fill(self.entry)
        order.update(origQty=quantity,status='PARTIALLY_FILLED')
        prepared=f.commands.prepare(self.request)
        uptime=[clocks.continuous_time()]
        send=f.x.request

        def cancel_then_expire(method,path,params):
            result=send(method,path,params)
            if method=='DELETE':uptime[0]+=31
            return result

        before=len(f.x.calls)
        with (patch.object(clocks,'continuous_time',side_effect=lambda:uptime[0]),
              patch.object(f.x,'request',side_effect=cancel_then_expire)):
            result=f.commands.apply(prepared['command_id'],prepared['digest'],execute=True)
        self.assertEqual(result['state'],'FINAL_WITH_ERRORS')
        self.assertEqual(result['result']['source_cancel']['order_status'],'CANCELED')
        self.assertEqual(f.x.amounts['BTCUSDT'],number('0.0003'))
        self.assertEqual(self.runner.book.state(self.session['id']),'COMMITTED')
        self.assertEqual([call[0] for call in f.x.calls[before:]],['DELETE'])


class PositionCommandTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.path=Path(self.folder.name)/'state.db';self.store=StateStore(self.path)
        self.owner='local:position';self.service=PlanService(self.store,self.owner);self.x=PositionExchange()
        self.plan=plan_v2();self.plan['entry'].update(condition='IMMEDIATE',trigger_price=None)
        created=self.service.create(self.plan,self.owner);self.service.authorize(self.plan['plan_id'],1,created['authorization_token'],'approve',self.owner)
        self.limits=replace(RiskLimits(),max_notional=Decimal('200'));self.runner=SingleRunner(self.service,self.x,self.limits)
        self.sid=self.runner.open(self.plan['plan_id'],1,True)['session_id'];self.commands=ExchangeCommands(self.x,self.store,self.owner)
    def tearDown(self):self.store.close();self.folder.cleanup()
    def request(self,op=REDUCE,key='change'):
        p={'session_id':self.sid}
        if op==REDUCE:p['reduction']={'kind':'PERCENT','value':'25'}
        if op==INCREASE:p.update(quantity='0.0007',price_floor='79900',price_ceiling='80100',risk_limits=limits_json())
        if op==REVERSE:
            row=self.service.show('reverse-plan',1);p.update(next_plan_id='reverse-plan',next_version=1,next_digest=row['digest'],risk_limits=limits_json())
        return dict(schema_version=1,client_command_id=key,environment='demo',exchange='binance',product='USD-M',account_ref=self.commands.account_ref,
                    operation=op,scope={'symbol':'BTCUSDT'},parameters=p)
    def execute(self,op=REDUCE,key='change',request=None):
        p=self.commands.prepare(request or self.request(op,key));return p,self.commands.apply(p['command_id'],p['digest'],execute=True)
    def assert_long(self, quantity):
        self.assertEqual(self.x.amounts['BTCUSDT'], number(quantity))
        self.assertEqual(self.runner.book.state(self.sid), 'COMMITTED')
        active = self.x.get('/fapi/v1/openAlgoOrders', {'symbol': 'BTCUSDT'})
        self.assertCountEqual([(a['type'], a['side'], number(a['triggerPrice'])) for a in active],
                              [('STOP_MARKET', 'SELL', 78400), ('TAKE_PROFIT_MARKET', 'SELL', 81600)])

    def changes(self):return [p for m,path,p in self.x.calls if m=='POST' and path.endswith('/order') and p['newClientOrderId'].startswith('agt-pos-')]
    def next_plan(self,*,expires_at=None):
        plan=copy.deepcopy(self.plan);plan.update(plan_id='reverse-plan',direction='SHORT',stop='81600',targets=[{'price':'78400','fraction':'1'}])
        if expires_at is not None:plan['expires_at']=expires_at
        return self.service.create(plan,self.owner)
    def test_percentage_reduction_is_quantized_and_preserves_protection(self):
        p,r=self.execute();self.assertEqual(r['state'],'APPLIED');self.assertEqual(number(r['result']['filled_quantity']),number('.0001'))
        self.assertEqual(number(r['result']['remaining_quantity']),number('.0006'));self.assertEqual(self.runner.book.state(self.sid),'COMMITTED')
        self.assertEqual(self.runner.manage(self.sid,True)['state'],'MANAGING')
        self.assertEqual(sum(a['algoStatus']=='NEW' for a in self.x.algos.values()),2)
        self.assert_long('.0006')

    def test_exact_reduce_and_duplicate_never_repeat(self):
        req=self.request();req['parameters']['reduction']={'kind':'QUANTITY','value':'.0002'};p,r=self.execute(request=req)
        self.assertEqual(r['state'],'APPLIED');self.assertEqual(self.x.amounts['BTCUSDT'],number('.0005'))
        self.commands.apply(p['command_id'],p['digest'],execute=True);self.commands.reconcile(p['command_id']);self.assertEqual(len(self.changes()),1)
        self.assert_long('.0005')

    def test_close_releases_only_after_flat_and_terminal_protection(self):
        self.check_full_close(lost=False)

    def test_lost_close_reopens_without_another_sale(self):
        self.check_full_close(lost=True)

    def check_full_close(self, *, lost):
        original = {a['clientAlgoId'] for a in self.x.get('/fapi/v1/openAlgoOrders')}
        self.assertEqual(len(original), 2)
        start = len(self.x.calls)
        self.x.lost = lost
        prepared, receipt = self.execute(CLOSE)
        cid = prepared['command_id']
        method, path, sale = self.x.calls[start]
        self.assertEqual((method, path, sale['symbol'], sale['side'], sale['type'], sale['quantity'], sale['reduceOnly']),
                         ('POST', '/fapi/v1/order', 'BTCUSDT', 'SELL', 'MARKET', '0.0007', 'true'))
        child = self.x.orders[sale['newClientOrderId']]['orderId']
        if lost:
            self.assertEqual(len(self.x.calls), start + 1)
            self.assertEqual(self.runner.book.state(self.sid), 'COMMITTED')
            self.assertEqual((receipt['state'], receipt['close_phase']), ('UNKNOWN', 'FULL_FILL'))
            self.assertIs(receipt['result']['automatic_resend'], False)
            self.assertEqual(receipt['result']['child_order_id'], child)
            self.assertEqual(self.x.amounts['BTCUSDT'], 0)
            self.assertEqual({a['clientAlgoId'] for a in self.x.get('/fapi/v1/openAlgoOrders')}, original)
            self.reopen_execution()
            replay = self.commands.apply(cid, prepared['digest'], execute=True)
            self.assertEqual((replay['duplicate'], replay['state']), (True, 'UNKNOWN'))
            self.assertEqual(self.commands.reconcile(cid)['state'], 'UNKNOWN')
            self.assertEqual(len(self.x.calls), start + 1)
            self.assertEqual(self.runner.book.state(self.sid), 'COMMITTED')
            self.assertEqual(self.runner.manage(self.sid, True)['state'], 'CLOSED')
            receipt = self.commands.reconcile(cid)
        self.assertEqual(receipt['result']['child_order_id'], child)
        self.assertIs(receipt['result']['automatic_resend'], False)
        self.assertCountEqual([(m, path, p.get('clientAlgoId')) for m, path, p in self.x.calls[start+1:]],
                              [('DELETE', '/fapi/v1/algoOrder', key) for key in original])
        self.assertEqual(receipt['state'], 'APPLIED')
        self.assertEqual(receipt['result']['source_plan_state'], 'CLOSED')
        self.assertEqual(self.x.amounts['BTCUSDT'], 0)
        self.assertEqual(self.runner.book.state(self.sid), 'RELEASED')
        self.assertEqual(set(self.x.algos), original)
        self.assertTrue(all(a['algoStatus'] == 'CANCELED' for a in self.x.algos.values()))
        self.assertEqual(self.x.get('/fapi/v1/openOrders'), [])
        self.assertEqual(len(self.changes()), 1)
        writes = list(self.x.calls)
        self.commands.apply(prepared['command_id'], prepared['digest'], execute=True)
        self.assertEqual(self.x.calls, writes)

    def test_unsent_cleanup_keeps_reservation_until_next_observation(self):
        from agentrader.shared.errors import LocalRateLimit
        from agentrader.shared.mutation_deadline import MutationDeadlineExpired
        send=self.x.request
        failures=iter([MutationDeadlineExpired(),LocalRateLimit('quota',delivery_status='NOT_SENT')])
        def blocked(method,path,params):
            if method=='DELETE':raise next(failures)
            return send(method,path,params)
        with patch.object(self.x,'request',blocked):
            prepared,receipt=self.execute(CLOSE)
            self.assertEqual(self.runner.manage(self.sid,True)['state'],'CLEANUP_REQUIRED')
        self.assertEqual((receipt['state'],self.runner.book.state(self.sid)),('UNKNOWN','COMMITTED'))
        self.assertIsNone(self.store.halt_reason())
        self.assertEqual(self.runner.manage(self.sid,True)['state'],'CLOSED')
        self.assertEqual(self.commands.reconcile(prepared['command_id'])['state'],'APPLIED')
        self.assertEqual((len(self.changes()),self.runner.book.state(self.sid)),(1,'RELEASED'))

    def test_worker_recovers_close_receipt_after_terminal_commit(self):
        from agentrader.application.bot_engine import BotEngine
        from agentrader.application.bot_worker import run_bot_worker
        from agentrader.application.settings import WebSettings

        self.limits = replace(self.limits, max_notional=Decimal('300'), max_positions=2)
        self.runner = SingleRunner(self.service, self.x, self.limits)
        peer = plan_v2()
        peer.update(plan_id='ethusdt', symbol='ETHUSDT')
        peer['entry'].update(condition='IMMEDIATE', trigger_price=None)
        created = self.service.create(peer, self.owner)
        self.service.authorize(peer['plan_id'], 1, created['authorization_token'], 'approve', self.owner)
        eth = self.runner.open(peer['plan_id'], 1, True)['session_id']
        prepared = self.commands.prepare(self.request(CLOSE))
        receipt = self.commands.apply(prepared['command_id'],prepared['digest'],execute=True,defer_close_cleanup=True)
        self.assertEqual((receipt['state'],receipt['close_phase']), ('UNKNOWN','FULL_FILL'))
        self.assertEqual(self.runner.book.state(self.sid), 'COMMITTED')
        with patch.object(self.x,'get',wraps=self.x.get) as reads:
            self.assertEqual(self.runner.manage(self.sid,True)['state'],'CLOSED')
        # One bound sale observation before cleanup, one fresh observation after it.
        child=self.changes()[0]['newClientOrderId']
        self.assertEqual(sum(call.args[0]=='/fapi/v1/order' and call.args[1].get('origClientOrderId')==child
                             for call in reads.call_args_list),2)
        self.assertEqual(sum(call.args[0]=='/fapi/v1/userTrades' and call.args[1]['symbol']=='BTCUSDT'
                             for call in reads.call_args_list),2)
        self.assertEqual(self.runner.book.state(self.sid), 'RELEASED')
        writes = list(self.x.calls)
        # Quota pressure on the peer must neither clear UNKNOWN nor pause monitoring.
        from agentrader.shared.errors import LocalRateLimit
        self.x.mutation_sequence = len(writes)
        with patch.object(self.x,'get',side_effect=LocalRateLimit('quota',delivery_status='NOT_SENT')):
            self.assertEqual(self.runner.manage(eth,True)['state'],'MONITOR_BUDGET_DEFERRED')
        self.assertIsNone(self.store.halt_reason())
        self.assertEqual(self.commands.show(prepared['command_id'])['state'],'UNKNOWN')
        self.assertEqual(self.runner.book.state(eth),'COMMITTED')
        self.reopen_execution()
        settings = WebSettings(application_database=self.path.with_name('web.db'), execution_database=self.path,
                               market_database=self.path.with_name('market.db'), owner=self.owner,
                               token='t'*40, bot_enabled=True)
        @contextmanager
        def factory(settings):
            yield BotEngine(settings, self.x, self.store, self.limits)

        # A released reservation alone cannot prove the result of this child.
        read = self.x.get
        def missing_child(path, params=None):
            if path == '/fapi/v1/order' and params['symbol'] == 'BTCUSDT':
                raise ExchangeError('missing', -2013, 400, delivery_status='READ_FAILED')
            return read(path, params)

        with patch.object(self.x, 'get', side_effect=missing_child):
            run_bot_worker(settings, execute=True, once=True, factory=factory)
        unresolved = self.commands.show(prepared['command_id'])
        self.assertEqual((unresolved['state'], unresolved['close_phase']), ('UNKNOWN', 'UNRESOLVED_CHILD'))
        self.assertEqual(self.x.calls, writes)
        run_bot_worker(settings, execute=True, once=True, factory=factory)
        result = self.commands.show(prepared['command_id'])
        self.assertEqual((result['state'], result['result']['phase']), ('APPLIED', 'FULL_FILL'))
        self.assertTrue(self.store.active_session(eth))
        self.assertEqual(self.x.calls, writes)

    def test_halted_close_requires_broker_absence_for_definitely_unsent_stop(self):
        import json

        session=self.store.active_session(self.sid)
        # Model a stop that never reached the broker, with an otherwise owned fill.
        stop=session['protections'][0]['params']['clientAlgoId']
        self.store.halt('new entries blocked')
        with self.store.db:
            self.store.db.execute('DELETE FROM single_protection_evidence WHERE session_id=?',(self.sid,))
        self.store.update(stop,'REJECTED',{'delivery_status':'NOT_SENT'})
        del self.x.algos[stop]
        get=self.x.get

        def get_with_absence(path,params=None):
            if path=='/fapi/v1/algoOrder' and params['clientAlgoId']==stop:
                raise ExchangeError('not found',-2013,400,delivery_status='READ_FAILED')
            return get(path,params)

        with patch.object(self.x,'get',side_effect=get_with_absence) as reads:
            _,result=self.execute(CLOSE,'safe-close')
        self.assertEqual(result['state'],'APPLIED',result)
        self.assertEqual(self.x.amounts['BTCUSDT'],0)
        self.assertEqual(self.store.halt_reason(),'new entries blocked')
        self.assertEqual(json.loads(self.store.intent(stop)['response']),{'delivery_status':'NOT_SENT'})
        self.assertTrue(any(call.args[0]=='/fapi/v1/openAlgoOrders' for call in reads.call_args_list))

    def test_halted_close_refuses_contradictory_unsent_stop(self):
        stop=self.store.active_session(self.sid)['protections'][0]['params']['clientAlgoId']
        self.store.halt('new entries blocked')
        self.store.update(stop,'REJECTED',{'delivery_status':'NOT_SENT'})
        _,result=self.execute(CLOSE,'conflicting-close')
        self.assertEqual(result['state'],'NOT_SENT')
        self.assertEqual(self.changes(),[])
    def test_close_batches_retired_target_absence_and_blocks_reappearing_target(self):
        session = self.store.active_session(self.sid)
        target = session['protections'][1]
        original = self.x.algos.pop(target['params']['clientAlgoId'])
        with self.store.db:
            self.store.db.execute('DELETE FROM single_protection_evidence WHERE session_id=?', (self.sid,))
        retired = []
        for index in range(18):
            cid = target['params']['clientAlgoId']
            if not self.store.intent(cid):
                self.assertTrue(self.store.reserve(cid, target['path'], target['params']))
            self.runner._protection_journal(session).record_delivery(target, 'REJECTED', {'delivery_status':'NOT_SENT'})
            if index < 17:
                retired.append(cid)
                target = self.runner._fresh_restore_protection(session, 1, target, absence_verified=True)

        read = self.x.get
        def get(path, params=None):
            if path.endswith('/algoOrder') and params['clientAlgoId'] == cid:
                raise ExchangeError('missing', -2013, 400, delivery_status='READ_FAILED')
            return read(path, params)

        self.x.algos[retired[0]] = original
        with patch.object(self.x, 'get', side_effect=get) as reads:
            _, result = self.execute(CLOSE, 'retired-conflict')
        self.assertEqual(result['state'], 'NOT_SENT')
        self.assertFalse(self.changes())
        self.assertFalse(any(c.args[0].endswith('/algoOrder') and c.args[1]['clientAlgoId'] in retired
                             for c in reads.call_args_list))
        self.assertTrue(self.runner._protection_journal(session).order(retired[0])['unresolved'])

    def test_increase_uses_separate_authority_and_risk_envelope(self):
        before=self.service.show(self.plan['plan_id'],1)['digest'];_,r=self.execute(INCREASE)
        self.assertEqual(r['state'],'APPLIED');self.assertEqual(self.x.amounts['BTCUSDT'],number('.0014'))
        self.assertEqual(self.service.show(self.plan['plan_id'],1)['digest'],before)
        self.assertFalse(self.service.show(self.plan['plan_id'],1)['plan']['management']['allow_scale_in'])
        self.assertEqual(self.runner.manage(self.sid,True)['state'],'MANAGING')
        import json
        row=self.store.db.execute('SELECT * FROM risk_reservations WHERE reservation_id=?',(self.sid,)).fetchone()
        self.assertEqual(len(self.runner.book._effective_exposures(self.store.db,row,json.loads(row['body']))),2)
    def test_insufficient_added_risk_budget_sends_nothing(self):
        req=self.request(INCREASE);req['parameters']['risk_limits']=limits_json('100');_,r=self.execute(request=req)
        self.assertEqual(r['state'],'NOT_SENT');self.assertEqual(self.changes(),[])
        self.assert_long('.0007')

    def test_increase_reject_keeps_original_risk_and_does_not_retry(self):
        self.x.reject_change=True;p,r=self.execute(INCREASE);self.assertEqual(r['state'],'REJECTED')
        self.assertEqual(self.x.amounts['BTCUSDT'],number('.0007'));self.commands.apply(p['command_id'],p['digest'],execute=True)
        self.assertEqual(len(self.changes()),1);self.assertEqual(self.runner.manage(self.sid,True)['state'],'MANAGING')
        self.assert_long('.0007')

    def test_lost_increase_response_queries_without_new_post(self):
        self.x.lost=True;p,r=self.execute(INCREASE);self.assertEqual(r['state'],'APPLIED')
        self.commands.apply(p['command_id'],p['digest'],execute=True);self.assertEqual(len(self.changes()),1)
        self.assertEqual(self.runner.manage(self.sid,True)['state'],'MANAGING')
        self.assert_long('.0014')

    def test_partial_increase_is_explicit_and_reservation_is_retained(self):
        self.x.partial_change=True;_,r=self.execute(INCREASE);self.assertEqual(r['state'],'APPLIED');self.assertEqual(r['result']['phase'],'PARTIAL_FILL')
        self.assertEqual(self.x.amounts['BTCUSDT'],number('.0010'));self.assertEqual(self.runner.book.state(self.sid),'COMMITTED')
        self.assert_long('.0010')

    def test_expired_reduction_with_no_fill_does_not_claim_application(self):
        def expired(cid):
            self.x.orders[cid].update(status='EXPIRED', updateTime=int(time.time()*1000))
        original = self.x.amounts['BTCUSDT']
        with patch.object(self.x,'fill',side_effect=expired):
            for op in (REDUCE,CLOSE):
                with self.subTest(op=op):
                    _, result = self.execute(op,key='empty-'+op)
                    self.assertEqual((result['state'],result['result']['phase']),('FINAL_WITH_ERRORS','NO_FILL'))
                    self.assertEqual(self.x.amounts['BTCUSDT'],original)
                    self.assertEqual(self.runner.book.state(self.sid),'COMMITTED')
        self.assert_long('.0007')

    def test_partial_close_is_not_reported_as_closed(self):
        self.x.partial_change=True;_,r=self.execute(CLOSE);self.assertEqual(r['result']['source_plan_state'],'MANAGING')
        self.assertEqual((r['state'], r['close_phase']), ('FINAL_WITH_ERRORS', 'POSITION_REMAINS'))
        self.assertGreater(number(r['result']['remaining_quantity']),0);self.assertEqual(self.runner.book.state(self.sid),'COMMITTED')
        self.assert_long('.0004')
        self.assertEqual(number(r['result']['remaining_quantity']), self.x.amounts['BTCUSDT'])

    def _pending_manual_reduction(self):
        send = self.x.request
        def pending(method, path, params):
            reply = send(method, path, params)
            cid = params.get('newClientOrderId', '')
            if cid.startswith('agt-pos-'):
                self.x.orders[cid]['status'] = reply['status'] = 'PARTIALLY_FILLED'
            return reply
        self.x.partial_change = True
        self.x.request = pending
        request = self.request(REDUCE)
        request['parameters']['reduction'] = {'kind':'QUANTITY','value':'0.0004'}
        start = len(self.x.calls)
        prepared, result = self.execute(request=request)
        self.assertEqual([m for m,_,_ in self.x.calls[start:]], ['POST'])
        self.assertEqual(result['state'],'UNKNOWN')
        self.assertIsNone(self.commands.pending_reduction('',closed_only=True))
        cid = self.commands.pending_reduction('')
        self.assertEqual(cid,prepared['command_id'])
        return cid, start, self.x.orders[self.changes()[0]['newClientOrderId']]

    def test_active_manual_reduction_settles_without_cancel_or_new_sale(self):
        cid, start, child = self._pending_manual_reduction()
        before = self.store.db.execute("SELECT count(*) FROM events WHERE event='exchange_command_state'").fetchone()[0]
        self.assertEqual(self.commands.reconcile(cid)['state'],'UNKNOWN')
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM events WHERE event='exchange_command_state'").fetchone()[0], before)
        child.update(status='EXPIRED',updateTime=child['updateTime']+1)
        resolved = self.commands.reconcile(cid)
        self.assertEqual((resolved['state'],resolved['result']['phase']),('APPLIED','PARTIAL_FILL'))
        self.assertIsNone(self.commands.pending_reduction(''))
        self.assertEqual([m for m,_,_ in self.x.calls[start:]], ['POST'])
        self.assertEqual(self.runner.book.state(self.sid),'COMMITTED')

    def test_plan_exit_during_manual_reduction_uses_only_the_difference(self):
        cid, start, child = self._pending_manual_reduction()
        self.x.prices['BTCUSDT'] = '77000'
        self.x.partial_change = False
        runner = SingleRunner(self.service, self.x, self.limits)
        self.assertEqual(runner.manage(self.sid, True)['state'],'EXIT_SUBMITTED')
        self.assertEqual(self.x.amounts['BTCUSDT'],number('0.0002'))
        self.assertEqual(runner.manage(self.sid, True)['state'],'EXIT_REQUIRED')
        self.assertEqual([(m,number(p['quantity'])) for m,_,p in self.x.calls[start:]],
                         [('POST',number('0.0004')),('POST',number('0.0003'))])
        child.update(status='EXPIRED',updateTime=child['updateTime']+1)
        self.assertEqual(self.commands.reconcile(cid)['result']['phase'],'PARTIAL_FILL')
        self.assertEqual(runner.manage(self.sid, True)['state'],'EXIT_SUBMITTED')
        self.assertEqual(number(self.x.calls[-1][2]['quantity']),number('0.0002'))
        runner.manage(self.sid,True)
        self.assertEqual(self.x.amounts['BTCUSDT'],0)
        self.assertEqual(runner.book.state(self.sid),'RELEASED')
    def test_reverse_closes_before_authorizing_new_direction(self):
        self.next_plan();_,r=self.execute(REVERSE);self.assertEqual(r['state'],'APPLIED',r)
        self.assertEqual(r['result']['source_plan_state'],'CLOSED');self.assertEqual(r['result']['next_plan_state'],'MANAGING')
        self.assertEqual(number(r['result']['remaining_quantity']),0)
        self.assertLess(self.x.amounts['BTCUSDT'],0);self.assertEqual(self.runner.book.state(self.sid),'RELEASED')
        new, = self.store.sessions()
        self.assertNotEqual(new['id'], self.sid)
        self.assertEqual(self.runner.book.state(new['id']), 'COMMITTED')
        self.assertCountEqual([a['clientAlgoId'] for a in self.x.get('/fapi/v1/openAlgoOrders')],
                              [p['params']['clientAlgoId'] for p in new['protections']])
        self.assertEqual(len(new['protections']), 2)

    def test_reverse_owns_new_fills_when_previous_close_has_same_timestamp(self):
        import json

        self.x.supports_trade_cursor=True
        self.next_plan()
        instant=time.time()+.2
        with fixed_trade_clock(instant):
            _,report=self.execute(REVERSE)
        result=report['result']
        source=self.store.active_session(self.sid)
        target=self.store.active_session(result['next_session_id'])
        close=next(t for t in self.x.trades if t['orderId']==result['child_order_id'])
        target_order=self.x.orders[target['entry_id']]
        opening=next(t for t in self.x.trades if t['orderId']==target_order['orderId'])
        self.assertIsNone(source)
        self.assertEqual(close['time'],opening['time'])
        self.assertEqual(close['time'],target['started_ms'])
        self.assertNotEqual(close['orderId'],opening['orderId'])
        self.assertLess(close['id'],opening['id'])
        self.assertEqual(close['qty'],result['filled_quantity'])
        self.assertEqual(self.x.amounts['BTCUSDT'],-number(opening['qty']))
        self.assertEqual(self.store.intent(target['entry_id'])['state'],'FILLED')
        checkpoint=self.store.db.execute('SELECT body FROM session_trade_checkpoints WHERE session_id=?',(target['id'],)).fetchone()
        trades=json.loads(checkpoint['body'])['trades']
        self.assertEqual([t['id'] for t in trades],[close['id'],opening['id']])
        self.assertEqual(report['state'],'APPLIED',result)
        self.assertEqual(result['source_plan_state'],'CLOSED')
        self.assertEqual(result['next_plan_state'],'MANAGING')
        self.assertEqual(self.runner.book.state(self.sid),'RELEASED')
        self.assertEqual(self.runner.book.state(target['id']),'COMMITTED')
        self.assertEqual(set(p['params']['clientAlgoId'] for p in target['protections']),
                         {cid for cid,a in self.x.algos.items() if a['algoStatus']=='NEW'})
        previous=next(s for s in self.store.sessions(False) if s['id']==self.sid)
        self.assertIn(str(close['id']),previous['closed_trade_proof']['trades'])
        self.assertNotIn(str(opening['id']),previous['closed_trade_proof']['trades'])

    def split_reverse(self):
        self.x.supports_trade_cursor=True
        self.x.partial_next=True
        self.next_plan()
        instant=time.time()+.2
        send=self.x.request

        def split_opening(method,path,params):
            response=send(method,path,params)
            if method=='POST' and path=='/fapi/v1/order' and params['side']=='SELL' and 'reduceOnly' not in params:
                fill=self.x.trades[-1]
                self.x.trades.append(dict(fill,id=fill['id']+1,qty='0.0002'))
                fill['qty']='0.0001'
            return response

        with fixed_trade_clock(instant),patch.object(self.x,'request',side_effect=split_opening):
            prepared,report=self.execute(REVERSE)
        return instant,prepared,report

    def reopen_execution(self):
        self.store.close()
        self.store=StateStore(self.path)
        self.service=PlanService(self.store,self.owner)
        self.runner=SingleRunner(self.service,self.x,self.limits)
        self.commands=ExchangeCommands(self.x,self.store,self.owner)

    def test_partial_reverse_keeps_two_new_fills_and_protection_after_reopen(self):
        import json
        instant,prepared,report=self.split_reverse()
        self.assertEqual(report['state'],'APPLIED',report)
        self.assertEqual(report['result']['phase'],'REVERSED_PARTIAL')
        self.assertEqual(self.x.amounts['BTCUSDT'],number('-0.0003'))
        target=report['result']['next_session_id']
        self.reopen_execution()
        before=list(self.x.calls)
        with fixed_trade_clock(instant):
            self.assertEqual(self.runner.manage(target,True)['state'],'MANAGING')
            self.assertEqual(self.commands.reconcile(prepared['command_id'])['state'],'APPLIED')
        self.assertEqual(self.x.calls,before)
        self.assertEqual(self.runner.book.state(target),'COMMITTED')
        self.assertEqual(sum(a['algoStatus']=='NEW' for a in self.x.algos.values()),2)
        raw=json.loads(self.store.db.execute('SELECT body FROM session_trade_checkpoints WHERE session_id=?',
                                             (target,)).fetchone()[0])['trades']
        self.assertEqual([t['id'] for t in raw],[2,3,4])
        self.assertEqual([t['qty'] for t in raw[1:]],['0.0001','0.0002'])

    def test_guardian_read_resumes_trade_cursor_after_overlapping_reverse(self):
        from agentrader.bot.recovery_guardian import RecoveryExchange

        self.x.supports_trade_cursor=True
        self.next_plan()
        instant=time.time()+.2
        with fixed_trade_clock(instant):
            _,report=self.execute(REVERSE)
        self.assertEqual(report['state'],'APPLIED',report)
        sid=report['result']['next_session_id']
        recovery=RecoveryExchange(self.x,self.store,sid,False)
        runner=SingleRunner(self.service,recovery,self.limits)
        calls=list(self.x.calls)
        read=self.x.get
        history_queries=[]

        def record_history(path,params=None):
            if path=='/fapi/v1/userTrades':
                history_queries.append(params)
            return read(path,params)

        with fixed_trade_clock(instant),patch.object(self.x,'get',side_effect=record_history):
            self.assertEqual(runner.manage(sid,False)['state'],'MANAGING')
        self.assertTrue(history_queries)
        self.assertTrue(all(q.get('fromId')==self.x.trades[-1]['id']+1 for q in history_queries))
        self.assertEqual(self.x.calls,calls)

    def test_late_reverse_fill_is_recovered_after_database_reopen(self):
        import json
        from types import SimpleNamespace
        from agentrader.application.bot_worker import monitor

        read=self.x.get
        def delayed_history(path,params=None):
            rows=read(path,params)
            return [t for t in rows if t['id']!=3] if path=='/fapi/v1/userTrades' else rows

        with patch.object(self.x,'get',side_effect=delayed_history):
            instant,prepared,report=self.split_reverse()
        self.assertEqual(report['state'],'UNKNOWN')
        self.assertEqual(report['result']['next_plan_state'],'NEEDS_REVIEW')
        sid=report['result']['next_session_id']
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')
        self.assertFalse(any(a['algoStatus']=='NEW' for a in self.x.algos.values()))
        failed_checkpoint=self.store.db.execute(
            'SELECT body FROM session_trade_checkpoints WHERE session_id=?',(sid,)).fetchone()
        self.reopen_execution()
        before=list(self.x.calls)
        self.x.mutation_sequence=len(before)
        engine=SimpleNamespace(x=self.x,store=self.store,plans=self.service,limits=self.limits,
                               owned_session=self.runner._session)
        with fixed_trade_clock(instant),patch.object(self.x,'get',side_effect=delayed_history):
            monitor(engine,{})
        health=json.loads(self.store.db.execute('SELECT value FROM control WHERE name=?',
                                                ('runtime_health:'+sid,)).fetchone()[0])
        self.assertEqual(health['state'],'MONITOR_TRADE_HISTORY_PENDING')
        self.assertEqual(self.x.calls,before)
        with fixed_trade_clock(instant):
            monitor(engine,{})
            self.assertEqual(self.runner.manage(sid,True)['state'],'MANAGING')
            reconciled=self.commands.reconcile(prepared['command_id'])
        self.assertEqual(reconciled['state'],'APPLIED')
        self.assertIsNone(failed_checkpoint)
        self.assertEqual(self.x.amounts['BTCUSDT'],number('-.0003'))
        protection_calls=self.x.calls[len(before):]
        self.assertEqual([(m,p) for m,p,_ in protection_calls],[('POST','/fapi/v1/algoOrder')]*2)
        self.assertEqual(sum(a['algoStatus']=='NEW' for a in self.x.algos.values()),2)
        self.assertEqual(self.runner.book.state(sid),'COMMITTED')
        raw=json.loads(self.store.db.execute(
            'SELECT body FROM session_trade_checkpoints WHERE session_id=?',(sid,)).fetchone()[0])['trades']
        self.assertEqual([t['id'] for t in raw],[2,3,4])

    def native_stop_fill(self):
        stop=next(a for a in self.x.algos.values() if a['type']=='STOP_MARKET')
        order=self.x.request('POST','/fapi/v1/order',dict(
            newClientOrderId='exchange-native-child',symbol='BTCUSDT',side='SELL',
            positionSide='BOTH',type='MARKET',reduceOnly='true',quantity='0.0007'))
        stop.update(algoStatus='FINISHED', actualOrderId=str(order['orderId']), updateTime=stop['updateTime'] + 1)
        return stop,self.x.trades[-1]

    def test_conditional_child_conflicting_fills_cannot_certify_close(self):
        _,fill=self.native_stop_fill()
        self.x.trades.extend([dict(fill,id=3,side='BUY',qty='0.0001'),
                              dict(fill,id=4,side='SELL',qty='0.0001')])
        self.assertEqual(self.x.amounts['BTCUSDT'],0)
        before=list(self.x.calls)
        with self.assertRaisesRegex(ValueError,'gerçekleşme'):
            self.runner.manage(self.sid,True)
        self.assertEqual(self.x.calls,before)
        self.assertEqual(self.runner.book.state(self.sid),'COMMITTED')
        self.assertNotIn('closed_trade_proof',self.store.active_session(self.sid))
        self.assertNotEqual(self.service.show(self.plan['plan_id'],1)['state'],'CLOSED')

    def test_conditional_child_with_two_fills_can_certify_close(self):
        _,fill=self.native_stop_fill()
        fill['qty']='0.0002'
        self.x.trades.append(dict(fill,id=3,qty='0.0005'))
        self.assertEqual(self.runner.manage(self.sid,True)['state'],'CLOSED')
        self.assertEqual(self.runner.book.state(self.sid),'RELEASED')
        closed,=self.store.sessions(False)
        self.assertEqual(set(closed['closed_trade_proof']['trades']),{'1','2','3'})

    def test_conditional_child_requires_matching_broker_order_before_closing(self):
        from agentrader.bot.history import PendingTradeHistory

        stop,fill=self.native_stop_fill()
        child=self.x.orders['exchange-native-child']
        before=list(self.x.calls)
        # A parent with no child identity keeps reconciliation pending. The
        # later authoritative child identity must be part of a newer observation.
        stop['actualOrderId']=''
        with self.assertRaises(PendingTradeHistory):
            self.runner.manage(self.sid,True)
        stop['actualOrderId']=str(child['orderId'])
        stop['updateTime'] += 1
        for altered,exception,error in (
            (dict(child,orderId=999),ValueError,'kimliği'),
            (dict(child,positionSide='SHORT'),ValueError,'tarafı'),
            (dict(child,status='PARTIALLY_FILLED',origQty='.0008',quantity='0.0008'),ValueError,'terminal'),
            (dict(child,executedQty='.0006',status='CANCELED'),ValueError,'miktarı'),
        ):
            with self.subTest(order=altered):
                read=self.x.get
                def broker(path,params=None):
                    if path=='/fapi/v1/order' and params.get('orderId')==child['orderId']:
                        return altered
                    return read(path,params)
                with patch.object(self.x,'get',side_effect=broker),self.assertRaisesRegex(exception,error):
                    self.runner.manage(self.sid,True)
                self.assertEqual(self.runner.book.state(self.sid),'COMMITTED')
                self.assertNotIn('closed_trade_proof',self.store.active_session(self.sid))
        fill['positionSide']='SHORT'
        with self.assertRaisesRegex(ValueError,'gerçekleşme tarafı'):
            self.runner.manage(self.sid,True)
        self.assertEqual(self.runner.book.state(self.sid),'COMMITTED')
        self.assertNotIn('closed_trade_proof',self.store.active_session(self.sid))
        self.assertEqual(self.x.calls,before)

    def assert_unproven_reverse_overlap(self, alter):
        self.next_plan()
        instant=time.time()+.2
        original=self.x.get

        def read(path,params=None):
            rows=original(path,params)
            if path=='/fapi/v1/userTrades' and self.store.active_session(self.sid) is None:
                return alter(rows)
            return rows

        with fixed_trade_clock(instant),patch.object(self.x,'get',side_effect=read):
            _,report=self.execute(REVERSE)
        self.assertEqual(report['state'],'UNKNOWN')
        self.assertEqual(report['result']['next_plan_state'],'NEEDS_REVIEW')
        self.assertEqual(self.runner.book.state(report['result']['next_session_id']),'COMMITTED')
        self.assertIsNotNone(self.store.halt_reason())

    def test_changed_predecessor_fill_is_not_excluded(self):
        self.assert_unproven_reverse_overlap(lambda rows: [dict(rows[0],qty='0.0001'),*rows[1:]])

    def test_unseen_predecessor_fill_is_not_excluded_by_order_id(self):
        self.assert_unproven_reverse_overlap(lambda rows: [*rows,dict(rows[0],id=rows[-1]['id']+1)])

    def test_foreign_fill_at_boundary_is_not_excluded(self):
        self.assert_unproven_reverse_overlap(lambda rows: [*rows,dict(rows[-1],id=rows[-1]['id']+1,orderId=999)])

    def test_wrong_side_on_known_order_does_not_pass_by_netting(self):
        read=self.x.get

        def mismatched_fills(path,params=None):
            result=read(path,params)
            if path=='/fapi/v1/userTrades':
                fill=result[-1]
                return [*result,dict(fill,id=fill['id']+1,qty='0.0001'),
                        dict(fill,id=fill['id']+2,side='SELL',qty='0.0001')]
            return result

        with patch.object(self.x,'get',side_effect=mismatched_fills):
            with self.assertRaisesRegex(ValueError,'gerçekleşme'):
                self.runner.manage(self.sid,True)
        self.assertEqual(self.runner.book.state(self.sid),'COMMITTED')

    def test_close_trade_proof_rolls_back_together_with_reservation_release(self):
        import sqlite3

        self.store.db.execute("""CREATE TEMP TRIGGER interrupt_closure BEFORE INSERT ON managed_sessions
            WHEN NEW.active=0 BEGIN SELECT RAISE(ABORT,'simulated close failure'); END""")
        try:
            with self.assertRaisesRegex(sqlite3.IntegrityError,'simulated close failure'):
                self.execute(CLOSE)
            self.assertEqual(self.x.amounts['BTCUSDT'],0)
            self.assertEqual(self.runner.book.state(self.sid),'COMMITTED')
            self.assertNotIn('closed_trade_proof',self.store.active_session(self.sid))
        finally:
            self.store.db.execute('DROP TRIGGER interrupt_closure')
        before=list(self.x.calls)
        self.assertEqual(self.runner.manage(self.sid,True)['state'],'CLOSED')
        self.assertEqual(self.runner.book.state(self.sid),'RELEASED')
        closed=next(s for s in self.store.sessions(False) if s['id']==self.sid)
        self.assertEqual(len(closed['closed_trade_proof']['trades']),2)
        self.assertEqual(self.x.calls,before)

    def test_elapsed_reverse_target_cannot_close_the_original_position(self):
        self.next_plan(expires_at=(datetime.now(timezone.utc)+timedelta(seconds=30)).isoformat())
        prepared=self.commands.prepare(self.request(REVERSE))
        before=copy.deepcopy(self.x.calls)
        with patch.object(clocks,'continuous_time',return_value=clocks.continuous_time()+31):
            result=self.commands.apply(prepared['command_id'],prepared['digest'],execute=True)
        self.assertEqual(self.x.calls,before)
        self.assertEqual(result['state'],'NOT_SENT')
        self.assertEqual(self.x.amounts['BTCUSDT'],number('.0007'))
        self.assertEqual(self.runner.book.state(self.sid),'COMMITTED')

    def test_reverse_rechecks_target_before_sending_first_leg(self):
        self.next_plan(expires_at=(datetime.now(timezone.utc)+timedelta(seconds=30)).isoformat())
        prepared=self.commands.prepare(self.request(REVERSE))
        uptime=[clocks.continuous_time()]
        send = clocks.send_mutation

        def dispatch(*args):
            uptime[0]+=31
            return send(*args)

        with (patch.object(clocks,'continuous_time',side_effect=lambda:uptime[0]),
              patch('agentrader.shared.mutation_deadline.send_mutation',side_effect=dispatch)):
            result=self.commands.apply(prepared['command_id'],prepared['digest'],execute=True)
        self.assertEqual(result['state'],'NOT_SENT')
        self.assertEqual(self.changes(),[])
        self.assertEqual(self.x.amounts['BTCUSDT'],number('.0007'))

    def test_reverse_keeps_confirmed_close_when_target_expires_after_first_write(self):
        self.next_plan(expires_at=(datetime.now(timezone.utc)+timedelta(seconds=30)).isoformat())
        prepared=self.commands.prepare(self.request(REVERSE))
        uptime=[clocks.continuous_time()]
        request=self.x.request

        def close_then_expire(method,path,params):
            result=request(method,path,params)
            if params.get('newClientOrderId','').startswith('agt-pos-'):
                uptime[0]+=31
            return result

        with (patch.object(clocks,'continuous_time',side_effect=lambda:uptime[0]),
              patch.object(self.x,'request',side_effect=close_then_expire)):
            result=self.commands.apply(prepared['command_id'],prepared['digest'],execute=True)
        self.assertEqual(result['state'],'UNKNOWN')
        self.assertEqual(result['result']['phase'],'SECOND_LEG_AUTHORITY_EXPIRED')
        self.assertEqual(result['result']['source_plan_state'],'CLOSED')
        self.assertEqual(result['result']['next_entry_state'],'NOT_SUBMITTED')
        self.assertEqual(len(self.changes()),1)
        self.assertEqual(self.x.amounts['BTCUSDT'],0)
        self.assertEqual(self.runner.book.state(self.sid),'RELEASED')

    def test_reverse_missing_target_proof_leaves_existing_position_in_place(self):
        self.next_plan()
        prepared=self.commands.prepare(self.request(REVERSE))
        with self.store.db:
            self.store.db.execute('DELETE FROM control WHERE name=?',('plan_clock:plan:reverse-plan:1',))
        result=self.commands.apply(prepared['command_id'],prepared['digest'],execute=True)
        self.assertEqual(result['state'],'NOT_SENT')
        self.assertEqual(self.changes(),[])
        self.assertEqual(self.runner.book.state(self.sid),'COMMITTED')
    def test_reverse_partial_close_does_not_open_second_leg(self):
        self.next_plan();self.x.partial_change=True;_,r=self.execute(REVERSE)
        self.assertEqual(r['state'],'UNKNOWN');self.assertEqual(r['result']['next_plan_state'],'PENDING_APPROVAL')
        self.assertGreater(self.x.amounts['BTCUSDT'],0);self.assertEqual(len(self.changes()),1)
        self.assertEqual(self.runner.book.state(self.sid), 'COMMITTED')
        self.assertEqual([s['id'] for s in self.store.sessions()], [self.sid])
        self.assertEqual(self.service.show('reverse-plan', 1)['state'], 'PENDING_APPROVAL')
    def test_reverse_second_leg_rejection_is_visible_and_old_position_stays_closed(self):
        self.next_plan();self.x.reject_next=True;p,r=self.execute(REVERSE)
        self.assertEqual(r['state'],'UNKNOWN');self.assertEqual(r['result']['phase'],'OPEN_REJECTED')
        self.assertEqual(self.x.amounts['BTCUSDT'],0)
        n=len(self.x.calls);self.commands.apply(p['command_id'],p['digest'],execute=True);self.assertEqual(len(self.x.calls),n)
    def test_lost_close_response_does_not_implicitly_open_reverse(self):
        self.next_plan();self.x.lost=True;p,r=self.execute(REVERSE)
        self.assertEqual(r['state'],'UNKNOWN');self.assertEqual(self.service.show('reverse-plan',1)['state'],'PENDING_APPROVAL')
        self.runner.manage(self.sid,True);self.commands.reconcile(p['command_id'])
        self.assertEqual(self.service.show('reverse-plan',1)['state'],'PENDING_APPROVAL');self.assertEqual(self.x.amounts['BTCUSDT'],0)
    def test_manual_position_mix_blocks_without_reducing_it(self):
        self.x.amounts['BTCUSDT']+=number('.0001');_,r=self.execute(CLOSE)
        self.assertEqual(r['state'],'NOT_SENT');self.assertEqual(self.changes(),[])
    def test_excess_reduction_and_too_small_percentage_send_nothing(self):
        for value,kind,key in (('1','QUANTITY','large'),('0.01','PERCENT','tiny')):
            req=self.request(key=key);req['parameters']['reduction']={'kind':kind,'value':value};_,r=self.execute(request=req)
            self.assertEqual(r['state'],'NOT_SENT')
        self.assertEqual(self.changes(),[])
    def test_unsupported_schema_and_execute_gate(self):
        req=self.request();req['parameters']['reduction']['value']='101'
        with self.assertRaises(ValueError):validate_command(req)
        p=self.commands.prepare(self.request())
        with self.assertRaises(ValueError):self.commands.apply(p['command_id'],p['digest'])
        self.assertEqual(self.changes(),[])
    def test_crash_after_child_intent_never_reposts(self):
        p=self.commands.prepare(self.request(CLOSE));original=self.x.request
        def crash(method,path,params):
            if params.get('newClientOrderId','').startswith('agt-pos-'):raise KeyboardInterrupt
            return original(method,path,params)
        with patch.object(self.x,'request',side_effect=crash):
            with self.assertRaises(KeyboardInterrupt):self.commands.apply(p['command_id'],p['digest'],execute=True)
        self.assertEqual(self.commands.reconcile(p['command_id'])['state'],'UNKNOWN')
        self.commands.apply(p['command_id'],p['digest'],execute=True);self.assertEqual(self.changes(),[])
    def test_action_and_intent_are_atomic_on_storage_failure(self):
        import sqlite3
        p=self.commands.prepare(self.request(CLOSE))
        self.store.db.execute("CREATE TRIGGER fail_position_intent BEFORE INSERT ON intents WHEN NEW.client_id LIKE 'agt-pos-%' BEGIN SELECT RAISE(ABORT,'disk failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.commands.apply(p['command_id'],p['digest'],execute=True)
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM position_actions').fetchone()[0],0)
        self.assertEqual(self.commands.reconcile(p['command_id'])['state'],'NOT_SENT');self.assertEqual(self.changes(),[])
    def test_corrupt_action_stops_management_without_freeing_risk(self):
        self.execute(INCREASE)
        with self.store.db:self.store.db.execute("UPDATE position_actions SET digest='bad'")
        with self.assertRaises(ValueError):self.runner.manage(self.sid,True)
        self.assertEqual(self.runner.book.state(self.sid),'COMMITTED')
    def test_partial_reverse_open_reports_actual_quantity(self):
        self.next_plan();self.x.partial_next=True;_,r=self.execute(REVERSE)
        self.assertEqual(r['state'],'APPLIED',r);self.assertEqual(r['result']['phase'],'REVERSED_PARTIAL')
        self.assertLess(number(r['result']['next_filled_quantity']),number(r['result']['next_requested_quantity']))
        self.assertEqual(self.x.amounts['BTCUSDT'], -number(r['result']['next_filled_quantity']))
        self.assertEqual(self.x.amounts['BTCUSDT'], number('-.0003'))
        self.assertCountEqual([(a['type'], a['side']) for a in self.x.get('/fapi/v1/openAlgoOrders')],
                              [('STOP_MARKET', 'BUY'), ('TAKE_PROFIT_MARKET', 'BUY')])

    def test_rejected_reverse_does_not_become_success_after_empty_cleanup(self):
        self.next_plan();self.x.reject_next=True;p,r=self.execute(REVERSE)
        self.runner.manage(r['result']['next_session_id'],True)
        result=self.commands.reconcile(p['command_id']);self.assertEqual(result['state'],'UNKNOWN')
        self.assertEqual(result['result']['phase'],'OPEN_REJECTED');self.assertEqual(result['result']['next_filled_quantity'],'0')
    def test_cli_position_prepare_apply_show_and_reconcile(self):
        import json
        from cli_result import json_command
        from agentrader.cli.exchange_command_cli import main
        file=Path(self.folder.name)/'position.json';file.write_text(json.dumps(self.request()),encoding='utf-8')
        call = json_command(main, self.path)
        with patch('agentrader.cli.exchange_command_cli.DemoExchange',return_value=self.x),patch('agentrader.cli.exchange_command_cli.Config.load',return_value=self.x.config),patch('agentrader.cli.exchange_command_cli.getpass.getuser',return_value='position'):
            p=call(['prepare',str(file)]);self.assertEqual(self.changes(),[])
            r=call(['apply',p['command_id'],'--digest',p['digest'],'--execute-demo']);self.assertEqual(r['result']['phase'],'FULL_FILL')
            call(['show',p['command_id']]);call(['reconcile',p['command_id']]);self.assertEqual(len(self.changes()),1)
        self.assert_long('.0006')

    def test_short_hedge_reduce_and_reverse_keep_correct_legs(self):
        # This fake exchange fills synchronously. Start the opposite session
        # after the old close's timestamp, including Windows clock granularity.
        # Production correctly rejects same-millisecond foreign-history ambiguity.
        original_open=SingleRunner.open
        def separated_open(runner,*args,**kwargs):
            if isinstance(runner.x,HedgePositionExchange) and runner.x.trades:
                time.sleep(0.02)
            return original_open(runner,*args,**kwargs)
        clock_boundary=patch.object(SingleRunner,'open',separated_open)
        clock_boundary.start();self.addCleanup(clock_boundary.stop)
        store=StateStore(Path(self.folder.name)/'hedge.db')
        try:
            x=HedgePositionExchange();service=PlanService(store,self.owner)
            plan=copy.deepcopy(self.plan);plan.update(plan_id='hedge-short',direction='SHORT',position_mode='hedge',stop='81600',targets=[{'price':'78400','fraction':'1'}])
            created=service.create(plan,self.owner);service.authorize(plan['plan_id'],1,created['authorization_token'],'approve',self.owner)
            runner=SingleRunner(service,x,self.limits);sid=runner.open(plan['plan_id'],1,True)['session_id'];commands=ExchangeCommands(x,store,self.owner)
            increase=self.request(INCREASE,key='hedge-increase');increase['parameters']['session_id']=sid
            inc=commands.prepare(increase);result=commands.apply(inc['command_id'],inc['digest'],execute=True)
            self.assertEqual(result['state'],'APPLIED',result);self.assertEqual(x.amounts['BTCUSDT'],number('-.0014'))
            opening=next(p for m,path,p in x.calls if m=='POST' and p.get('newClientOrderId','').startswith('agt-pos-'))
            self.assertEqual((opening['side'],opening['positionSide']),('SELL','SHORT'));self.assertNotIn('reduceOnly',opening)
            request=self.request();request['parameters']['session_id']=sid;p=commands.prepare(request)
            r=commands.apply(p['command_id'],p['digest'],execute=True);self.assertEqual(r['state'],'APPLIED')
            change=next(p for m,path,p in x.calls if m=='POST' and p.get('newClientOrderId','').startswith('agt-pos-') and p['type']=='MARKET')
            self.assertEqual((change['side'],change['positionSide']),('BUY','SHORT'));self.assertNotIn('reduceOnly',change)
            opposite=copy.deepcopy(self.plan);opposite.update(plan_id='hedge-long',position_mode='hedge');created=service.create(opposite,self.owner)
            request=self.request(CLOSE,key='reverse-hedge');request['operation']=REVERSE
            request['parameters'].update(session_id=sid,next_plan_id=opposite['plan_id'],next_version=1,
                next_digest=service.show(opposite['plan_id'],1)['digest'],risk_limits=limits_json())
            p=commands.prepare(request);r=commands.apply(p['command_id'],p['digest'],execute=True)
            self.assertEqual(r['state'],'APPLIED',r);self.assertGreater(x.amounts['BTCUSDT'],0)
            self.assertEqual(x.leg,'LONG')
        finally:store.close()
    def test_increased_owned_position_can_receive_full_size_native_trailing(self):
        self.execute(INCREASE)
        request=self.request(CLOSE,key='native-after-increase');request['operation']='CREATE_NATIVE_TRAILING'
        request['parameters'].update(quantity=str(self.x.amounts['BTCUSDT']),activate_price='80500',callback_rate='1',working_type='MARK_PRICE')
        p=self.commands.prepare(request);r=self.commands.apply(p['command_id'],p['digest'],execute=True)
        self.assertEqual(r['state'],'APPLIED',r)
        self.assertEqual(number(next(a for a in self.x.algos.values() if a['orderType']=='TRAILING_STOP_MARKET')['quantity']),number('.0014'))
    def test_out_of_range_fill_is_reviewed_and_actual_notional_stays_reserved(self):
        import json
        original=self.x.request
        def inconsistent_fill(method,path,params):
            response=original(method,path,params)
            if params.get('newClientOrderId','').startswith('agt-pos-'):
                self.x.orders[params['newClientOrderId']]['avgPrice']='80200'
            return response
        with patch.object(self.x,'request',side_effect=inconsistent_fill):_,result=self.execute(INCREASE)
        self.assertEqual(result['state'],'UNKNOWN');self.assertEqual(result['result']['phase'],'PRICE_BOUND_REVIEW')
        self.assertTrue(self.store.halt_reason())
        row=self.store.db.execute('SELECT * FROM risk_reservations WHERE reservation_id=?',(self.sid,)).fetchone()
        exposures=self.runner.book._effective_exposures(self.store.db,row,json.loads(row['body']))
        self.assertEqual(number(exposures[-1].notional_price),number('80200'))
    def test_revoked_reverse_target_does_not_close_original_position(self):
        self.next_plan();p=self.commands.prepare(self.request(REVERSE))
        self.service.cancel('reverse-plan',1,self.owner)
        result=self.commands.apply(p['command_id'],p['digest'],execute=True)
        self.assertEqual(result['state'],'NOT_SENT');self.assertEqual(self.changes(),[])
        self.assertGreater(self.x.amounts['BTCUSDT'],0)
        self.assert_long('.0007')

    def test_lost_fill_with_manual_position_mix_is_not_declared_applied(self):
        original=self.x.request;self.x.lost=True
        def lose_and_mix(method,path,params):
            try:return original(method,path,params)
            except ExchangeError:
                self.x.amounts['BTCUSDT']+=number('.0001');raise
        with patch.object(self.x,'request',side_effect=lose_and_mix):_,result=self.execute(REDUCE)
        self.assertEqual(result['state'],'UNKNOWN');self.assertEqual(self.runner.book.state(self.sid),'COMMITTED')
    def test_new_increase_price_authority_does_not_reuse_old_entry_drift_limit(self):
        before=self.service.show(self.plan['plan_id'],1)['digest'];self.x.prices['BTCUSDT']='79200'
        request=self.request(INCREASE);request['parameters'].update(price_floor='79100',price_ceiling='79300')
        _,result=self.execute(request=request);self.assertEqual(result['state'],'APPLIED',result)
        self.assertEqual(self.service.show(self.plan['plan_id'],1)['digest'],before)
        self.assertEqual(self.service.show(self.plan['plan_id'],1)['plan']['entry']['reference_price'],'80000')
        self.assert_long('.0014')
