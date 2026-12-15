"""Outcome, bounded reads and recovery invariants over temporary stores only."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time
import unittest
from unittest.mock import Mock, patch

import test_bot_terminal as terminal
from agentrader.application.bot_worker import monitor, process_bot_once, uncertain_financial
from agentrader.application.bot_inbox import BotError
from agentrader.application.queries import execution_status
from agentrader.application.operations import operation_status
from agentrader.migrations import connect, migrate, MIGRATIONS
from agentrader.shared.state import StateStore
from agentrader.shared.exchange import ExchangeError
from agentrader.shared.legacy_execution import attest


class HardeningTests(unittest.TestCase):
    def setUp(self):
        self.f=terminal.BotTerminalTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.store,self.inbox,self.engine=self.f.store,self.f.inbox,self.f.engine

    def test_summary_is_one_query_and_reads_only_bounded_exchange_diagnostics(self):
        preview = self.f.preview()
        diagnostic = {'category': 'EXCHANGE', 'delivery_status': 'UNKNOWN'}
        exchange_error = 'BOT_EXCHANGE_UNAVAILABLE'
        cases = {
            'success': ({'diagnostic': diagnostic, 'padding': 's' * 8192}, None),
            'other-error': ({'diagnostic': diagnostic}, 'BOT_VALIDATION_OR_PREFLIGHT_REJECTED'),
            'bounded': ({'diagnostic': diagnostic, 'padding': 'b' * 128}, exchange_error),
            'oversized': ({'diagnostic': diagnostic, 'padding': 'x' * 8192}, exchange_error),
        }
        ids = {}
        for label, (result, error) in cases.items():
            job_id = self.f.job('CONTEXT', {}, label)['job_id']
            self.assertEqual(self.inbox.claim()['job_id'], job_id)
            self.inbox.finish(job_id, result, error=error)
            ids[label] = job_id

        connections, statements, read_results, returned_text = [], [], [], []

        def connection(path):
            db = connect(path)
            connections.append(path)

            def observe_result(job_id, result):
                read_results.append(job_id)
                return result

            def decode_text(raw):
                returned_text.append(raw)
                return raw.decode()

            def authorize(action, table, column, *_):
                # SQLite authorizes references at prepare time, including unused CASE arms.
                if action == sqlite3.SQLITE_READ and column == 'payload':
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK

            db.create_function('observe_result', 2, observe_result)
            # Exclude payload from the view: SQLite authorizes view columns at prepare time.
            db.execute("""CREATE TEMP VIEW app_bot_jobs AS
                SELECT job_id,owner,action,payload_hash,state,created_at,updated_at,
                       observe_result(job_id,result) AS result,result_hash,error_code
                FROM main.app_bot_jobs""")
            db.set_authorizer(authorize)
            db.set_trace_callback(statements.append)
            db.text_factory = decode_text
            return db

        with patch('agentrader.application.bot_inbox.connect', side_effect=connection):
            rows = {row['job_id']: row for row in self.inbox.recent(summary=True)}

        self.assertEqual(len(connections), 1)
        self.assertEqual(len(statements), 1)
        self.assertTrue(statements[0].lstrip().upper().startswith('SELECT'))
        self.assertEqual(set(read_results), {ids['bounded'], ids['oversized']})
        # The oversized result can be inspected for length, but only bounded text crosses into Python.
        self.assertEqual([json.loads(raw) for raw in returned_text if raw.startswith(b'{')],
                         [cases['bounded'][0]])
        self.assertTrue(all(row['result'] is None and not row['result_loaded']
                            and not row['automatic_resend'] for row in rows.values()))
        self.assertEqual({job_id: row['delivery_status'] for job_id, row in rows.items()},
                         dict.fromkeys([preview['job_id'], *ids.values()]) | {ids['bounded']: 'UNKNOWN'})
        full = {row['job_id']: row for row in self.inbox.recent()}
        self.assertEqual(full[preview['job_id']]['result'], self.inbox.show(preview['job_id'])['result'])

    def test_detail_still_rejects_tampered_result(self):
        review=self.f.preview()
        with closing(connect(self.f.settings.application_database)) as db,db:db.execute("UPDATE app_bot_jobs SET result='{}' WHERE job_id=?",(review['job_id'],))
        self.assertFalse(self.inbox.recent(summary=True)[0]['result_loaded'])
        with self.assertRaisesRegex(BotError,'INTEGRITY'):self.inbox.show(review['job_id'])

    def test_operation_history_filter_precedes_limit_and_never_removes_snapshots(self):
        review=self.f.preview()
        for i in range(105):
            job=self.f.job('SNAPSHOT',{'symbol':'BTCUSDT'},'background-'+str(i))
            self.inbox.claim();self.inbox.finish(job['job_id'],result={'observed_at':i})
        self.assertEqual(len(self.inbox.recent(summary=True)),100)
        for summary in (False,True):
            rows=self.inbox.recent(summary=summary,include_snapshots=False)
            self.assertEqual([r['job_id'] for r in rows],[review['job_id']])
        self.assertEqual(self.inbox.show(job['job_id'])['result'],{'observed_at':104})
        self.assertEqual(self.inbox.show(review['job_id'])['result'],review['result'])

    def test_worker_queue_status_counts_only_current_owner_pending_and_running(self):
        from dataclasses import replace
        from agentrader.application.bot_inbox import BotInbox
        self.f.job('CONTEXT',{},'running');self.inbox.claim()
        self.f.job('SNAPSHOT',{'symbol':'BTCUSDT'},'pending')
        other=BotInbox(replace(self.f.settings,owner='another-owner'))
        other.accept(dict(request_id='other-pending',action='CONTEXT',payload={}))
        self.inbox.pulse(False,'EXECUTION_BUSY');status=self.inbox.status()
        self.assertEqual(status['queue']['pending'],1);self.assertEqual(status['queue']['running'],1)
        self.assertGreaterEqual(status['queue']['oldest_pending_age_seconds'],0)
        self.assertEqual(status['error_code'],'EXECUTION_BUSY');self.assertFalse(status['execution_enabled'])

    def test_migration_preserves_queue_and_rejects_malformed_legacy_schema(self):
        job=self.f.job('CONTEXT',{});migrate(self.f.settings.application_database)
        self.assertEqual(self.inbox.show(job['job_id'])['state'],'PENDING')
        path=self.f.root/'malformed.db'
        with closing(connect(path)) as db,db:db.execute('CREATE TABLE app_bot_jobs(job_id TEXT)')
        with self.assertRaisesRegex(ValueError,'SCHEMA_MISMATCH'):migrate(path)
        with closing(connect(path)) as db:self.assertEqual(db.execute('PRAGMA table_info(app_bot_jobs)').fetchone()['name'],'job_id')

    def test_all_entrypoints_reject_unverified_context_without_relabelling(self):
        path=self.f.root/'legacy.db'
        store=StateStore(path)
        with store.db:
            store.db.execute("INSERT INTO control VALUES('plan_owner','owner')")
            store.db.execute('DROP TABLE execution_namespace')
        store.close();before=path.read_bytes()
        with self.assertRaisesRegex(ValueError,'CONTEXT_UNVERIFIED'):StateStore(path)
        self.assertEqual(execution_status(path,'owner')['storage'],'CONTEXT_UNVERIFIED')
        self.assertEqual(operation_status(path,'owner')['storage'],'CONTEXT_UNVERIFIED')
        self.assertEqual(path.read_bytes(),before)
        review=attest(path,'owner','a'*64,context='usdm-demo');self.assertFalse(review['applied'])
        self.assertEqual(path.read_bytes(),before)
        with self.assertRaisesRegex(ValueError,'OWNER_MISMATCH'):attest(path,'other','a'*64,context='usdm-demo',apply=True)
        applied=attest(path,'owner','a'*64,context='usdm-demo',apply=True)
        self.assertTrue(Path(applied['backup']).exists())
        with closing(sqlite3.connect(applied['backup'])) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='execution_namespace'").fetchone())
        opened=StateStore(path);opened.close()

    def setup_monitor(self, error):
        self.store.save_session(dict(id='session',active=True,symbol='BTCUSDT'))
        self.engine.owned_session=Mock()
        runner=Mock();runner.manage.side_effect=error
        return runner

    def test_read_timeout_retries_only_after_readonly_barrier(self):
        runner=self.setup_monitor([ExchangeError('do not expose',delivery_status='READ_FAILED',retryable=True),{'state':'MANAGING'},{'state':'MANAGING'}])
        with patch('agentrader.bot.account_runtime.runner_for',return_value=runner):
            monitor(self.engine,{});monitor(self.engine,{})
        self.assertEqual([c.kwargs['execute'] for c in runner.manage.call_args_list],[True,False,True])
        self.assertIsNone(self.store.db.execute("SELECT 1 FROM control WHERE name='bot_monitor_paused:session'").fetchone())

    def test_unknown_mutation_and_exhausted_read_retries_stay_paused(self):
        runner=self.setup_monitor(ExchangeError('hidden',-1021,delivery_status='READ_FAILED',retryable=True))
        with patch('agentrader.bot.account_runtime.runner_for',return_value=runner):
            for _ in range(4):monitor(self.engine,{})
            count=runner.manage.call_count;monitor(self.engine,{})
            self.assertEqual(runner.manage.call_count,count)
        pause=self.store.db.execute("SELECT value FROM control WHERE name='bot_monitor_paused:session'").fetchone()
        self.assertEqual(json.loads(pause[0])['reason'],'READ_RETRIES_EXHAUSTED')
        self.assertEqual(json.loads(pause[0])['diagnostic']['code'],-1021)
        self.assertNotIn('hidden',pause[0])
        self.store.runtime_health('session',dict(state='MANAGING',service_stopped=True),time.time())
        health=json.loads(self.store.db.execute("SELECT value FROM control WHERE name='runtime_health:session'").fetchone()[0])
        self.assertEqual((health['state'],health['diagnostic']['code']),('SESSION_REVIEW_REQUIRED',-1021))
        self.assertTrue(health['service_stopped'])

    def test_unknown_cancel_prevents_read_retry(self):
        runner=self.setup_monitor(ExchangeError('hidden',delivery_status='READ_FAILED',retryable=True))
        with self.store.db:
            self.store.db.execute('CREATE TABLE IF NOT EXISTS v2_cancellations(command_id TEXT,body TEXT,state TEXT)')
            self.store.db.execute("INSERT INTO v2_cancellations VALUES('cancel','{}','UNKNOWN')")
        self.assertTrue(uncertain_financial(self.store))
        with patch('agentrader.bot.account_runtime.runner_for',return_value=runner):monitor(self.engine,{})
        self.assertIsNotNone(self.store.db.execute("SELECT 1 FROM control WHERE name='bot_monitor_paused:session'").fetchone())

    def test_errors_have_safe_correlation_and_do_not_export_exception_text(self):
        job=self.f.job('CONTEXT',{})
        with patch.object(self.engine,'perform',side_effect=ExchangeError('SECRET_CANARY',-1007,delivery_status='UNKNOWN')):
            result=process_bot_once(self.inbox,factory=self.f.factory)
        self.assertEqual(result['state'],'FAILED');self.assertEqual(result['result']['diagnostic']['correlation_id'],job['job_id'])
        self.assertNotIn('SECRET_CANARY',json.dumps(result))

    def test_history_page_checkpoint_is_after_durable_page_and_never_reposts(self):
        from test_query_commands import QueryExchange
        from agentrader.bot.exchange_commands import ExchangeCommands
        x=QueryExchange();commands=ExchangeCommands(x,self.store,'owner');seen=[]
        commands.read_checkpoint=lambda:seen.append(self.store.db.execute('SELECT count(*) FROM exchange_read_pages').fetchone()[0])
        request=dict(schema_version=1,client_command_id='history-checkpoint',environment='demo',exchange='binance',product='USD-M',account_ref=commands.account_ref,operation='QUERY_HISTORY',scope={'symbol':'BTCUSDT'},parameters=dict(kind='ORDERS',start_ms=int(__import__('time').time()*1000)-1000,end_ms=int(__import__('time').time()*1000)-1,page_size=10,max_requests=5))
        prepared=commands.prepare(request);result=commands.apply(prepared['command_id'],prepared['digest'])
        self.assertEqual(result['state'],'APPLIED');self.assertEqual(seen,[1,2])
        count=len(x.calls);commands.apply(prepared['command_id'],prepared['digest']);self.assertEqual(len(x.calls),count)

    def test_frontend_operations_match_backend_mutation_contract(self):
        import re
        from agentrader.bot.exchange_commands import OPERATIONS
        source=(Path(__file__).resolve().parents[1]/'frontend/src/trading/BotLiveCommands.tsx').read_text(encoding='utf-8')
        choices=re.search(r'const\s+choices\s*=\s*(.*?);',source,re.S).group(1)
        operations=re.findall(r'''\[\s*["']([A-Z_]+)["']''',choices)
        self.assertTrue({'SET_LEVERAGE', 'INCREASE_POSITION', 'QUERY_CANCEL_TIMER'} <= set(operations))
        self.assertEqual(len(operations),len(set(operations)))
        self.assertTrue(set(operations)<=set(OPERATIONS))
        reads=re.search(r'const\s+readOnly\s*=\s*new Set\((.*?)\);',source,re.S).group(1)
        readonly=set(re.findall(r'''["']([A-Z_]+)["']''',reads))
        self.assertEqual(readonly,{op for op in operations if not OPERATIONS[op]['mutates']})

    def _resume_runner(self, result):
        from agentrader.bot.strategy_market import StrategyMark, record_mark

        def read_baseline(session_id, *, execute=False):
            offset = getattr(self.f.x, 'offset_ms', 0)
            timestamp = int(time.time() * 1000) + offset
            quote = dict(symbol='BTCUSDT', time=timestamp, markPrice='80000')
            mark = StrategyMark(quote, 'BTCUSDT', offset, self.engine.limits.max_age_seconds)
            record_mark(self.store, session_id, mark)
            return result | {'session_id': session_id}

        runner = Mock()
        runner.manage.side_effect = read_baseline
        runner.manage.return_value = result
        return runner

    def test_resume_monitor_uses_readonly_barrier_and_keeps_halt(self):
        self.engine.owned_session=Mock(return_value=dict(id='session',engine='v2',symbol='BTCUSDT',status='PROTECTED'))
        runner = self._resume_runner({'state': 'MANAGING'})
        with self.store.db:
            self.store.db.execute("INSERT INTO control VALUES('bot_monitor_paused:session','true')")
        self.store.halt('existing halt')
        job=self.f.job('PREVIEW_CONTROL',dict(kind='RESUME_MONITOR',session_id='session',close_position=False))
        review=self.engine.review('CONTROL',dict(kind='RESUME_MONITOR',session_id='session',close_position=False),dict(session_id='session',symbol='BTCUSDT',engine='v2',state='PROTECTED'),job['job_id'])
        self.inbox.claim();self.inbox.finish(job['job_id'],result=review)
        with patch('agentrader.bot.account_runtime.SingleRunner',return_value=runner):
            result=self.engine.confirm(self.inbox,dict(review_id=job['job_id'],review_digest=review['review_digest'],account_ref=self.engine.account_ref),True)
        self.assertEqual(result['state'],'MONITOR_RESUMED');self.assertFalse(runner.manage.call_args.kwargs['execute'])
        self.assertEqual(self.store.halt_reason(),'existing halt')
        self.assertIsNone(self.store.db.execute("SELECT 1 FROM control WHERE name='bot_monitor_paused:session'").fetchone())

    def test_worker_runs_management_before_and_after_a_user_job(self):
        from agentrader.application.bot_worker import run_bot_worker
        from agentrader.shared.locking import execution_lock
        from agentrader.application.bot_worker import process_bot_once

        queued = self.f.job('CONTEXT', {})
        sequence = []

        def process(*args, **kwargs):
            sequence.append('job')
            return process_bot_once(*args, **kwargs)

        with (patch('agentrader.application.bot_worker.execution_lock',
                    side_effect=lambda path=None: execution_lock(path or self.f.root/'runtime.lock')),
              patch('agentrader.application.bot_worker.monitor', side_effect=lambda *a, **k: sequence.append('monitor')),
              patch('agentrader.application.bot_worker.process_bot_once', side_effect=process)):
            run_bot_worker(self.f.settings, execute=True, once=True, factory=self.f.factory)
        self.assertEqual(sequence, ['monitor', 'job', 'monitor'])
        result = self.f.inbox.show(queued['job_id'])
        self.assertEqual(result['state'], 'SUCCEEDED', result)
        self.assertEqual(self.f.x.calls, [])

    def test_idle_worker_manages_once_per_iteration(self):
        from agentrader.application.bot_worker import run_bot_worker
        from agentrader.shared.locking import execution_lock
        with (patch('agentrader.application.bot_worker.execution_lock',
                    side_effect=lambda path=None: execution_lock(path or self.f.root/'runtime.lock')),
              patch('agentrader.application.bot_worker.monitor') as manage):
            run_bot_worker(self.f.settings, execute=True, once=True, factory=self.f.factory)
        self.assertEqual(manage.call_count, 1)
        self.assertEqual(self.f.inbox.recent(), [])
        self.assertEqual(self.f.x.calls, [])

    def test_resume_clears_only_monitor_halt_after_verified_protection(self):
        session=dict(id='session',active=True,engine='v2',symbol='BTCUSDT',status='PROTECTED')
        self.store.save_session(session);self.engine.owned_session=Mock(return_value=session)
        runner = self._resume_runner(dict(state='MANAGING', status='protected', protections_verified=2))
        def confirm(rid):
            payload=dict(kind='RESUME_MONITOR',session_id='session',close_position=False)
            job=self.f.job('PREVIEW_CONTROL',payload,rid)
            review=self.engine.review('CONTROL',payload,{},job['job_id'])
            self.inbox.claim();self.inbox.finish(job['job_id'],result=review)
            return self.engine.confirm(self.inbox,dict(review_id=job['job_id'],review_digest=review['review_digest'],account_ref=self.engine.account_ref),True)
        self.store.halt('V2 yönetim kontrolü başarısız; oturum uzlaştırılmalı.')
        with patch('agentrader.bot.account_runtime.SingleRunner',return_value=runner):
            runner.manage.return_value['protections_verified']=1
            partial=confirm('partial')
            self.assertFalse(partial['entry_halt_cleared']);self.assertTrue(self.store.halt_reason())
            runner.manage.return_value['protections_verified']=2
            self.store.save_session(session|dict(id='other'))
            multiple=confirm('multiple')
            self.assertFalse(multiple['entry_halt_cleared']);self.assertTrue(self.store.halt_reason())
            self.store.save_session(session|dict(id='other',active=False))
            result=confirm('result')
        self.assertTrue(result['entry_halt_cleared']);self.assertFalse(self.store.halt_reason())
        self.assertFalse(runner.manage.call_args.kwargs['execute'])

    def test_outcome_summary_survives_restart_without_loading_large_result(self):
        job=self.f.job('CONTEXT',{});self.inbox.claim()
        self.inbox.finish(job['job_id'],result={'state':'UNKNOWN','data':'x'*100000})
        from agentrader.application.bot_inbox import BotInbox
        row=BotInbox(self.f.settings).recent(summary=True)[0]
        self.assertEqual(row['result_state'],'UNKNOWN');self.assertIsNone(row['result'])
        self.assertLess(len(json.dumps(row)),1000)

    def test_outcome_migration_backfills_old_jobs_without_touching_result(self):
        import agentrader.migrations as migrations
        from agentrader.application.bot_inbox import checksum,encoded
        path=self.f.root/'pre-outcomes.db'
        with patch.object(migrations,'MIGRATIONS',tuple(m for m in migrations.MIGRATIONS if m[0]<15)):migrations.migrate(path)
        body=encoded({'state':'FINAL_WITH_ERRORS','data':'keep'})
        with closing(connect(path)) as db,db:
            db.execute('INSERT INTO app_bot_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?)',('old','owner','CONTEXT','{}',checksum(['owner','CONTEXT',{}]),'SUCCEEDED',1,1,body,checksum(json.loads(body)),None))
        migrations.migrate(path)
        with closing(connect(path)) as db:
            self.assertEqual(db.execute('SELECT result FROM app_bot_jobs').fetchone()[0],body)
            self.assertEqual(db.execute('SELECT result_state FROM app_bot_job_outcomes').fetchone()[0],'FINAL_WITH_ERRORS')
