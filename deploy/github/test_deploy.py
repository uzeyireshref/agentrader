"""Offline deploy-boundary checks; no cloud, credentials, broker, or real DB access."""
import hashlib
import fcntl
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

if __name__ == '__main__' and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from deploy.github import package, server_deploy as deploy
COMMIT = 'a' * 40


class BuildBoundary(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.lock = self.root / 'requirements-linux.lock'
        self.lock.write_text('fake-dep==1.0\n')
        self.deps = self.root / 'wheelhouse'
        self.deps.mkdir()
        self.wheel = self.deps / 'fake_dep-1.0-py3-none-any.whl'
        self.wheel.touch()

    def test_exact_dependency_set(self):
        package.check_dependencies(self.deps, self.lock)
        self.wheel.unlink()
        with self.assertRaisesRegex(ValueError, 'MISSING_DEPENDENCY'):
            package.check_dependencies(self.deps, self.lock)
        (self.deps / 'fake_dep-2.0-py3-none-any.whl').touch()
        with self.assertRaisesRegex(ValueError, 'UNEXPECTED_DEPENDENCY'):
            package.check_dependencies(self.deps, self.lock)

    def test_duplicate_and_link_rejected(self):
        extra = self.deps / 'fake_dep-1.0-1-py3-none-any.whl'
        extra.touch()
        with self.assertRaisesRegex(ValueError, 'UNEXPECTED_DEPENDENCY'):
            package.check_dependencies(self.deps, self.lock)
        extra.unlink()
        self.wheel.unlink()
        self.wheel.symlink_to(self.lock)
        with self.assertRaisesRegex(ValueError, 'UNEXPECTED_DEPENDENCY'):
            package.check_dependencies(self.deps, self.lock)

    def test_stale_output_not_sealed(self):
        for name in ('agentrader-1.whl', 'beta_ops.py', 'beta_notify.py',
                     'release-validation.json', 'stale.log'):
            (self.root / name).touch()
        with self.assertRaisesRegex(ValueError, 'UNEXPECTED_PACKAGE_CONTENT'):
            package.seal(self.root, COMMIT)
        self.assertFalse((self.root / 'manifest.json').exists())


class StagingBoundary(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = root
        self.incoming = root / 'incoming.tgz'
        self.pending = root / 'pending-release.tgz'
        self.pending.write_bytes(b'previous')
        (root / 'current/.venv/lib/python3.12/site-packages').mkdir(parents=True)
        self.enterContext(patch.object(deploy, 'BASE', root))
        self.enterContext(patch.object(deploy, 'INCOMING', self.incoming))
        self.activate = self.enterContext(patch.object(deploy, 'deploy', side_effect=AssertionError))
        self.enterContext(patch.object(deploy, 'run', side_effect=AssertionError))
        self.held = self.enterContext((root / 'lock').open('wb'))
        self.other = self.enterContext((root / 'lock').open('rb'))
        fcntl.flock(self.held, fcntl.LOCK_SH)
        wheel = io.BytesIO()
        with zipfile.ZipFile(wheel, 'w') as archive:
            archive.writestr('agentrader/__init__.py', 'raise AssertionError')
        self.payload = wheel.getvalue()

    def package(self, corrupt=False):
        name = 'agentrader-fixture.whl'
        manifest = dict(schema='github-readonly-deploy/1', commit=COMMIT,
                        financial_execution=False, files={name: hashlib.sha256(self.payload).hexdigest()})
        with tarfile.open(self.incoming, 'w:gz') as out:
            for key, content in [('manifest.json', json.dumps(manifest).encode()),
                                 (name, b'corrupt' if corrupt else self.payload)]:
                item = tarfile.TarInfo(key)
                item.size = len(content)
                out.addfile(item, io.BytesIO(content))

    def test_shared_only_stages_repeatedly(self):
        self.package()
        for _ in range(2):
            with (self.root / 'lock').open('rb') as fd:
                deploy.with_lock(fd, COMMIT)
            self.assertEqual(self.pending.read_bytes(), self.incoming.read_bytes())
            self.assertEqual(self.pending.stat().st_mode & 0o777, 0o600)
        self.assertTrue((self.root / 'current/.venv').is_dir())
        self.activate.assert_not_called()
        with self.assertRaises(BlockingIOError):
            fcntl.flock(self.other, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_exclusive_never_stages(self):
        fcntl.flock(self.held, fcntl.LOCK_EX)
        with self.assertRaisesRegex(SystemExit, 'DEPLOYMENT_IN_PROGRESS'):
            deploy.with_lock(self.other, COMMIT)
        self.assertEqual(self.pending.read_bytes(), b'previous')

    def test_competing_stage_never_replaces_package(self):
        with (self.root / '.stage.lock').open('a') as fd:
            fcntl.flock(fd, fcntl.LOCK_EX)
            with self.assertRaisesRegex(SystemExit, 'STAGING_IN_PROGRESS'):
                deploy.with_lock(self.other, COMMIT)
        self.assertEqual(self.pending.read_bytes(), b'previous')

    def test_invalid_package_cannot_replace_valid_one(self):
        for corrupt, commit in [(True, COMMIT), (False, 'b'*40)]:
            self.package(corrupt)
            with self.assertRaises(ValueError):
                deploy.with_lock(self.other, commit)
            self.assertEqual(self.pending.read_bytes(), b'previous')

    def test_unlocked_dispatch_preserves_deploy_checks(self):
        fcntl.flock(self.held, fcntl.LOCK_UN)
        with patch('grp.getgrnam', return_value=Mock(gr_gid=0)), patch('os.fchown'), patch('os.fchmod'):
            with patch.object(deploy, 'deploy') as activate:
                deploy.with_lock(self.other, COMMIT)
                activate.assert_called_once_with(COMMIT)
        self.assertEqual(self.pending.read_bytes(), b'previous')


class PackageBoundary(unittest.TestCase):
    def check(self, *, member='beta_ops.py', corrupt=False, extra=False, commit=COMMIT,
              financial=False, symlink=False):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            archive = root / 'package.tgz'
            data = b'accepted-file'
            manifest = {'schema': 'github-readonly-deploy/1', 'commit': commit,
                        'financial_execution': financial,
                        'files': {member: hashlib.sha256(data).hexdigest()}}
            with tarfile.open(archive, 'w:gz') as tar:
                for name, body in [('manifest.json', json.dumps(manifest).encode()),
                                   (member, b'changed' if corrupt else data)]:
                    info = tarfile.TarInfo(name)
                    info.size = len(body)
                    tar.addfile(info, io.BytesIO(body))
                if extra:
                    tar.addfile(tarfile.TarInfo('unexpected'))
                if symlink:
                    info = tarfile.TarInfo('link')
                    info.type = tarfile.SYMTYPE
                    info.linkname = '/etc/passwd'
                    tar.addfile(info)
            destination = root / 'out'
            destination.mkdir()
            return deploy.validate_archive(archive, destination, COMMIT)

    def test_valid_package(self):
        self.assertEqual(self.check()['commit'], COMMIT)

    def test_corrupt_payload(self):
        with self.assertRaisesRegex(ValueError, 'HASH_MISMATCH'):
            self.check(corrupt=True)

    def test_unlisted_file(self):
        with self.assertRaisesRegex(ValueError, 'FILES_MISMATCH'):
            self.check(extra=True)

    def test_wrong_commit(self):
        with self.assertRaisesRegex(ValueError, 'SCOPE_INVALID'):
            self.check(commit='b' * 40)

    def test_financial_package_rejected(self):
        with self.assertRaisesRegex(ValueError, 'SCOPE_INVALID'):
            self.check(financial=True)

    def test_traversal_rejected(self):
        with self.assertRaisesRegex(ValueError, 'UNSAFE_ARCHIVE'):
            self.check(member='../outside')

    def test_symlink_rejected(self):
        with self.assertRaisesRegex(ValueError, 'UNSAFE_ARCHIVE'):
            self.check(symlink=True)


class FinancialBoundary(unittest.TestCase):
    def check_state(self, *, command='read-only', guardian=False, counts=(0, 0, 0), authority=None):
        if authority is None:
            authority = Path(self.enterContext(tempfile.TemporaryDirectory()))
        db = Mock()
        db.__enter__ = Mock(return_value=db)
        db.__exit__ = Mock(return_value=False)
        cursor = Mock()
        cursor.fetchone.side_effect = [(counts[0],), (counts[1],), None, (counts[2],)]
        cursor.__iter__ = Mock(return_value=iter(()))
        db.execute.return_value = cursor
        with patch.object(deploy.subprocess, 'check_output', return_value=command), \
             patch.object(deploy.subprocess, 'run', return_value=Mock(returncode=0 if guardian else 3)), \
             patch.object(deploy, 'worker_authority_anchor', return_value=authority), \
             patch.object(deploy.sqlite3, 'connect', return_value=db):
            deploy.refuse_financial_state()

    def test_empty_readonly_state(self):
        self.check_state()

    def test_execute_flag_blocks(self):
        with self.assertRaisesRegex(ValueError, 'FINANCIAL_EXECUTION'):
            self.check_state(command='python bot-worker --execute-demo')

    def test_guardian_blocks(self):
        with self.assertRaisesRegex(ValueError, 'GUARDIAN'):
            self.check_state(guardian=True)

    def test_active_session_blocks(self):
        with self.assertRaisesRegex(ValueError, 'ACTIVE_SESSIONS'):
            self.check_state(counts=(1, 0, 0))

    def test_uncertain_intent_blocks(self):
        with self.assertRaisesRegex(ValueError, 'UNRESOLVED_INTENTS'):
            self.check_state(counts=(0, 1, 0))

    def test_pending_job_blocks(self):
        with self.assertRaisesRegex(ValueError, 'QUEUE_NOT_DRAINED'):
            self.check_state(counts=(0, 0, 1))

    def test_read_only_command_allowlist_matches_bot_catalog(self):
        from agentrader.bot.operation_catalog import OPERATIONS

        expected = {name for name, config in OPERATIONS.items() if config['mutates'] is False}
        self.assertEqual(deploy.READ_ONLY_OPERATIONS, expected)

    def test_authority_record_or_seal_blocks_even_without_active_jobs(self):
        for name in ('domain.sqlite3', 'initialized'):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as folder:
                authority = Path(folder)
                (authority / name).touch()
                with self.assertRaisesRegex(ValueError, 'EXECUTION_AUTHORITY'):
                    self.check_state(authority=authority)

    def test_activation_lock_denies_command_before_health_or_exchange_dispatch(self):
        from agentrader.shared import locking
        from agentrader.shared.config import Config
        from agentrader.shared.exchange import DemoExchange

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        lock = root / 'deploy.lock'
        lock.touch(mode=0o640)
        stat = lock.stat()
        root_metadata = Mock(st_mode=stat.st_mode, st_nlink=stat.st_nlink, st_uid=0)
        fake = DemoExchange(Config('fixture-key', 'fixture-secret'), database=root / 'execution.db')
        with lock.open('rb') as held, \
             patch.object(locking, 'managed_deployment', return_value=True), \
             patch.object(locking, 'DEPLOY_LOCK', lock), \
             patch.object(locking.os, 'fstat', return_value=root_metadata), \
             patch.object(fake, '_request') as dispatch:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            operator = subprocess.run(['flock', '--exclusive', '--nonblock', str(lock), 'true'])
            self.assertEqual(operator.returncode, 1)
            with self.assertRaisesRegex(locking.ExecutionBusy, 'DEPLOYMENT_IN_PROGRESS'):
                fake.request('POST', '/fapi/v1/order', {'symbol': 'BTCUSDT'})
            dispatch.assert_not_called()


class RollbackBoundary(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.previous = self.root / COMMIT
        self.previous.mkdir()
        self.manifest = dict(commit=COMMIT, financial_execution=False, data_contract='1' * 64)
        self.record_previous(self.manifest)
        self.marker = self.previous / 'deployed.json'
        self.marker.write_text(json.dumps(dict(self.manifest, installed_files_hash='2' * 64)))
        self.env = {}
        for key in ('AGENTRADER_WEB_DATABASE', 'AGENTRADER_EXECUTION_DATABASE', 'AGENTRADER_CHART_DATABASE'):
            path = self.root / (key + '.db')
            self.env[key] = str(path)
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE app_schema_migrations (version INTEGER, name TEXT, digest TEXT)')
                db.execute("INSERT INTO app_schema_migrations VALUES (1, 'initial', 'accepted')")
        self.schemas = deploy.database_schemas(self.env)
        self.refuse = self.enterContext(patch.object(deploy, 'refuse_financial_state'))
        self.verify = self.enterContext(patch.object(deploy, 'verify_service_configuration'))
        self.measure = deploy.installed_files_hash
        self.installed = self.enterContext(patch.object(deploy, 'installed_files_hash', return_value='2' * 64))
        self.select = self.enterContext(patch.object(deploy, 'select_release'))
        self.start = self.enterContext(patch.object(deploy, 'start_read_only'))

    def record_previous(self, manifest):
        (self.previous / 'manifest.json').write_text(json.dumps(manifest))

    def test_identical_schema_and_data_contract_allow_read_only_rollback(self):
        self.assertTrue(deploy.rollback_release(self.previous, self.manifest, self.schemas, {}, self.env))
        self.refuse.assert_called_once_with()
        self.verify.assert_called_once_with({})
        self.select.assert_called_once_with(self.previous)
        self.start.assert_called_once_with({}, self.env)

    def test_missing_or_changed_contract_keeps_manual_recovery(self):
        for contract in (None, '2' * 64):
            self.record_previous(dict(self.manifest, data_contract=contract))
            self.assertFalse(deploy.rollback_release(self.previous, self.manifest, self.schemas, {}, self.env))
        self.select.assert_not_called()
        self.start.assert_not_called()

    def test_changed_schema_keeps_manual_recovery(self):
        with sqlite3.connect(self.env['AGENTRADER_EXECUTION_DATABASE']) as db:
            db.execute('PRAGMA user_version=9')
        self.assertFalse(deploy.rollback_release(self.previous, self.manifest, self.schemas, {}, self.env))
        self.select.assert_not_called()
        self.start.assert_not_called()

    def test_renamed_migration_keeps_manual_recovery(self):
        with sqlite3.connect(self.env['AGENTRADER_WEB_DATABASE']) as db:
            db.execute("UPDATE app_schema_migrations SET name='different' WHERE version=1")
        self.assertFalse(deploy.rollback_release(self.previous, self.manifest, self.schemas, {}, self.env))
        self.select.assert_not_called()

    def test_unmarked_or_changed_previous_release_keeps_manual_recovery(self):
        self.installed.return_value = '3' * 64
        self.assertFalse(deploy.rollback_release(self.previous, self.manifest, self.schemas, {}, self.env))
        self.marker.unlink()
        self.assertFalse(deploy.rollback_release(self.previous, self.manifest, self.schemas, {}, self.env))
        self.select.assert_not_called()
        self.start.assert_not_called()

    def test_marker_must_attest_to_the_previous_manifests_contract(self):
        changed = dict(self.manifest, data_contract='4' * 64)
        self.record_previous(changed)
        self.assertFalse(deploy.rollback_release(self.previous, changed, self.schemas, {}, self.env))
        self.select.assert_not_called()

    def test_installed_identity_includes_the_runtime_launcher(self):
        env = self.previous / '.venv'
        (env / 'lib/python3.12/site-packages').mkdir(parents=True)
        (env / 'bin').mkdir()
        (env / 'pyvenv.cfg').write_text('synthetic config')
        launcher = env / 'bin/python'
        launcher.write_text('accepted launcher')
        baseline = self.measure(self.previous)
        launcher.write_text('changed launcher')
        self.assertNotEqual(self.measure(self.previous), baseline)

    def test_pending_financial_state_blocks_even_compatible_rollback(self):
        self.refuse.side_effect = ValueError('UNRESOLVED_CONTROL_REQUIRES_MANUAL_DEPLOY')
        with self.assertRaisesRegex(ValueError, 'UNRESOLVED_CONTROL'):
            deploy.rollback_release(self.previous, self.manifest, self.schemas, {}, self.env)
        self.select.assert_not_called()
        self.start.assert_not_called()

    def test_wheel_contract_depends_on_backend_bytes_and_runtime_dependencies(self):
        for name in ('requirements-linux.lock', 'beta_ops.py', 'beta_notify.py'):
            (self.root / name).write_text(name)
        wheel = self.root / 'agentrader.whl'

        def write_wheel(backend, frontend):
            with zipfile.ZipFile(wheel, 'w') as archive:
                archive.writestr('agentrader/shared/state.py', backend)
                archive.writestr('agentrader/web_assets/index.html', frontend)
            return deploy.data_contract(wheel, self.root)

        contract = write_wheel('accepted', 'old interface')
        self.assertEqual(contract, write_wheel('accepted', 'new interface'))
        self.assertNotEqual(contract, write_wheel('new contract', 'new interface'))
        (self.root / 'requirements-linux.lock').write_text('changed dependency')
        self.assertNotEqual(contract, write_wheel('accepted', 'old interface'))

    def test_previous_reader_can_read_new_fixture_when_backend_is_identical(self):
        import agentrader

        backend = Path(agentrader.__file__).resolve().parent
        reader = self.root / 'reader'
        writer = self.root / 'writer'
        for release in (reader, writer):
            shutil.copytree(backend, release / 'agentrader', ignore=shutil.ignore_patterns('__pycache__', 'web_assets'))
        store_dir = self.root / 'fixture'
        store_dir.mkdir()
        script = '''
from contextlib import closing
import json
from pathlib import Path
import sys
from agentrader.application.bot_inbox import BotInbox
from agentrader.application.service import ApplicationService
from agentrader.application.settings import WebSettings
from agentrader.shared.state import StateStore

folder = Path(sys.argv[1])
mode = sys.argv[2]
settings = WebSettings(application_database=folder/'app.db', execution_database=folder/'execution.db',
                       market_database=folder/'market.db', owner='local:fixture', token='x'*48, bot_enabled=True)
inbox = BotInbox(settings)
session = {'id': 'fixture', 'active': False, 'engine': 'v2', 'status': 'CLOSED'}
response = {'delivery_status': 'REJECTED', 'code': -2010}
outcome = {'state': 'READ_FAILED', 'reason': 'fixture'}
with closing(StateStore(settings.execution_database)) as store:
    if mode == 'write':
        ApplicationService(settings).initialize()
        store.save_session(session)
        store.halt('fixture halt')
        store.reserve('fixture', '/fapi/v1/order', {})
        store.update('fixture', 'REJECTED', response)
        job = inbox.accept({'request_id': 'fixture', 'action': 'CONTEXT', 'payload': {}})
        inbox.claim()
        inbox.finish(job['job_id'], outcome)
    else:
        assert store.sessions(active=False) == [session]
        assert store.halt_reason() == 'fixture halt'
        assert json.loads(store.intent('fixture')['response']) == response
        row, = inbox.recent()
        assert row['result'] == outcome
'''
        for release, action in ((writer, 'write'), (reader, 'read')):
            env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, (str(release), os.environ.get('PYTHONPATH')))))
            subprocess.run([sys.executable, '-B', '-c', script, str(store_dir), action], cwd=release, env=env, check=True)


if __name__ == '__main__':
    unittest.main()
