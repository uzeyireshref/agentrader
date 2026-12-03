"""Offline deploy-boundary checks; no cloud, credentials, broker, or real DB access."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location('server_deploy', Path(__file__).with_name('server_deploy.py'))
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)
COMMIT = 'a' * 40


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
    def check_state(self, *, command='read-only', guardian=False, counts=(0, 0, 0)):
        db = Mock()
        db.__enter__ = Mock(return_value=db)
        db.__exit__ = Mock(return_value=False)
        cursor = Mock()
        cursor.fetchone.side_effect = [(n,) for n in counts]
        db.execute.return_value = cursor
        with patch.object(deploy.subprocess, 'check_output', return_value=command), \
             patch.object(deploy.subprocess, 'run', return_value=Mock(returncode=0 if guardian else 3)), \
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


if __name__ == '__main__':
    unittest.main()
