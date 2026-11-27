"""Restore admission and physical execution exclusion regressions."""
from contextlib import closing
import os
from pathlib import Path
import subprocess
import sys

import pytest

from agentrader.bot.plans import PlanService, example_plan
from agentrader.bot.recovery_guardian import read_lease
from agentrader.shared.config import Config
from agentrader.shared.exchange import DemoExchange
from agentrader.shared.state import StateStore


ROOT = Path(__file__).resolve().parents[1]


def test_guardian_contends_with_executor_from_another_directory(tmp_path):
    database = tmp_path / 'stores' / 'execution.sqlite3'
    cwd = tmp_path / 'guardian-cwd'
    cwd.mkdir()
    program = """
import sys
from agentrader.bot.recovery_guardian import run_guardian
from agentrader.bot.risk import RiskLimits
from agentrader.shared.config import Config

class FakeExchange:
    config = Config('restore-test-key', 'restore-test-secret')
    def sync_time(self): pass
    def get(self, *args): return {'canTrade': True}

run_guardian(sys.argv[1], 'local:test', FakeExchange, RiskLimits(),
             execute=True, iterations=2)
"""
    env = dict(os.environ, AGENTRADER_EXECUTION_DATABASE=str(database), PYTHONPATH=os.pathsep.join((str(ROOT), os.environ['PYTHONPATH'])))
    from agentrader import __main__ as cli
    from unittest.mock import patch
    # Use the same default lock entry as the executor CLI.
    with patch.dict(os.environ, {'AGENTRADER_EXECUTION_DATABASE': str(database)}):
        with cli.execution_lock():
            result = subprocess.run([sys.executable, '-c', program, str(database)],
                                    cwd=cwd, env=env, capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr.decode()
    assert not database.exists(), read_lease(database)


class RecordingTransport:
    def __init__(self):
        self.methods = []

    def perform(self, opener, request, method, base_url, **kwargs):
        self.methods.append(method)
        return {}


@pytest.mark.parametrize('method,endpoint', [
    ('POST', '/fapi/v1/order'),
    ('PUT', '/fapi/v1/order'),
    ('POST', '/fapi/v1/leverage'),
    ('POST', '/fapi/v1/countdownCancelAll'),
])
def test_restore_marker_denies_mutation_but_allows_get(tmp_path, method, endpoint):
    (tmp_path / 'RESTORE_REVIEW_REQUIRED.json').write_text('{}')
    transport = RecordingTransport()
    with closing(StateStore(tmp_path / 'execution.sqlite3')) as store:
        exchange = DemoExchange(Config('restore-test-key', 'restore-test-secret'),
                                transport=transport, store=store)
        exchange.get('/fapi/v3/positionRisk')
        with pytest.raises(ValueError, match='RESTORE_RECONCILIATION_REQUIRED'):
            exchange.request(method, endpoint)
    assert transport.methods == ['GET']


def test_restore_marker_blocks_existing_plan_authority(tmp_path):
    with closing(StateStore(tmp_path / 'execution.sqlite3')) as store:
        service = PlanService(store, 'local:test')
        plan = example_plan()
        created = service.create(plan, 'local:test')
        (tmp_path / 'RESTORE_REVIEW_REQUIRED.json').write_text('{}')
        with pytest.raises(ValueError, match='RESTORE_RECONCILIATION_REQUIRED'):
            service.authorize(plan['plan_id'], 1, created['authorization_token'], 'approve', 'local:test')


class FlatAccount:
    config = Config('restore-test-key', 'restore-test-secret')

    def sync_time(self):
        pass

    def get(self, path):
        return {'/fapi/v1/accountConfig': {'canTrade': True},
                '/fapi/v1/positionSide/dual': {'dualSidePosition': False},
                '/fapi/v3/account': {'positions': []}}.get(path, [])


def make_backup(tmp_path):
    from agentrader.application.bot_inbox import BotInbox
    from agentrader.application.service import ApplicationService
    from agentrader.application.settings import WebSettings
    from agentrader.maintenance.backup import create_backup

    source = tmp_path / 'source'
    settings = WebSettings(application_database=source / 'application.sqlite3',
                           execution_database=source / 'execution.sqlite3',
                           market_database=source / 'market.sqlite3',
                           owner='local:test', token='a' * 40, bot_enabled=True)
    ApplicationService(settings).initialize()
    BotInbox(settings).accept(dict(request_id='old', action='CONFIRM',
        payload=dict(review_id='job-' + 'c' * 40, review_digest='a' * 64, account_ref='b' * 64, execute_demo=True)))
    with closing(StateStore(settings.execution_database)) as store:
        service = PlanService(store, settings.owner)
        plan = example_plan()
        created = service.create(plan, settings.owner)
        service.authorize(plan['plan_id'], 1, created['authorization_token'], 'approve', settings.owner)
    from agentrader.shared.execution_owner import initialize_authority
    initialize_authority(settings.execution_database)
    backup = tmp_path / 'backup'
    create_backup(settings, backup, governor=source / 'governor.sqlite3')
    return settings, backup


def restored_settings(tmp_path, *, uncertain=False):
    from dataclasses import replace
    from agentrader.maintenance.backup import restore_drill

    settings, backup = make_backup(tmp_path)
    target = tmp_path / 'restored'
    restore_drill(backup, target, owner=settings.owner)
    if uncertain:
        with closing(StateStore(target / 'execution.sqlite3')) as store:
            store.reserve('old-unknown', '/fapi/v1/order', {'symbol': 'BTCUSDT'})
            store.update('old-unknown', 'UNKNOWN')
    return replace(settings, execution_database=target / 'execution.sqlite3',
                   application_database=target / 'application.sqlite3',
                   market_database=target / 'market.sqlite3')


def test_restore_cannot_publish_over_an_executor(tmp_path):
    from agentrader.maintenance.backup import restore_drill
    from agentrader.shared.locking import execution_lock, execution_lock_path

    settings, backup = make_backup(tmp_path)
    target = tmp_path / 'writer'
    with execution_lock(execution_lock_path(target / 'execution.sqlite3')):
        with pytest.raises(ValueError, match='RESTORE_DESTINATION_MUST_NOT_EXIST'):
            restore_drill(backup, target, owner=settings.owner)
    assert not (target / 'application.sqlite3').exists()


def test_restore_killed_before_publication_leaves_no_executable_destination(tmp_path):
    settings, backup = make_backup(tmp_path)
    target = tmp_path / 'restored'
    code = """
import os, sys
from unittest.mock import patch
from agentrader.maintenance.backup import restore_drill

with patch('agentrader.maintenance.backup.fence_restored_set',
           side_effect=lambda path: os._exit(77)):
    restore_drill(sys.argv[1], sys.argv[2], owner=sys.argv[3])
"""
    result = subprocess.run([sys.executable, '-c', code, str(backup), str(target), settings.owner],
                            cwd=ROOT, capture_output=True, timeout=15)
    assert result.returncode == 77, result.stderr.decode()
    assert not target.exists()
    staging, = tmp_path.glob('.restore-*')
    assert (staging / 'RESTORE_REVIEW_REQUIRED.json').is_file()


def test_review_retires_old_approvals_and_unlocks_only_after_flat_proof(tmp_path):
    import hashlib
    import sqlite3
    from agentrader.maintenance.restore_review import complete_restore_review
    from agentrader.shared.restore_fence import MARKER, review_required

    settings = restored_settings(tmp_path)
    database = settings.execution_database
    assert review_required(database)
    with closing(sqlite3.connect(settings.application_database)) as app:
        assert app.execute('SELECT state,error_code FROM app_bot_jobs').fetchone() == (
            'FAILED', 'RESTORE_RECONCILIATION_REQUIRED')
    with closing(StateStore(database)) as store:
        assert store.db.execute('SELECT state FROM plan_versions').fetchone()[0] == 'CANCELED'
        assert not store.db.execute('SELECT 1 FROM plan_slots').fetchone()
    exchange = FlatAccount()
    account = hashlib.sha256(exchange.config.api_key.encode()).hexdigest()
    transport = RecordingTransport()
    adapter = DemoExchange(exchange.config, transport=transport, database=database)
    # The durable fence independently blocks dispatch if the marker disappears.
    (database.parent / MARKER).unlink()
    with pytest.raises(ValueError, match='RESTORE_RECONCILIATION_REQUIRED'):
        adapter.request('POST', '/fapi/v1/leverage')
    handled = complete_restore_review(settings, exchange, expected_account_ref=account)
    assert handled['status'] == 'RESTORE_REVIEW_COMPLETED'
    assert not review_required(database)
    adapter.request('POST', '/fapi/v1/leverage')
    assert transport.methods == ['POST']


def test_review_preserves_ambiguous_delivery_and_retains_fence(tmp_path):
    import hashlib
    from agentrader.maintenance.restore_review import complete_restore_review
    from agentrader.shared.restore_fence import review_required

    settings = restored_settings(tmp_path, uncertain=True)
    exchange = FlatAccount()
    account = hashlib.sha256(exchange.config.api_key.encode()).hexdigest()
    with pytest.raises(ValueError, match='RESTORE_LOCAL_RECONCILIATION_REQUIRED'):
        complete_restore_review(settings, exchange, expected_account_ref=account)
    with closing(StateStore(settings.execution_database)) as store:
        assert store.intent('old-unknown')['state'] == 'UNKNOWN'
        assert review_required(store.path, store.db)


def test_review_transaction_rollback_after_marker_removal_keeps_fence(tmp_path):
    import hashlib
    import sqlite3
    from agentrader.maintenance.restore_review import complete_restore_review
    from agentrader.shared.restore_fence import MARKER, review_required

    settings = restored_settings(tmp_path)
    exchange = FlatAccount()
    account = hashlib.sha256(exchange.config.api_key.encode()).hexdigest()
    database = settings.execution_database
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("""CREATE TRIGGER abort_restore_review BEFORE INSERT ON events
            WHEN NEW.event='restore_review_completed'
            BEGIN SELECT RAISE(ABORT, 'injected failure'); END""")
    with pytest.raises(sqlite3.IntegrityError, match='injected failure'):
        complete_restore_review(settings, exchange, expected_account_ref=account)
    assert not (database.parent / MARKER).exists()
    assert review_required(database)


def test_idle_financial_worker_retains_lock_until_killed(tmp_path):
    import time
    from agentrader.shared.locking import ExecutionBusy, execution_lock, execution_lock_path

    cwd = tmp_path / 'worker-cwd'
    cwd.mkdir()
    database = tmp_path / 'shared' / 'execution.sqlite3'
    ready = tmp_path / 'ready'
    code = """
from contextlib import nullcontext
from pathlib import Path
import sys, time
from unittest.mock import patch
from agentrader.application.settings import WebSettings
from agentrader.application.bot_worker import run_bot_worker

settings = WebSettings(application_database=Path('application.sqlite3'),
                       execution_database=Path(sys.argv[1]), market_database=Path('market.sqlite3'),
                       token='a'*40, bot_enabled=True)
def sleep(_):
    Path(sys.argv[2]).touch()
    while True:
        time.sleep(.05)
with patch('agentrader.application.bot_worker.monitor'):
    run_bot_worker(settings, execute=True, factory=lambda _: nullcontext(object()), sleep=sleep)
"""
    env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(ROOT), os.environ['PYTHONPATH'])))
    child = subprocess.Popen([sys.executable, '-c', code, os.path.relpath(database, cwd), str(ready)],
                             cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 12
        while not ready.exists() and child.poll() is None and time.monotonic() < deadline:
            time.sleep(.025)
        if not ready.exists():
            child.kill()
            _, errors = child.communicate(timeout=5)
            pytest.fail(errors.decode(errors='replace'))
        with pytest.raises(ExecutionBusy), execution_lock(execution_lock_path(database)):
            pytest.fail('An idle writer still owns the financial execution domain')
        transport = RecordingTransport()
        adapter = DemoExchange(FlatAccount.config, transport=transport, database=database)
        adapter.get('/fapi/v3/positionRisk')
        with pytest.raises(ExecutionBusy):
            adapter.request('POST', '/fapi/v1/leverage')
        assert transport.methods == ['GET']
    finally:
        if child.poll() is None:
            child.kill()
        child.communicate(timeout=5)
    with execution_lock(execution_lock_path(database)):
        adapter.request('POST', '/fapi/v1/leverage')
    assert transport.methods == ['GET', 'POST']


def test_implicit_execution_store_is_independent_of_cwd(tmp_path, monkeypatch):
    from agentrader.shared.locking import execution_database, execution_lock_path

    monkeypatch.setenv('AGENTRADER_EXECUTION_DATABASE', os.path.relpath(tmp_path / 'execution.sqlite3', ROOT))
    first = execution_database()
    monkeypatch.chdir(tmp_path)
    assert execution_database() == first
    assert execution_lock_path() == execution_lock_path(first)


def test_review_competes_with_writer_before_reading_exchange(tmp_path):
    import hashlib
    from agentrader.maintenance.restore_review import complete_restore_review
    from agentrader.shared.locking import ExecutionBusy, execution_lock, execution_lock_path
    from agentrader.shared.restore_fence import review_required

    settings = restored_settings(tmp_path)

    class NoReads(FlatAccount):
        def sync_time(self):
            pytest.fail('Review cannot collect evidence while an executor owns the lock')

    exchange = NoReads()
    account = hashlib.sha256(exchange.config.api_key.encode()).hexdigest()
    with execution_lock(execution_lock_path(settings.execution_database)):
        with pytest.raises(ExecutionBusy):
            complete_restore_review(settings, exchange, expected_account_ref=account)
    assert review_required(settings.execution_database)


def test_restore_blocks_ws_delivery_before_transport(tmp_path):
    from unittest.mock import patch
    from agentrader.shared.restore_fence import MARKER, RestoreReviewRequired

    with closing(StateStore(tmp_path / 'execution.sqlite3')) as store:
        exchange = DemoExchange(FlatAccount.config, store=store, order_transport='ws')
        (tmp_path / MARKER).write_text('{}')
        with patch.object(exchange.ws_orders, 'request') as send:
            with pytest.raises(RestoreReviewRequired) as error:
                exchange.request('POST', '/fapi/v1/order')
        assert error.value.delivery_status == 'NOT_SENT'
        send.assert_not_called()


def test_review_process_killed_after_unlink_keeps_sqlite_fence(tmp_path):
    from agentrader.shared.restore_fence import MARKER, review_required

    settings = restored_settings(tmp_path)
    code = """
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
import os, sys
from agentrader.application.settings import WebSettings
from agentrader.maintenance.restore_review import complete_restore_review
from agentrader.shared.config import Config

class Flat:
    config = Config('restore-test-key', 'restore-test-secret')
    def sync_time(self): pass
    def get(self, route):
        return {'/fapi/v1/accountConfig': {'canTrade': True},
                '/fapi/v1/positionSide/dual': {'dualSidePosition': False},
                '/fapi/v3/account': {'positions': []}}.get(route, [])

folder = Path(sys.argv[1])
settings = WebSettings(application_database=folder / 'application.sqlite3',
                       execution_database=folder / 'execution.sqlite3', owner='local:test')
unlink = Path.unlink
def unlink_then_exit(path, *args, **kwargs):
    unlink(path, *args, **kwargs)
    if path.name == 'RESTORE_REVIEW_REQUIRED.json':
        os._exit(78)

with patch.object(Path, 'unlink', unlink_then_exit):
    complete_restore_review(settings, Flat(), expected_account_ref=sha256(Flat.config.api_key.encode()).hexdigest())
"""
    result = subprocess.run([sys.executable, '-c', code, str(settings.execution_database.parent)],
                            cwd=ROOT, capture_output=True, timeout=15)
    assert result.returncode == 78, result.stderr.decode()
    assert not (settings.execution_database.parent / MARKER).exists()
    assert review_required(settings.execution_database)
    old = DemoExchange(FlatAccount.config, database=tmp_path / 'source' / 'execution.sqlite3',
                       transport=RecordingTransport())
    with pytest.raises(ValueError, match='EXECUTION_STORE_NOT_ACTIVE'):
        old.request('POST', '/fapi/v1/leverage')
