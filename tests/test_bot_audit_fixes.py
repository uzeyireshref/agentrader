import copy,json,sqlite3,time,unittest
from contextlib import nullcontext
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch,Mock
import test_bot_terminal as terminal
from agentrader.bot.history import session_trades,IncompleteHistory
from agentrader.shared.transport import JsonTransport,request_budget
from agentrader.shared.exchange import ExchangeError

class AuditFixTests(unittest.TestCase):
    def setUp(self):
        self.f=terminal.BotTerminalTests();self.f.setUp();self.addCleanup(self.f.doCleanups)

    def test_same_read_is_coalesced_but_different_read_and_financial_jobs_are_not(self):
        first=self.f.job('SNAPSHOT',{'symbol':'BTCUSDT'},'one')
        same=self.f.job('SNAPSHOT',{'symbol':'BTCUSDT'},'two')
        self.assertEqual(first['job_id'],same['job_id']);self.assertTrue(same['coalesced'])
        different=self.f.job('SNAPSHOT',{'symbol':'ETHUSDT'},'other')
        self.assertNotEqual(first['job_id'],different['job_id'])

    def test_analysis_cache_is_bounded_and_never_creates_authority(self):
        now=[100];self.f.inbox.clock=lambda:now[0]
        first=self.f.job('ANALYZE_PLAN',{'draft':{}},'first')
        self.f.inbox.claim();self.f.inbox.finish(first['job_id'],result={'observed_at':100,'execution_authorized':False,'order_sent':False})
        same=self.f.job('ANALYZE_PLAN',{'draft':{}},'second')
        self.assertEqual(same['job_id'],first['job_id']);self.assertTrue(same['coalesced'])
        now[0]=106
        fresh=self.f.job('ANALYZE_PLAN',{'draft':{}},'third')
        self.assertNotEqual(fresh['job_id'],first['job_id']);self.assertEqual(fresh['state'],'PENDING')

    def test_job_timing_separates_queue_and_execution(self):
        now=[100];self.f.inbox.clock=lambda:now[0]
        j=self.f.job('CONTEXT',{})
        now[0]=103;self.f.inbox.claim();now[0]=108
        finished=self.f.inbox.finish(j['job_id'],result={'state':'OK'})
        self.assertEqual(finished['timing']['queue_seconds'],3)
        self.assertEqual(finished['timing']['run_seconds'],5)

    def test_locked_turn_reuses_the_store_and_reloads_risk_before_confirmation(self):
        from agentrader.application import bot_worker
        from agentrader.bot.risk import RiskLimits
        from agentrader.shared.config import Config

        confirmation = self.f.consent(self.f.preview())
        limits = self.f.engine.limits
        updated_limits = replace(limits, max_positions=limits.max_positions + 1)
        exchanges = []
        stores = []
        emitted = []

        def exchange(config, *, store):
            self.assertIsNone(store.db.execute("SELECT 1 FROM control WHERE name='test_uncommitted'").fetchone())
            fake = type(self.f.x)()
            fake.config = config
            exchanges.append(fake)
            stores.append(store)
            return fake

        def monitor(engine, _):
            engine.store.db.execute("INSERT INTO control VALUES ('test_uncommitted','value')")

        with patch.object(bot_worker, 'execution_lock', side_effect=lambda *args: nullcontext()), \
             patch.object(bot_worker, 'verified_store', wraps=bot_worker.verified_store) as open_store, \
             patch.object(bot_worker, 'monitor', side_effect=monitor) as monitor_phases, \
             patch.object(Config, 'load', return_value=self.f.x.config) as config, \
             patch.object(RiskLimits, 'load', side_effect=[limits, updated_limits, limits]) as load_risk, \
             patch('agentrader.shared.exchange.DemoExchange', side_effect=exchange):
            result = bot_worker.run_bot_worker(self.f.settings, execute=True, once=True, emit=emitted.append)

        self.assertEqual((result['job_id'], result['error_code']),
                         (confirmation['job_id'], 'REVIEW_EXPIRED_OR_RISK_CHANGED'))
        open_store.assert_called_once_with(self.f.settings.execution_database)
        self.assertEqual((monitor_phases.call_count, config.call_count, load_risk.call_count), (2, 3, 3))
        self.assertTrue(all(store is stores[0] for store in stores))
        self.assertTrue(all(fake.calls == [] for fake in exchanges))
        self.assertEqual(len(emitted), 1)
        self.assertEqual(emitted[0]['timing']['queue_seconds'], result['timing']['queue_seconds'])
        self.assertGreaterEqual(emitted[0]['timing']['monitor_before_seconds'], 0)
        self.assertGreaterEqual(emitted[0]['timing']['execution_store_open_seconds'], 0)

    def test_expired_request_budget_never_opens_network(self):
        opener=Mock();transport=JsonTransport(governor=Mock())
        with request_budget(0):
            with self.assertRaises(ExchangeError):transport.perform(opener,Mock(),'GET','https://demo-fapi.binance.com')
        opener.open.assert_not_called()

    def test_persistent_fills_resume_by_id_and_refuse_gaps_and_tampering(self):
        now=[1000.0];calls=[]
        rows=[dict(symbol='BTCUSDT',id=10,orderId=1,time=999000,side='BUY',qty='.001')]
        class Exchange:
            supports_trade_cursor=True;offset_ms=0
            def get(self,path,params):
                calls.append(params)
                return [copy.deepcopy(t) for t in rows if t['id']>=params.get('fromId',0) and t['time']>=params.get('startTime',0)]
        runner=SimpleNamespace(x=Exchange(),store=self.f.store,account_ref='account')
        session=dict(id='session',symbol='BTCUSDT',started_ms=998000,plan_ref={'digest':'plan'})
        def checkpoint_read():
            from agentrader.bot.history import save_trade_checkpoints
            trades,candidate=session_trades(runner,session)
            save_trade_checkpoints(runner.store.db,[candidate])
            return trades
        with patch('agentrader.bot.history.time.time',side_effect=lambda:now[0]):
            self.assertEqual(len(checkpoint_read()),1)
            now[0]+=86400
            rows.append(dict(symbol='BTCUSDT',id=11,orderId=2,time=int(now[0]*1000),side='SELL',qty='.001'))
            self.assertEqual(len(checkpoint_read()),2)
            self.assertEqual(calls[-1]['fromId'],11)
            for _ in range(8):now[0]+=86400;self.assertEqual(len(checkpoint_read()),2)
            now[0]+=7*86400
            with self.assertRaises(IncompleteHistory):session_trades(runner,session)
            now[0]-=7*86400
            with self.f.store.db:self.f.store.db.execute("UPDATE session_trade_checkpoints SET body='{}'")
            with self.assertRaises(IncompleteHistory):session_trades(runner,session)

    def test_old_session_without_checkpoint_cannot_be_adopted(self):
        x=SimpleNamespace(supports_trade_cursor=True,offset_ms=0,get=Mock())
        runner=SimpleNamespace(x=x,store=self.f.store,account_ref='account')
        session=dict(id='old',symbol='BTCUSDT',started_ms=int(time.time()*1000)-8*86400000,plan_ref={'digest':'plan'})
        with self.assertRaises(IncompleteHistory):session_trades(runner,session)
        x.get.assert_not_called()

    def test_checkpoint_rechecks_below_cursor_without_recounting_verified_rows(self):
        from agentrader.bot.history import checked_session_trades, save_trade_checkpoints

        calls=[]
        rows=[dict(symbol='BTCUSDT',id=40,orderId=2,time=999000,side='SELL',positionSide='BOTH',qty='.001')]
        def fetch(path,params):
            calls.append(params)
            return [copy.deepcopy(t) for t in rows if t['id']>=params.get('fromId',0)]
        runner=SimpleNamespace(x=SimpleNamespace(get=fetch,supports_trade_cursor=True),
                               store=self.f.store,account_ref='account',service=SimpleNamespace(owner='local:test'))
        session=dict(id='session',symbol='BTCUSDT',started_ms=998000,plan_ref={'digest':'plan'})
        bid1=dict(orderId=1,side='BUY',positionSide='BOTH',executedQty='0')
        bid2=dict(orderId=2,side='SELL',positionSide='BOTH',executedQty='.001')
        db=self.f.store.db
        with patch('agentrader.bot.history.time.time',return_value=1000):
            trades,candidate=checked_session_trades(runner,session,[bid1,bid2])
            self.assertEqual([t['id'] for t in trades],[40])
            self.assertEqual(db.execute('SELECT count(*) FROM session_trade_checkpoints').fetchone()[0],0)
            save_trade_checkpoints(db,[candidate])
            rows.insert(0,dict(rows[0],id=12,orderId=1,side='BUY'))
            bid1['executedQty']='.001'
            trades,candidate=checked_session_trades(runner,session,[bid1,bid2])
            self.assertEqual([t['id'] for t in trades],[12,40])
            self.assertEqual(calls[-2]['fromId'],41)
            self.assertEqual(calls[-1]['startTime'],998000)
            with db:
                db.execute("""CREATE TEMP TRIGGER fail_checkpoint AFTER UPDATE ON session_trade_checkpoints
                              BEGIN SELECT RAISE(ABORT,'interrupted checkpoint'); END""")
            with self.assertRaisesRegex(sqlite3.IntegrityError,'interrupted checkpoint'):
                save_trade_checkpoints(db,[candidate])
            self.assertEqual(db.execute('SELECT digest FROM session_trade_checkpoints').fetchone()[0],candidate[1])
            db.execute('DROP TRIGGER fail_checkpoint')
            save_trade_checkpoints(db,[candidate])
            with self.assertRaisesRegex(IncompleteHistory,'başka bir doğrulamayla'):
                save_trade_checkpoints(db,[candidate])
            trades,_=checked_session_trades(runner,session,[bid1,bid2])
            self.assertEqual([t['id'] for t in trades],[12,40])
            self.assertEqual(calls[-1]['fromId'],41)

    def test_budget_is_shared_by_all_requests_in_a_job(self):
        transport=JsonTransport(governor=Mock());opener=Mock()
        import io
        from urllib.request import Request
        opener.open.return_value=io.BytesIO(b'{}')
        now=[100.0]
        with patch('agentrader.shared.transport.time.monotonic',side_effect=lambda:now[0]):
            with request_budget(2):
                transport.perform(opener,lambda:Request('https://demo-fapi.binance.com/fapi/v1/ping'),'GET','https://demo-fapi.binance.com')
                now[0]=103
                with self.assertRaises(ExchangeError):transport.perform(opener,Mock(),'GET','https://demo-fapi.binance.com')
        self.assertEqual(opener.open.call_count,1)

    def test_health_retains_last_success_during_retry(self):
        store=self.f.store
        store.runtime_health('s',{'state':'MANAGING'},100)
        store.runtime_health('s',{'state':'MONITOR_READ_RETRY','read_attempt':2,'diagnostic':{'category':'EXCHANGE','code':-1021}},105)
        body=json.loads(store.db.execute("SELECT value FROM control WHERE name='runtime_health:s'").fetchone()[0])
        self.assertEqual(body['last_success_at'],100);self.assertEqual(body['read_attempt'],2)
        self.assertEqual(body['diagnostic']['code'],-1021)
        with store.db:store.db.execute("UPDATE control SET value=? WHERE name='runtime_health:s'",(json.dumps({'state':'MANAGING','observed_at':100}),))
        store.runtime_health('s',{'state':'MONITOR_READ_RETRY'},106)
        migrated=json.loads(store.db.execute("SELECT value FROM control WHERE name='runtime_health:s'").fetchone()[0])
        self.assertEqual(migrated['last_success_at'],100)

    def test_cached_projection_is_verified_and_never_requeues(self):
        j=self.f.job('SNAPSHOT',{'symbol':'BTCUSDT'})
        self.f.inbox.claim();self.f.inbox.finish(j['job_id'],result=dict(symbol='BTCUSDT',observed_at=100,commands=[dict(command_id='c',result={'large':'x'*100000})]))
        projection=self.f.inbox.cached_snapshot('BTCUSDT')
        self.assertIsNone(projection['snapshot']['commands'][0]['result'])
        self.assertEqual(self.f.inbox.status()['queue']['pending'],0)
        from agentrader.migrations import connect
        db=connect(self.f.settings.application_database)
        with db:db.execute("UPDATE app_bot_jobs SET result='{}' WHERE job_id=?",(j['job_id'],))
        db.close()
        from agentrader.application.bot_inbox import BotError
        with self.assertRaises(BotError):self.f.inbox.cached_snapshot('BTCUSDT')

    def test_confirmation_invalidates_earlier_account_projection(self):
        inbox=self.f.inbox
        inbox.clock=lambda:100
        snapshot=self.f.job('SNAPSHOT',{'symbol':'BTCUSDT'},'snapshot')
        inbox.claim()
        inbox.finish(snapshot['job_id'],result={'symbol':'BTCUSDT','commands':[]})
        self.assertIsNotNone(inbox.cached_snapshot('BTCUSDT')['snapshot'])
        inbox.clock=lambda:101
        review=self.f.preview()
        self.f.consent(review)
        inbox.claim()
        self.assertIsNone(inbox.cached_snapshot('BTCUSDT')['snapshot'])

    def test_reconciliation_invalidates_snapshot_at_same_timestamp(self):
        inbox=self.f.inbox
        inbox.clock=lambda:100
        snapshot=self.f.job('SNAPSHOT',{'symbol':'BTCUSDT'},'snapshot')
        inbox.claim()
        inbox.finish(snapshot['job_id'],result={'symbol':'BTCUSDT','commands':[]})
        self.f.job('RECONCILE',{'command_id':'cmd-'+'a'*40},'reconcile')
        self.assertIsNotNone(inbox.cached_snapshot('BTCUSDT')['snapshot'])
        inbox.claim()
        self.assertIsNone(inbox.cached_snapshot('BTCUSDT')['snapshot'])

    def test_monitor_read_failure_after_mutation_requires_review(self):
        from agentrader.application.bot_worker import monitor
        self.f.store.save_session(dict(id='s',active=True,symbol='BTCUSDT'))
        self.f.engine.owned_session=Mock()
        self.f.x.mutation_sequence=0

        def fail_after_attempt(*args, **kwargs):
            self.f.x.mutation_sequence+=1
            raise ExchangeError('read failed',delivery_status='READ_FAILED',retryable=True)

        runner=Mock()
        runner.manage.side_effect=fail_after_attempt
        with patch('agentrader.bot.account_runtime.runner_for',return_value=runner):
            monitor(self.f.engine,{})
            monitor(self.f.engine,{})
        self.assertEqual(runner.manage.call_count,1)
        self.assertIsNotNone(self.f.store.db.execute(
            "SELECT 1 FROM control WHERE name='bot_monitor_paused:s'").fetchone())

    def test_timer_budget_can_defer_readonly_monitor_without_pausing_session(self):
        from agentrader.application.bot_worker import monitor
        from agentrader.shared.transport import RequestBudgetExpired
        self.f.store.save_session(dict(id='s',active=True,symbol='BTCUSDT'))
        self.f.engine.owned_session=Mock();self.f.x.mutation_sequence=0
        runner=Mock();runner.manage.side_effect=RequestBudgetExpired('GET')
        timer=dict(last_attempt_ms=100000);body=dict(lease_until_ms=200000,countdown_ms=60000)
        with patch('agentrader.application.bot_worker.tick_timers'):
            with patch('agentrader.bot.cancel_timers.load',return_value=(timer,body)):
                with patch('agentrader.application.bot_worker.time.time',return_value=100):
                    with patch('agentrader.bot.account_runtime.runner_for',return_value=runner):monitor(self.f.engine,{'timer':'source'})
        health=json.loads(self.f.store.db.execute("SELECT value FROM control WHERE name='runtime_health:s'").fetchone()[0])
        self.assertEqual(health['state'],'MONITOR_TIMER_DEFERRED')
        self.assertIsNone(self.f.store.db.execute("SELECT 1 FROM control WHERE name='bot_monitor_paused:s'").fetchone())
