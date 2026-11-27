from collections import namedtuple
from contextlib import closing
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch, MagicMock
import sys

from agentrader.application.service import ApplicationService
from agentrader.application.settings import WebSettings
from agentrader.application.bot_inbox import BotInbox, BotError
from agentrader.application.bot_worker import run_bot_worker
from agentrader.bot.plans import PlanService
from agentrader.shared.state import StateStore
from agentrader.shared.locking import execution_lock, execution_lock_path, ExecutionBusy
from agentrader.maintenance.backup import create_backup, verify_backup, restore_drill, sha256
from agentrader.maintenance.health import check_health
from agentrader.maintenance.release import storage_contract, verify_release, rollback_check
from agentrader.migrations import MIGRATIONS


class BetaMaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.settings = WebSettings(application_database=self.root/'app.sqlite3',
                                    execution_database=self.root/'execution.sqlite3',
                                    market_database=self.root/'market.sqlite3', owner='test-owner',
                                    token='a'*40, bot_enabled=True)
        self.governor = self.root/'governor.sqlite3'
        self.lock = execution_lock_path(self.settings.execution_database)
        ApplicationService(self.settings).initialize()
        self.store = StateStore(self.settings.execution_database)
        self.addCleanup(self.store.close)
        PlanService(self.store, self.settings.owner)
        self.store.reserve('keep-me', '/fapi/v1/order', {'symbol':'BTCUSDT'})
        self.store.update('keep-me', 'UNKNOWN')
        self.backup = self.root/'backup'

    def save(self, online=False):
        return create_backup(self.settings, self.backup, governor=self.governor,
                             online=online)

    def health(self, **kwargs):
        Usage = namedtuple('Usage', 'total used free')
        return check_health(self.settings, backup=self.backup, governor=self.governor,
                            api_probe=kwargs.pop('api_probe', lambda settings: True),
                            disk_usage=kwargs.pop('disk_usage', lambda path: Usage(20*1024**3, 0, 10*1024**3)), **kwargs)

    def test_wal_backup_restore_preserves_uncertain_order_and_application_jobs(self):
        BotInbox(self.settings).accept(dict(request_id='queued', action='CONTEXT', payload={}))
        self.assertEqual(self.save()['status'], 'BACKUP_CREATED')
        manifest = verify_backup(self.backup)
        self.assertEqual(manifest['files']['market'], {'state':'NOT_INITIALIZED'})
        output = self.root/'restored'
        self.assertEqual(restore_drill(self.backup, output, owner=self.settings.owner)['status'], 'RESTORE_DRILL_PASSED')
        with closing(sqlite3.connect(output/'execution.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT state FROM intents WHERE client_id=?', ('keep-me',)).fetchone(), ('UNKNOWN',))
        with closing(sqlite3.connect(output/'application.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT state FROM app_bot_jobs').fetchone(), ('PENDING',))
        self.assertTrue((output/'RESTORE_REVIEW_REQUIRED.json').exists())
        self.assertFalse((output/'market.sqlite3').exists())

    def test_online_backup_works_during_service_lease_but_does_not_claim_set_consistency(self):
        lock = self.settings.application_database.with_suffix('.sqlite3.api.lock')
        with execution_lock(lock):
            self.save(online=True)
        self.assertEqual(verify_backup(self.backup)['consistency'], 'PER_DATABASE_ONLY')

    def test_quiesced_backup_refuses_all_service_leases_without_creating_destination(self):
        for suffix in ('.api.lock','.bot-worker.lock','.worker.lock','.approval.lock'):
            with self.subTest(suffix=suffix):
                with execution_lock(self.settings.application_database.with_suffix('.sqlite3'+suffix)):
                    with self.assertRaises(ExecutionBusy):
                        self.save()
                self.assertFalse(self.backup.exists())

    def test_quiesced_backup_refuses_execution_writer(self):
        with execution_lock(self.lock), self.assertRaises(ExecutionBusy):
            self.save()
        self.assertFalse(self.backup.exists())

    def test_tampered_backup_cannot_be_restored(self):
        self.save()
        with (self.backup/'execution.sqlite3').open('ab') as stream:
            stream.write(b'bad')
        output = self.root/'restored'
        with self.assertRaisesRegex(ValueError, 'CHECKSUM'):
            restore_drill(self.backup, output, owner=self.settings.owner)
        self.assertFalse(output.exists())

    def test_corrupt_sqlite_is_not_published_as_successful_backup(self):
        self.settings.market_database.write_bytes(b'not sqlite')
        with self.assertRaises(sqlite3.Error):
            self.save()
        self.assertFalse((self.backup/'manifest.json').exists())

    def test_existing_or_wrong_owner_restore_targets_are_never_replaced(self):
        self.save()
        with self.assertRaisesRegex(ValueError, 'OWNER_MISMATCH'):
            restore_drill(self.backup, self.root/'foreign', owner='foreign')
        with self.assertRaisesRegex(ValueError, 'MUST_NOT_EXIST'):
            restore_drill(self.backup, self.root, owner=self.settings.owner)
        self.assertEqual(self.store.db.execute('SELECT state FROM intents').fetchone()[0], 'UNKNOWN')

    def test_manifest_path_traversal_is_rejected(self):
        self.save()
        target = self.backup/'manifest.json'
        manifest = json.loads(target.read_text())
        manifest['files']['execution']['file'] = '../execution.sqlite3'
        target.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, 'MANIFEST_INVALID'):
            verify_backup(self.backup)

    def test_non_object_backup_manifest_is_a_safe_cli_failure(self):
        self.save()
        (self.backup/'manifest.json').write_text('[]')
        from scripts.maintenance.beta_ops import main
        from contextlib import redirect_stdout
        import io
        output=io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(['verify-backup',str(self.backup)]),2)
        self.assertEqual(json.loads(output.getvalue())['status'],'BLOCKED')

    def test_missing_source_never_creates_empty_application_database(self):
        absent = replace(self.settings, application_database=self.root/'absent.sqlite3')
        with self.assertRaisesRegex(ValueError, 'NOT_INITIALIZED'):
            create_backup(absent, self.backup)
        self.assertFalse(absent.application_database.exists())

    def test_restored_worker_cannot_execute_automatically(self):
        (self.root/'RESTORE_REVIEW_REQUIRED.json').write_text('{}')
        with self.assertRaisesRegex(BotError, 'RESTORE_RECONCILIATION_REQUIRED'):
            run_bot_worker(self.settings, execute=True, once=True)

    def test_health_cli_probes_requested_port(self):
        from scripts.maintenance import beta_ops

        with (patch.object(beta_ops.WebSettings, 'load', return_value=self.settings),
              patch.object(beta_ops, 'probe_api', return_value=True) as probe,
              patch.object(beta_ops, 'check_health') as check,
              patch('builtins.print')):
            def check_with_probe(settings, *, api_probe, **kwargs):
                self.assertTrue(api_probe(settings))
                return {'status': 'NO_LOCAL_BLOCKER_OBSERVED'}
            check.side_effect = check_with_probe
            self.assertEqual(beta_ops.main(['health', '--port', '9012']), 0)
            probe.assert_called_once_with(self.settings, port=9012)

    def test_health_catches_stale_worker_uncertainty_and_absent_backup(self):
        value = self.health()
        self.assertEqual(value['status'], 'ATTENTION_REQUIRED')
        self.assertIn('BOT_WORKER_NOT_FRESH', value['alerts'])
        self.assertIn('EXECUTION_REVIEW_REQUIRED', value['alerts'])
        self.assertIn('BACKUP_INVALID', value['alerts'])
        self.assertNotIn(self.settings.token, json.dumps(value))
        self.assertNotIn('test-owner', json.dumps(value))
        self.assertFalse(value['financial_execution_authorized'])

    def test_health_detects_api_outage_low_disk_and_clock_rollback(self):
        self.save()
        from collections import namedtuple
        Usage = namedtuple('Usage','total used free')
        value = self.health(api_probe=lambda settings:False, disk_usage=lambda path:Usage(100,95,5), clock=lambda:1)
        for code in ('API_UNAVAILABLE','DISK_SPACE_LOW','BACKUP_NOT_FRESH'):
            self.assertIn(code, value['alerts'])

    def test_healthy_local_snapshot_does_not_claim_exchange_readiness(self):
        self.store.update('keep-me','CANCELED')
        BotInbox(self.settings).pulse(False)
        self.save()
        value = self.health()
        self.assertEqual(value['status'], 'NO_LOCAL_BLOCKER_OBSERVED', value)
        self.assertEqual(value['trading_readiness'],'UNPROVEN')
        self.assertEqual(value['exchange_access'],'NOT_CHECKED')

    def test_health_rejects_foreign_backup_even_when_fresh(self):
        self.save()
        target=self.backup/'manifest.json'
        manifest=json.loads(target.read_text())
        manifest['owner_sha256']=hashlib.sha256(b'foreign').hexdigest()
        target.write_text(json.dumps(manifest))
        self.assertIn('BACKUP_INVALID',self.health()['alerts'])

    def test_notifications_use_fixed_body_and_never_echo_webhook_secret(self):
        from scripts.maintenance.beta_notify import notify
        opener=MagicMock()
        response=opener.open.return_value.__enter__.return_value
        response.status=204
        self.assertTrue(notify('https://example.com/webhook-secret-canary',opener=opener))
        request=opener.open.call_args.args[0]
        self.assertNotIn(b'canary',request.data)
        self.assertFalse(notify('http://example.com',opener=opener))
        self.assertFalse(notify('https://user:pass@example.com',opener=opener))

    def test_cli_safe_error_does_not_echo_sensitive_paths(self):
        from scripts.maintenance.beta_ops import main
        from contextlib import redirect_stdout
        import io
        capture = io.StringIO()
        with redirect_stdout(capture):
            code = main(['verify-backup', str(self.root/'sensitive-key-canary')])
        self.assertEqual(code,2)
        self.assertNotIn('canary',capture.getvalue())

    def test_cli_server_holds_maintenance_lease_before_starting_uvicorn(self):
        from agentrader.cli.web_cli import main
        def server(*args,**kwargs):
            path=self.settings.application_database.with_suffix('.sqlite3.api.lock')
            with self.assertRaises(ExecutionBusy),execution_lock(path):
                pass
        uvicorn=MagicMock();uvicorn.run.side_effect=server
        with patch.object(WebSettings,'load',return_value=self.settings), \
                patch.dict(sys.modules,{'uvicorn':uvicorn,'agentrader.api.app':MagicMock()}):
            self.assertEqual(main(['serve']),0)

    def test_release_packaging_excludes_runtime_data_and_root_credentials(self):
        from agentrader.maintenance.release import create_release
        root=self.root/'source'
        for name,content in {
            'agentrader/web_assets/index.html':'<html>built</html>',
            'agentrader/app.py':'# runtime', 'pyproject.toml':'# config','README.md':'# docs',
            'agentrader/data/usdm_capabilities.json':'{"operations":[]}',
            'agentrader/data/local.json':'{"local":true}',
            'scripts/chart/run_chart_p7.py':'# replay',
            'docs/chart/contracts/chart-dry-run-v1.json':'{}',
            'docs/chart/contracts/chart-bot-input-v1.json':'{}',
            'scripts/maintenance/beta_ops.py':'# ops','scripts/maintenance/beta_notify.py':'# notify',
            'deploy/beta/requirements-linux.lock':'package==1.0',
            '.env':'secret-canary','data/execution.sqlite3':'private data',
            'reports/hardening-20261117/release-validation.json':json.dumps({'source_sha256':{}}),
        }.items():
            path=root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(content)
        destination=self.root/'packaged'
        with patch('agentrader.acceptance.release.verify',return_value={'status':'LOCAL_SCOPE_VERIFIED_EXTERNAL_ACCEPTANCE_PENDING'}), \
                patch('agentrader.maintenance.release.metadata.version',return_value='1.0'):
            create_release(root,destination)
        files=verify_release(destination)['files']
        from agentrader.acceptance.release import REQUIRED_PACKAGE_INPUTS
        self.assertTrue(REQUIRED_PACKAGE_INPUTS <= files.keys())
        self.assertFalse((destination/'agentrader/data/local.json').exists())
        self.assertFalse((destination/'.env').exists())
        self.assertFalse((destination/'data').exists())
        self.assertTrue((destination/'acceptance/local-validation.json').exists())
        (root/'agentrader/data/usdm_capabilities.json').unlink()
        missing_catalog = self.root/'missing-catalog'
        with patch('agentrader.acceptance.release.verify',return_value={'status':'LOCAL_SCOPE_VERIFIED_EXTERNAL_ACCEPTANCE_PENDING'}):
            with self.assertRaisesRegex(ValueError,'RELEASE_PACKAGE_INPUT_MISSING'):
                create_release(root,missing_catalog)
        self.assertFalse(missing_catalog.exists())

    def release_fixture(self):
        folder = self.root/'release'
        folder.mkdir()
        (folder/'app.py').write_text('# safe')
        manifest = dict(schema='beta-release/1', files={'app.py':sha256(folder/'app.py')},
                        storage_contract=storage_contract(self.root),
                        migrations={str(v):hashlib.sha256(json.dumps(sql).encode()).hexdigest() for v,name,sql in MIGRATIONS})
        (folder/'release-manifest.json').write_text(json.dumps(manifest))
        return folder

    def test_rollback_compatible_target_is_checked_without_switching_or_touching_data(self):
        folder = self.release_fixture()
        self.assertFalse(rollback_check(self.root, folder, self.settings)['switch_performed'])
        self.assertEqual(self.store.db.execute('SELECT state FROM intents').fetchone()[0], 'UNKNOWN')

    def test_rollback_newer_database_or_changed_storage_code_is_blocked(self):
        folder = self.release_fixture()
        with closing(sqlite3.connect(self.settings.application_database)) as db, db:
            db.execute("INSERT INTO app_schema_migrations VALUES(999,'future','hash')")
        with self.assertRaisesRegex(ValueError,'MIGRATION_INCOMPATIBLE'):
            rollback_check(self.root,folder,self.settings)
        source = self.root/'agentrader/shared'
        source.mkdir(parents=True)
        (source/'state.py').write_text('# new storage')
        with self.assertRaisesRegex(ValueError,'STORAGE_REVIEW'):
            rollback_check(self.root,folder,self.settings)

    def test_release_tamper_or_secret_file_is_detected(self):
        folder = self.release_fixture()
        verify_release(folder)
        (folder/'.env').write_text('secret')
        with self.assertRaisesRegex(ValueError,'UNEXPECTED_FILES'):
            verify_release(folder)
        (folder/'.env').unlink()
        (folder/'app.py').write_text('# changed')
        with self.assertRaisesRegex(ValueError,'CHECKSUM'):
            verify_release(folder)

    def test_installer_metadata_does_not_prevent_rollback_of_verified_code(self):
        folder=self.release_fixture()
        metadata=folder/'agentrader.egg-info'
        metadata.mkdir();(metadata/'PKG-INFO').write_text('generated by installer')
        self.assertFalse(rollback_check(self.root,folder,self.settings)['switch_performed'])

    def test_rollback_reviews_changed_application_execution_semantics(self):
        folder=self.release_fixture()
        target=self.root/'agentrader/application/bot_engine.py'
        target.parent.mkdir(parents=True)
        target.write_text('# changed execution semantics')
        with self.assertRaisesRegex(ValueError,'STORAGE_REVIEW'):
            rollback_check(self.root,folder,self.settings)
