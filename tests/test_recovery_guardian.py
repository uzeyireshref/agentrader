import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from unittest.mock import Mock, patch

import test_v2_runner as fixtures
from agentrader.shared.config import Config
from agentrader.shared.locking import ExecutionBusy
from agentrader.shared.locking import execution_lock_path
from agentrader.bot.recovery_guardian import paths,require_guardian,status,recover_once,RecoveryExchange,profile_hash,run_guardian,lease_signature,replace_lease
from agentrader.bot.risk import RiskLimits,number


class GuardianLeaseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.db=Path(self.temp.name)/'execution.db';self.runtime=execution_lock_path(self.db)
        self.x=fixtures.ExecutionExchange();self.limits=RiskLimits()
        database,lock,lease=paths(self.db);self.lease=lease
        body=dict(schema='demo-recovery-guardian/1',instance='a'*32,owner='owner',database=str(database),
                  runtime_lock=str(self.runtime.resolve()),account_ref=hashlib.sha256(self.x.config.api_key.encode()).hexdigest(),
                  risk_profile_hash=profile_hash(self.limits),execute_demo=True,state='ARMED')
        code="""import json,os,sys,time
from pathlib import Path
from agentrader.shared.locking import execution_lock
from agentrader.bot.recovery_guardian import lease_signature,process_token,replace_lease
from agentrader.shared.config import Config
body=json.loads(sys.argv[3]);body.update(pid=os.getpid(),observed_at=time.time())
body['process_token']=process_token(os.getpid())
body['signature']=lease_signature(body,type('X',(),{'config':Config('demo-key','secret-never-output')})())
with execution_lock(Path(sys.argv[1])):
 temporary=Path(sys.argv[2]).with_suffix('.tmp')
 temporary.write_text(json.dumps(body))
 replace_lease(temporary,Path(sys.argv[2]))
 time.sleep(120)
"""
        self.child=subprocess.Popen([sys.executable,'-c',code,str(lock),str(lease),json.dumps(body)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        self.addCleanup(self.stop_child)
        for _ in range(100):
            if lease.exists():break
            time.sleep(.02)
        self.assertTrue(lease.exists())
        self.body=json.loads(lease.read_text());self.clock=lambda:self.body['observed_at']+1

    def stop_child(self):
        if self.child.poll() is None:self.child.kill()
        self.child.wait(timeout=10)

    def check(self):return require_guardian(self.db,'owner',self.x,self.limits,clock=self.clock)

    def test_independent_live_lock_and_matching_scope_are_required(self):
        self.assertEqual(self.check(),'a'*32)
        for key,value in [('owner','foreign'),('account_ref','b'*64),('risk_profile_hash','b'*64),('state','OBSERVING'),
                          ('execute_demo',False),('pid',os.getpid()),('observed_at',self.body['observed_at']-10),
                          ('observed_at',self.body['observed_at']+10),('database','wrong'),('runtime_lock','wrong'),('process_token','wrong')]:
            changed={**self.body,key:value};changed['signature']=lease_signature(changed,self.x)
            self.lease.write_text(json.dumps(changed))
            with self.assertRaisesRegex(ValueError,'GUARDIAN_REQUIRED'):self.check()
        self.lease.write_text(json.dumps(self.body))
        self.assertTrue(status(self.db,clock=self.clock)['entry_ready'])

    def test_killed_guardian_cannot_authorize_entry_even_with_fresh_heartbeat(self):
        self.assertEqual(self.check(),'a'*32)
        self.stop_child()
        with self.assertRaisesRegex(ValueError,'GUARDIAN_REQUIRED'):self.check()
        self.assertFalse(status(self.db,clock=self.clock)['entry_ready'])

    def test_second_guardian_never_loads_credentials_or_mutates(self):
        factory=Mock(side_effect=AssertionError('must not load credentials'))
        with self.assertRaises(ExecutionBusy):run_guardian(self.db,'owner',factory,self.limits,iterations=1)
        factory.assert_not_called()

    def test_same_key_with_rotated_or_wrong_secret_cannot_use_lease(self):
        self.x.config=Config('demo-key','different-secret')
        with self.assertRaisesRegex(ValueError,'GUARDIAN_REQUIRED'):self.check()


class GuardianRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.V2RunnerTests();self.f.setUp();self.addCleanup(self.f.tearDown)
        self.f.plan['analysis_ref']='shadow-event:'+'a'*64
        self.f.plan['entry'].update(condition='LIMIT',trigger_price='79900')
        self.enterContext(patch('agentrader.bot.execution_runner.guard_chart_entry',return_value=True))
        self.enterContext(patch('agentrader.bot.execution_runner.require_guardian',return_value='fixture'))

    def opened(self,*,pending=False,partial=False):
        self.f.x.limit_pending=pending;self.f.x.partial=partial
        self.f.authorize();return self.f.open()['session_id']

    def recover(self,execute=True):return recover_once(self.f.store,'local:test',self.f.x,RiskLimits(),execute=execute)

    def assert_owned_protection(self):
        entry, = self.f.x.orders.values()
        self.assertGreater(self.f.x.amount, 0)
        self.assertEqual(self.f.x.amount, number(entry['executedQty']))
        self.assertCountEqual(
            [(a['orderType'], a['algoStatus'], a['symbol'], a['side'], a['closePosition'])
             for a in self.f.x.algos.values()],
            [(kind, 'NEW', entry['symbol'], 'SELL', 'true') for kind in ('STOP_MARKET', 'TAKE_PROFIT_MARKET')],
        )

    def test_pending_limit_is_revoked_cancelled_and_never_reentered(self):
        sid=self.opened(pending=True);result=self.recover()
        self.assertEqual(result['sessions'][0]['state'],'CLOSED')
        self.assertEqual(self.f.runner.book.state(sid), 'RELEASED')
        self.assertEqual([o['status'] for o in self.f.x.orders.values()], ['CANCELED'])
        self.assertEqual(self.f.x.amount,0);self.assertEqual(self.f.store.sessions(),[])
        self.assertEqual(len([c for c in self.f.x.calls if c[0]=='POST']),1)
        self.assertEqual(len([c for c in self.f.x.calls if c[0]=='DELETE']),1)
        self.assertIsNotNone(self.f.store.halt_reason())
        self.assertEqual(self.recover()['state'],'IDLE')

    def test_readonly_guardian_cannot_mutate_or_arm(self):
        sid=self.opened(pending=True);before=copy.deepcopy(self.f.x.calls)
        self.recover(False)
        self.assertEqual(self.f.x.calls,before)
        wrapped=RecoveryExchange(self.f.x,self.f.store,sid,False)
        entry = self.f.store.active_session(sid)['entry_id']
        for cid in (entry, 'x'):
            with self.subTest(cid=cid), self.assertRaisesRegex(ValueError, 'RECOVERY_OBSERVATION_ONLY'):
                wrapped.request('DELETE', '/fapi/v1/order', {'symbol': 'BTCUSDT', 'origClientOrderId': cid})
        self.assertEqual(self.f.x.calls, before)
        self.assertEqual(self.f.x.orders[entry]['status'], 'NEW')
        self.assertEqual(self.f.runner.book.state(sid), 'COMMITTED')

    def test_native_protections_survive_repeated_takeover(self):
        sid = self.opened()
        before = copy.deepcopy(self.f.x.calls)
        protections = copy.deepcopy(self.f.x.algos)
        self.assertEqual(len(protections), 2)
        for turn in range(3):
            with self.subTest(turn=turn), patch.object(self.f.x, 'get', wraps=self.f.x.get) as read:
                self.assertEqual(self.recover()['sessions'][0]['state'], 'MANAGING')
                paths = [call.args[0] for call in read.call_args_list]
                self.assertEqual(paths.count('/fapi/v1/order'), 1)
                self.assertEqual(paths.count('/fapi/v1/openAlgoOrders'), 1)
                self.assertEqual(self.f.x.calls, before)
                self.assertEqual(self.f.x.algos, protections)
                self.assertEqual(self.f.runner.book.state(sid), 'COMMITTED')

    def test_fill_during_cancel_is_reconciled_and_protected(self):
        self.opened(pending=True)
        original=self.f.x.request
        def fill(method,path,params):
            if method=='DELETE' and path.endswith('/order'):
                order=self.f.x.orders[params['origClientOrderId']]
                order['executedQty']=order['origQty'];order['avgPrice']='80000'
                order['status'] = 'FILLED'
                self.f.x.amount=number(order['origQty'])
                self.f.x.trades.append(dict(orderId=order['orderId'],qty=order['origQty'],side=order['side']))
                self.f.x.calls.append((method, path, dict(params)))
                raise fixtures.ExchangeError('already filled', -2011, 400, delivery_status='REJECTED')
            return original(method,path,params)
        self.f.x.request=fill
        self.assertEqual(self.recover()['sessions'][0]['state'],'MANAGING')
        self.assertEqual(len(self.f.x.algos),2)
        self.assertEqual(len([c for c in self.f.x.calls if c[0]=='POST' and c[1].endswith('/order')]),1)

        self.assertEqual([o['status'] for o in self.f.x.orders.values()], ['FILLED'])
        self.assert_owned_protection()

    def test_lost_entry_response_queries_then_protects_without_second_entry(self):
        self.f.authorize();self.f.x.timeout=True
        with self.assertRaises(fixtures.ExchangeError) as lost:
            self.f.open()
        self.assertEqual(lost.exception.delivery_status, 'UNKNOWN')
        self.assertEqual(self.recover()['sessions'][0]['state'],'MANAGING')
        self.assertEqual(len([c for c in self.f.x.calls if c[0]=='POST' and c[1].endswith('/order')]),1)
        self.assertEqual(len(self.f.x.algos),2)
        self.assertEqual({(a['orderType'], a['algoStatus']) for a in self.f.x.algos.values()},
                         {('STOP_MARKET', 'NEW'), ('TAKE_PROFIT_MARKET', 'NEW')})

        self.assert_owned_protection()

    def test_unverifiable_entry_authority_does_not_block_guardian_protection(self):
        from agentrader.shared.errors import ExchangeError

        self.f.authorize()
        self.f.x.timeout=True
        with self.assertRaises(ExchangeError):
            self.f.open()
        session=self.f.store.sessions()[0]
        before=self.f.runner.book.state(session['id'])
        self.assertNotEqual(before,'RELEASED')
        self.assertEqual(self.f.store.intent(session['entry_id'])['state'],'UNKNOWN')
        with patch('agentrader.shared.mutation_deadline._boot_clock',side_effect=OSError):
            self.assertEqual(self.recover()['sessions'][0]['state'],'MANAGING')
        self.assertEqual(len([c for c in self.f.x.calls if c[0]=='POST' and c[1]=='/fapi/v1/order']),1)
        self.assertEqual(len(self.f.x.algos),2)
        self.assertTrue(self.f.store.sessions())
        self.assertNotEqual(self.f.runner.book.state(session['id']),'RELEASED')

        self.assert_owned_protection()

    def test_foreign_position_blocks_all_exchange_mutations(self):
        self.opened();before=copy.deepcopy(self.f.x.calls);self.f.x.amount+=number(1)
        self.assertEqual(self.recover()['state'],'NEEDS_REVIEW')
        self.assertEqual(self.f.x.calls,before)

    def test_adapter_denies_entries_settings_and_unowned_cancellations(self):
        sid=self.opened(pending=True);wrapped=RecoveryExchange(self.f.x,self.f.store,sid,True)
        s=self.f.store.sessions()[0]
        before = copy.deepcopy(self.f.x.calls)
        for method,path,params in [('POST','/fapi/v1/order',s['prepared']['entry']['params']),('POST','/fapi/v1/leverage',{'symbol':'BTCUSDT','leverage':50}),
                                   ('DELETE','/fapi/v1/order',{'symbol':'BTCUSDT','origClientOrderId':'foreign'}),('DELETE','/fapi/v1/algoOrder',{'clientAlgoId':'foreign'})]:
            with self.assertRaises(ValueError):wrapped.request(method,path,params)

        self.assertEqual(self.f.x.calls, before)
        self.assertEqual(self.f.x.orders[s['entry_id']]['status'], 'NEW')

    def test_stop_crossing_allows_only_owned_reduce_market(self):
        self.opened();self.f.x.price='78000'
        amount = self.f.x.amount
        before = len(self.f.x.calls)
        result=self.recover()
        self.assertEqual(result['sessions'][0]['state'],'EXIT_SUBMITTED')
        params=self.f.x.calls[-1][2];self.assertEqual(params['reduceOnly'],'true');self.assertEqual(params['side'],'SELL')
        self.assertEqual(self.f.x.calls[before:], [('POST', '/fapi/v1/order', params)])
        self.assertEqual((params['type'], number(params['quantity'])), ('MARKET', amount))
        self.assertEqual(self.f.x.amount,0)

    def test_orphan_claim_keeps_risk_and_blocks_instead_of_inventing_session(self):
        self.opened(pending=True)
        with self.f.store.db:self.f.store.db.execute('DELETE FROM managed_sessions')
        before=copy.deepcopy(self.f.x.calls)
        self.assertEqual(self.recover()['state'],'ORPHAN_PLAN_REVIEW_REQUIRED')
        self.assertEqual(self.f.x.calls,before)

    def test_legacy_unclaimed_reservation_is_kept_for_review(self):
        from agentrader.bot.portfolio import Exposure

        self.f.authorize()
        plan = self.f.service.show(self.f.plan['plan_id'], 1)
        prepared = self.f.open(execute=False)
        self.f.runner.book.reserve('legacy-reservation', 'local:test', plan['digest'],
                                   [Exposure(**item) for item in prepared['exposures']],
                                   self.f.snap, self.f.runner.limits)
        self.assertEqual(self.recover()['state'], 'ORPHAN_RESERVATION_REVIEW_REQUIRED')
        self.assertEqual(self.f.runner.book.state('legacy-reservation'), 'RESERVED')
        self.assertEqual(self.f.x.calls, [])

    def test_new_chart_entry_cannot_start_without_live_guardian(self):
        self.f.authorize()
        with patch('agentrader.bot.execution_runner.require_guardian',side_effect=ValueError('INDEPENDENT_DEMO_GUARDIAN_REQUIRED')):
            with self.assertRaises(ValueError):self.f.open()
        self.assertEqual(self.f.x.calls,[]);self.assertEqual(self.f.store.intents(),[])
        self.assertEqual(self.f.store.sessions(),[])

    def test_guardian_loss_during_last_account_read_blocks_first_post(self):
        self.f.authorize()
        with patch('agentrader.bot.execution_runner.require_guardian',side_effect=['lease','lease',ValueError('lost guardian')]):
            with self.assertRaises(ValueError):self.f.open()
        self.assertEqual(self.f.x.calls,[]);self.assertEqual(self.f.store.intents()[0]['state'],'REJECTED')

    def test_pending_entry_cancels_when_guardian_disappears(self):
        sid=self.opened(pending=True)
        with patch('agentrader.bot.execution_runner.require_guardian',side_effect=ValueError('lost guardian')):
            self.f.runner.manage(sid,True)
        self.assertEqual(self.f.x.amount,0)
        self.assertEqual(len([c for c in self.f.x.calls if c[0]=='POST']),1)
        self.assertEqual(next(iter(self.f.x.orders.values()))['status'],'CANCELED')


class GuardianStartupTests(unittest.TestCase):
    def test_standby_remains_armed_while_worker_owns_dispatch(self):
        from agentrader.shared.exchange import DemoExchange
        from agentrader.shared.execution_owner import execution_owner
        from agentrader.shared.locking import execution_lock
        from agentrader.shared.state import StateStore

        with tempfile.TemporaryDirectory() as folder, ExitStack() as worker, ThreadPoolExecutor(1) as contender:
            database = Path(folder) / 'execution.db'
            anchor = Path(os.environ['AGENTRADER_TEST_ANCHOR'])
            with closing(StateStore(database)):
                pass
            x = DemoExchange(Config('fixture-key', 'fixture-secret'), database=database)
            x.sync_time = Mock()
            x.get = Mock(return_value={'canTrade': True})
            x._request = Mock(side_effect=AssertionError('no broker dispatch expected'))
            runtime_lock = execution_lock_path(database)
            worker.enter_context(execution_lock(runtime_lock))
            worker.enter_context(execution_owner(database))
            limits = RiskLimits()
            records = []
            turns = []
            seal = anchor / 'initialized'
            original_seal = seal.read_bytes()

            def wait(_):
                state = status(database)['state']
                turns.append(state)
                if len(turns) in (1, 2, 4):
                    self.assertEqual(state, 'ARMED')
                    require_guardian(database, 'owner', x, limits, pid=lambda: os.getpid() + 1)
                if len(turns) == 1:
                    pending = contender.submit(x.request, 'POST', '/fapi/v1/order', {})
                    with self.assertRaises(ExecutionBusy):
                        pending.result(timeout=5)
                if len(turns) == 2:
                    seal.write_bytes(b'{}')
                if len(turns) == 3:
                    self.assertEqual(state, 'STANDBY_BLOCKED')
                    with self.assertRaisesRegex(ValueError, 'GUARDIAN_REQUIRED'):
                        require_guardian(database, 'owner', x, limits, pid=lambda: os.getpid() + 1)
                    seal.write_bytes(original_seal)
                if len(turns) == 4:
                    worker.close()

            with patch('agentrader.bot.recovery_guardian.recover_once', wraps=recover_once) as recovery:
                run_guardian(database, 'owner', lambda: x, limits, execute=True, iterations=5,
                             sleep=wait, emit=records.append)
            recovery.assert_called_once()
            x._request.assert_not_called()
            self.assertEqual(turns, ['ARMED', 'ARMED', 'STANDBY_BLOCKED', 'ARMED'])
            self.assertEqual([(r['previous_state'], r['state']) for r in records
                              if r.get('event') == 'guardian_state_transition'], [
                (None, 'STARTING'), ('STARTING', 'ARMED'), ('ARMED', 'STANDBY_BLOCKED'),
                ('STANDBY_BLOCKED', 'ARMED'), ('ARMED', 'RECOVERING'), ('RECOVERING', 'ARMED'),
                ('ARMED', 'STOPPED'),
            ])

    def test_failed_account_probe_never_arms_or_initializes_execution_store(self):
        with tempfile.TemporaryDirectory() as folder:
            db=Path(folder)/'execution.db';x=Mock(config=Config('key','secret'));x.get.return_value={'canTrade':False}
            with self.assertRaises(ValueError):run_guardian(db,'owner',lambda:x,RiskLimits(),iterations=1)
            self.assertEqual(status(db)['state'],'STOPPED');self.assertFalse(db.exists())
            x.request.assert_not_called()

    def test_windows_read_share_conflict_retries_atomic_replace_without_truncation(self):
        with tempfile.TemporaryDirectory() as folder:
            old=Path(folder)/'lease.json';new=Path(folder)/'new.tmp';old.write_text('old');new.write_text('complete new lease')
            original=os.replace;count=[]
            def replace(a,b):
                count.append(1)
                if len(count)==1:raise PermissionError('read sharing conflict')
                original(a,b)
            with patch('agentrader.bot.recovery_guardian.os.replace',side_effect=replace),patch('agentrader.bot.recovery_guardian.time.sleep') as sleep:
                replace_lease(new,old)
            self.assertEqual(old.read_text(),'complete new lease');self.assertEqual(len(count),2)
            sleep.assert_called_once_with(.01)

