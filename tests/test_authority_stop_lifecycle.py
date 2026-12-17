"""Isolated regressions for execution ownership and SINGLE stop handover."""
from contextlib import closing
import hashlib
import json
import sqlite3
from pathlib import Path
import os
import subprocess
import sys

import pytest

import test_v2_runner as singles
from test_restore_execution_fence import FlatAccount, RecordingTransport, make_backup
from test_restore_handover_recovery import complete, restore_settings
from agentrader.application.service import ApplicationService
from agentrader.application.settings import WebSettings
from agentrader.maintenance.backup import create_backup
from agentrader.maintenance.restore_review import begin_restore_handover
from agentrader.shared.exchange import DemoExchange
from agentrader.shared.state import StateStore


def adapter(database):
    return DemoExchange(FlatAccount.config, database=database, transport=RecordingTransport())


CHILD = """
import sys
from pathlib import Path
from test_authority_stop_lifecycle import adapter
try:
    adapter(Path(sys.argv[1])).request('POST','/fapi/v1/leverage')
except ValueError as exc:
    print(str(exc))
else:
    print('DISPATCHED')
"""


@pytest.mark.parametrize('override', [False, True])
def test_old_store_cannot_dispatch_with_another_authority_directory(tmp_path, override):
    settings, backup = make_backup(tmp_path)
    target = restore_settings(settings, backup, tmp_path/'restored')
    assert complete(target)['status']=='RESTORE_REVIEW_COMPLETED'
    env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(Path(__file__).resolve().parent),os.environ['PYTHONPATH'])),
               HOME=str(tmp_path/'fake-home'), USERPROFILE=str(tmp_path/'fake-home'))
    if override:
        env['AGENTRADER_AUTHORITY_DIRECTORY']=str(tmp_path/'different')
    else:
        env.pop('AGENTRADER_AUTHORITY_DIRECTORY')
    result = subprocess.run([sys.executable,'-c',CHILD,str(settings.execution_database)],
                            env=env, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    expected = 'EXECUTION_AUTHORITY_DIRECTORY_MISMATCH' if override else 'EXECUTION_STORE_NOT_ACTIVE'
    assert result.stdout.strip() == expected


def test_lost_authority_file_cannot_auto_authorize_old_store(tmp_path):
    settings, backup = make_backup(tmp_path)
    target = restore_settings(settings, backup, tmp_path/'restored')
    assert complete(target)['status']=='RESTORE_REVIEW_COMPLETED'
    directory = Path(os.environ['AGENTRADER_AUTHORITY_DIRECTORY'])
    (directory/'owner.sqlite3').unlink()
    with pytest.raises(ValueError):
        adapter(settings.execution_database).request('POST','/fapi/v1/leverage')
    assert adapter(target.execution_database).get('/fapi/v3/positionRisk') == {}


def test_normal_stop_move_allows_handover_and_read_only_management(tmp_path):
    from agentrader.bot.plans import PlanService
    from agentrader.bot.single_runner import SingleRunner

    case = singles.V2RunnerTests()
    case.setUp()
    try:
        sid = case.break_even_plan()
        assert case.runner.manage(sid,True)['state']=='STOP_MOVED'
        source = WebSettings(execution_database=case.path, owner='local:test',
                             application_database=tmp_path/'app.sqlite3', market_database=tmp_path/'market.sqlite3')
        ApplicationService(source).initialize()
        from agentrader.shared.execution_owner import initialize_authority
        initialize_authority(source.execution_database)
        backup = tmp_path/'backup'
        create_backup(source, backup, governor=tmp_path/'unused')
        target = restore_settings(source, backup, tmp_path/'restored')
        before = list(case.x.calls)
        ref = hashlib.sha256(case.x.config.api_key.encode()).hexdigest()
        assert begin_restore_handover(target,case.x,expected_account_ref=ref)['status']=='RESTORE_HANDOVER_COMPLETED'
        assert case.store.db.execute('SELECT state FROM v2_cancellations').fetchone()[0]=='TERMINAL_OBSERVED'
        with closing(StateStore(target.execution_database)) as store:
            runner=SingleRunner(PlanService(store,source.owner),case.x,case.runner.limits)
            assert runner.manage(sid,True)['state']=='MANAGING'
            assert runner.book.state(sid)=='COMMITTED'
        assert case.x.calls==before
    finally:
        case.tearDown()



def test_authority_recovery_cannot_select_old_store(tmp_path):
    from agentrader.shared.execution_owner import authority_anchor, initialize_authority, recover_authority_descriptor

    settings, backup = make_backup(tmp_path)
    target = restore_settings(settings, backup, tmp_path/'restored')
    assert complete(target)['status'] == 'RESTORE_REVIEW_COMPLETED'
    source = adapter(settings.execution_database)
    restored = adapter(target.execution_database)
    descriptor = Path(os.environ['AGENTRADER_AUTHORITY_DIRECTORY'])/'owner.sqlite3'
    for damage in ('missing', 'corrupt', 'unopenable'):
        descriptor.unlink()
        if damage == 'corrupt':
            descriptor.write_bytes(b'invalid SQLite')
        elif damage == 'unopenable':
            descriptor.mkdir()
        assert restored.get('/fapi/v3/positionRisk') == {}
        with pytest.raises((ValueError, OSError, sqlite3.Error)):
            restored.request('POST', '/fapi/v1/leverage')
        if damage == 'unopenable':
            descriptor.rmdir()
        recover_authority_descriptor()
        assert restored.request('POST', '/fapi/v1/leverage') == {}
        with pytest.raises(ValueError, match='EXECUTION_STORE_NOT_ACTIVE'):
            source.request('POST', '/fapi/v1/leverage')
    (authority_anchor()/'domain.sqlite3').unlink()
    with pytest.raises(ValueError):
        recover_authority_descriptor()
    with pytest.raises(ValueError, match='EXECUTION_AUTHORITY_ALREADY_INITIALIZED'):
        initialize_authority(settings.execution_database)


def test_first_enrollment_and_real_process_interruption(tmp_path):
    from agentrader.shared.execution_owner import initialize_authority, recover_authority_descriptor

    database = tmp_path/'state.sqlite3'
    with closing(StateStore(database)):
        pass
    exchange = adapter(database)
    assert exchange.get('/fapi/v3/positionRisk') == {}
    with pytest.raises(ValueError, match='EXECUTION_AUTHORITY_INITIALIZATION_REQUIRED'):
        exchange.request('POST','/fapi/v1/leverage')
    ready = tmp_path/'between'
    code = """
import sys,time
from pathlib import Path
import agentrader.shared.execution_owner as authority
def hold(*args):
    Path(sys.argv[2]).touch()
    while True: time.sleep(.02)
authority.install_descriptor = hold
authority.initialize_authority(Path(sys.argv[1]))
"""
    import time
    child = subprocess.Popen([sys.executable,'-c',code,str(database),str(ready)])
    try:
        deadline=time.monotonic()+12
        while not ready.exists() and child.poll() is None and time.monotonic()<deadline:
            time.sleep(.025)
        assert ready.exists() and child.poll() is None
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=10)
    with pytest.raises(ValueError, match='EXECUTION_AUTHORITY_DESCRIPTOR_MISSING'):
        exchange.request('POST','/fapi/v1/leverage')
    with pytest.raises(ValueError, match='EXECUTION_AUTHORITY_ALREADY_INITIALIZED'):
        initialize_authority(database)
    recover_authority_descriptor()
    assert exchange.request('POST','/fapi/v1/leverage') == {}


@pytest.mark.parametrize('failure', ['missing', 'wrong_identity','still_open','transaction'])
def test_stop_transition_requires_matching_terminal_proof(failure):
    from unittest.mock import patch

    from agentrader.shared.exchange import ExchangeError

    case = singles.V2RunnerTests()
    case.setUp()
    try:
        sid=case.break_even_plan()
        old=case.store.active_session(sid)['protections'][0]['params']['clientAlgoId']
        previous_get = case.x.get
        def get(route, params=None):
            reply=previous_get(route, params)
            if route == '/fapi/v1/algoOrder' and params['clientAlgoId']==old and reply['algoStatus']=='CANCELED':
                if failure=='missing':
                    raise ExchangeError('broker unavailable', delivery_status='READ_FAILED')
                if failure=='wrong_identity':
                    return reply | {'algoId':reply['algoId']+100}
                if failure=='still_open':
                    return reply | {'algoStatus':'NEW'}
            return reply
        if failure=='transaction':
            case.store.db.execute("""CREATE TEMP TRIGGER fail_stop_commit
                BEFORE UPDATE OF state ON v2_cancellations WHEN NEW.state='TERMINAL_OBSERVED'
                BEGIN SELECT RAISE(ABORT,'stop commit interrupted'); END""")
        with patch.object(case.x,'get',side_effect=get), pytest.raises((ValueError,ExchangeError,sqlite3.Error)):
            case.runner.manage(sid,True)
        assert case.store.active_session(sid)['stop_transitions'][-1]['state']=='VERIFIED'
        assert case.store.db.execute('SELECT state FROM v2_cancellations').fetchone()[0]=='ACKNOWLEDGED'
        assert case.runner.book.state(sid)=='COMMITTED'
        if failure=='transaction':
            case.store.db.execute('DROP TRIGGER fail_stop_commit')
        elif failure in ('wrong_identity', 'still_open'):
            case.x.algos[old]['updateTime'] += 1
        count=len(case.x.calls)
        assert case.runner.manage(sid,True)['state']=='STOP_MOVED'
        assert len(case.x.calls)==count
        assert case.store.db.execute('SELECT state FROM v2_cancellations').fetchone()[0]=='TERMINAL_OBSERVED'
    finally:
        case.tearDown()


def test_legacy_stop_ack_reconciles_without_mutation():
    case=singles.V2RunnerTests()
    case.setUp()
    try:
        sid=case.break_even_plan()
        assert case.runner.manage(sid,True)['state']=='STOP_MOVED'
        with case.store.db:
            case.store.db.execute("UPDATE v2_cancellations SET state='ACKNOWLEDGED'")
        before=list(case.x.calls)
        assert case.runner.manage(sid,False)['state']=='MANAGING'
        assert case.x.calls==before
        assert case.store.db.execute('SELECT state FROM v2_cancellations').fetchone()[0]=='TERMINAL_OBSERVED'
    finally:
        case.tearDown()



def test_enrollment_procedure_requires_flat_account_then_binds_store(tmp_path):
    from argparse import Namespace
    from unittest.mock import patch

    from scripts.maintenance.beta_ops import initialize_authority_command

    settings = WebSettings(execution_database=tmp_path/'execution.sqlite3',
                           application_database=tmp_path/'app.sqlite3', market_database=tmp_path/'market.sqlite3')
    broker = FlatAccount()
    ref = hashlib.sha256(broker.config.api_key.encode()).hexdigest()
    args = Namespace(account_ref=ref, adopt_legacy=False)
    original = broker.get
    with patch.object(broker,'get',side_effect=lambda route:
                      [{'positionAmt':'1'}] if route=='/dapi/v1/positionRisk' else original(route)):
        with pytest.raises(ValueError, match='RESTORE_ACCOUNT_NOT_FLAT'):
            initialize_authority_command(settings, broker, args)
    exchange = adapter(settings.execution_database)
    with pytest.raises(ValueError, match='EXECUTION_AUTHORITY_INITIALIZATION_REQUIRED'):
        exchange.request('POST','/fapi/v1/leverage')
    assert initialize_authority_command(settings, broker, args)['status']=='EXECUTION_AUTHORITY_INITIALIZED'
    assert exchange.request('POST','/fapi/v1/leverage')=={}


def test_legacy_authority_requires_explicit_migration(tmp_path):
    from agentrader.shared.execution_owner import initialize_authority, physical_identity

    database = tmp_path/'execution.sqlite3'
    with closing(StateStore(database)):
        pass
    directory = Path(os.environ['AGENTRADER_AUTHORITY_DIRECTORY'])
    directory.mkdir(parents=True,exist_ok=True)
    descriptor = directory/'owner.sqlite3'
    with closing(sqlite3.connect(descriptor)) as db, db:
        db.execute('CREATE TABLE active_store (singleton INTEGER PRIMARY KEY,path TEXT,device TEXT,inode TEXT)')
        db.execute('CREATE TABLE interrupted_dispatch (id INTEGER PRIMARY KEY)')
        db.execute('INSERT INTO active_store VALUES (1,?,?,?)',(str(database),*physical_identity(database)))
    with pytest.raises(ValueError, match='EXECUTION_AUTHORITY_EXISTING_DESCRIPTOR'):
        initialize_authority(database)
    initialize_authority(database, legacy=True)
    assert adapter(database).request('POST','/fapi/v1/leverage')=={}



def wait_until_ready(child, ready):
    import time

    end = time.monotonic()+12
    while not ready.exists() and child.poll() is None and time.monotonic()<end:
        time.sleep(.02)
    assert ready.exists() and child.poll() is None


def test_alternate_path_cannot_escape_live_target_dispatch(tmp_path, monkeypatch):
    settings, backup = make_backup(tmp_path)
    target = restore_settings(settings,backup,tmp_path/'restored')
    assert complete(target)['status']=='RESTORE_REVIEW_COMPLETED'
    ready=tmp_path/'sending'
    code = """
from pathlib import Path
import sys,time
from agentrader.shared.config import Config
from agentrader.shared.exchange import DemoExchange
class Wire:
    def perform(self,*args,**kwargs):
        Path(sys.argv[2]).touch()
        while True:time.sleep(.02)
DemoExchange(Config('restore-test-key','restore-test-secret'),database=Path(sys.argv[1]),transport=Wire()).request('POST','/fapi/v1/leverage')
"""
    child=subprocess.Popen([sys.executable,'-c',code,str(target.execution_database),str(ready)])
    try:
        wait_until_ready(child,ready)
        monkeypatch.setenv('AGENTRADER_AUTHORITY_DIRECTORY',str(tmp_path/'separate'))
        from agentrader.shared.locking import ExecutionBusy
        with pytest.raises(ExecutionBusy):
            adapter(settings.execution_database).request('POST','/fapi/v1/leverage')
    finally:
        if child.poll() is None:child.kill()
        child.wait(timeout=10)
    with pytest.raises(ValueError, match='EXECUTION_AUTHORITY_DIRECTORY_MISMATCH'):
        adapter(settings.execution_database).request('POST','/fapi/v1/leverage')


@pytest.mark.parametrize('stage', ['before_commit', 'after_commit'])
def test_stop_transition_transaction_survives_os_kill(tmp_path, stage):
    import json
    ready = tmp_path/'stop-transaction.json'
    code = """
import json,sys,tempfile,time
from pathlib import Path
from contextlib import contextmanager
from unittest.mock import patch
import agentrader.bot.single_runner as runner
from test_v2_runner import V2RunnerTests
target = Path(sys.argv[1])
stage = sys.argv[2]
tempfile.tempdir = str(target.parent)
case=V2RunnerTests()
case.setUp()
sid=case.break_even_plan()
record=case.runner._record_protection_cancellation
def pause():
    temporary=target.with_suffix('.tmp')
    temporary.write_text(json.dumps([str(case.path),sid]))
    temporary.replace(target)
    while True:time.sleep(.02)
def before_commit(*args):
    record(*args)
    pause()
transaction = runner.transaction
@contextmanager
def after_commit(store):
    with transaction(store) as db:
        yield db
    if case.runner._session(sid)['stop_transitions'][-1]['state'] == 'APPLIED':
        pause()
if stage == 'before_commit':
    with patch.object(case.runner, '_record_protection_cancellation', side_effect=before_commit):
        case.runner.manage(sid,True)
else:
    with patch.object(runner, 'transaction', after_commit):
        case.runner.manage(sid,True)
"""
    env=dict(os.environ,PYTHONPATH=os.pathsep.join((str(Path(__file__).resolve().parent), os.environ['PYTHONPATH'])))
    child=subprocess.Popen([sys.executable,'-c',code,str(ready),stage],env=env)
    try:
        wait_until_ready(child,ready)
    finally:
        if child.poll() is None:child.kill()
        child.wait(timeout=10)
    database,sid=json.loads(ready.read_text())
    with closing(StateStore(database)) as store:
        expected = ('VERIFIED', 'ACKNOWLEDGED') if stage == 'before_commit' else ('APPLIED', 'TERMINAL_OBSERVED')
        assert store.active_session(sid)['stop_transitions'][-1]['state'] == expected[0]
        assert store.db.execute('SELECT state FROM v2_cancellations').fetchone()[0] == expected[1]
        assert store.db.execute('SELECT state FROM risk_reservations').fetchone()[0]=='COMMITTED'

@pytest.mark.parametrize('rolled_back', ['ledger', 'ledger_and_seal', 'descriptor', 'seal', 'missing_seal', 'corrupt_seal'])
def test_old_generation_ledger_cannot_revive_source(tmp_path, rolled_back):
    from agentrader.shared.execution_owner import authority_anchor, recover_authority_descriptor

    settings, backup = make_backup(tmp_path)
    ledger = authority_anchor() / 'domain.sqlite3'
    seal = authority_anchor() / 'initialized'
    descriptor = Path(os.environ['AGENTRADER_AUTHORITY_DIRECTORY']) / 'owner.sqlite3'
    old_seal, old_descriptor = seal.read_bytes(), descriptor.read_bytes()
    snapshot = tmp_path / 'prior-generation.sqlite3'
    with closing(sqlite3.connect(ledger)) as source, closing(sqlite3.connect(snapshot)) as copy:
        source.backup(copy)
    target = restore_settings(settings, backup, tmp_path / 'restored')
    assert complete(target)['status'] == 'RESTORE_REVIEW_COMPLETED'
    if rolled_back.startswith('ledger'):
        snapshot.replace(ledger)
    if rolled_back in ('seal', 'ledger_and_seal'):
        seal.write_bytes(old_seal)
    if rolled_back == 'descriptor':
        descriptor.write_bytes(old_descriptor)
    if rolled_back == 'missing_seal':
        seal.unlink()
    if rolled_back == 'corrupt_seal':
        seal.write_bytes(b'{')
    with pytest.raises(ValueError):
        adapter(settings.execution_database).request('POST', '/fapi/v1/leverage')
    with pytest.raises(ValueError):
        adapter(target.execution_database).request('POST', '/fapi/v1/leverage')
    if rolled_back == 'descriptor':
        recover_authority_descriptor()
        assert adapter(target.execution_database).request('POST', '/fapi/v1/leverage') == {}
        with pytest.raises(ValueError, match='EXECUTION_STORE_NOT_ACTIVE'):
            adapter(settings.execution_database).request('POST', '/fapi/v1/leverage')
    else:
        with pytest.raises(ValueError):
            recover_authority_descriptor()
    assert adapter(target.execution_database).get('/fapi/v3/positionRisk') == {}


@pytest.mark.parametrize('terminal', ['EXPIRED', 'CANCELED', 'FINISHED'])
def test_replacement_expires_during_old_stop_cancel(terminal, monkeypatch):
    case = singles.V2RunnerTests()
    case.setUp()
    try:
        sid = case.break_even_plan()
        request = case.x.request

        def lose_stop(method, path, params=None, **kwargs):
            result = request(method, path, params, **kwargs)
            if method == 'DELETE' and path == '/fapi/v1/algoOrder':
                transition = case.runner._session(sid)['stop_transitions'][-1]
                replacement = case.x.algos[transition['proposal']['params']['clientAlgoId']]
                replacement.update(algoStatus=terminal, updateTime=replacement['updateTime'] + 1)
                if terminal == 'FINISHED':
                    cid = 'broker-stop-child'
                    child = request('POST', '/fapi/v1/order', {
                        'symbol': replacement['symbol'], 'side': replacement['side'],
                        'positionSide': replacement['positionSide'], 'type': 'MARKET',
                        'quantity': replacement['quantity'], 'newClientOrderId': cid,
                    })
                    replacement['actualOrderId'] = child['orderId']
            return result

        monkeypatch.setattr(case.x, 'request', lose_stop)
        outcome = case.runner.manage(sid, True)
        assert outcome['state'] == ('CLEANUP_REQUIRED' if terminal == 'FINISHED' else 'PROTECTION_REQUIRED')
        assert case.runner._session(sid)['stop_transitions'][-1]['state'] == 'PROTECTION_LOST'
        assert case.runner.book.state(sid) == 'COMMITTED'
        assert case.store.db.execute('SELECT state FROM v2_cancellations').fetchone()[0] == 'TERMINAL_OBSERVED'
        monkeypatch.setattr(case.x, 'request', request)
        before = len(case.x.calls)
        if terminal == 'FINISHED':
            assert case.x.amount == 0
            assert case.runner.manage(sid, False)['state'] == 'CLEANUP_REQUIRED'
            assert case.runner.book.state(sid) == 'COMMITTED'
            assert len(case.x.calls) == before
            return
        repair = case.runner.manage(sid, True)
        assert repair['state'] == 'STOP_MOVED'
        stop = case.runner._session(sid)['stop_transitions'][-1]['proposal']['params']
        assert stop['triggerPrice'] == outcome['trigger_price']
        assert stop['reduceOnly'] == 'true'
        assert case.runner.manage(sid, True)['state'] == 'MANAGING'
        assert case.runner.book.state(sid) == 'COMMITTED'
        assert len(case.x.calls) == before + 1
    finally:
        case.tearDown()


@pytest.mark.parametrize('stage', ['witness', 'ledger', 'descriptor', 'stable'])
def test_authority_transfer_survives_os_kill(tmp_path, stage):
    from agentrader.shared.execution_owner import execution_owner, recover_authority_descriptor

    settings, backup = make_backup(tmp_path)
    restored = restore_settings(settings, backup, tmp_path / 'restored')
    ready = tmp_path / 'cut-point'
    source, target = settings.execution_database, restored.execution_database
    code = """
import sys,time
from pathlib import Path
from agentrader.shared import execution_owner as authority
stage, source, target, ready = sys.argv[1:]
function = {'witness':'install_seal','ledger':'commit_transfer',
            'descriptor':'install_descriptor','stable':'install_seal'}[stage]
original = getattr(authority, function)
def crash_after(*args):
    result = original(*args)
    if stage not in ('witness', 'stable') or ('active' in args[1]) == (stage == 'stable'):
        Path(ready).touch()
        while True:
            time.sleep(.02)
    return result
setattr(authority, function, crash_after)
with authority.execution_owner(Path(source)) as db:
    authority.transfer_owner(db, Path(source), Path(target))
"""
    child = subprocess.Popen([sys.executable, '-c', code, stage, str(source), str(target), str(ready)])
    try:
        wait_until_ready(child, ready)
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=10)
    with pytest.raises(ValueError):
        with execution_owner(source):
            pytest.fail('the retired source regained authority')
    if stage != 'stable':
        with pytest.raises(ValueError, match='FRESHNESS_MISMATCH'):
            with execution_owner(target):
                pytest.fail('an incomplete transfer became executable')
        recover_authority_descriptor()
    with execution_owner(target):
        pass
    assert complete(restored)['status'] == 'RESTORE_REVIEW_COMPLETED'
    assert adapter(target).request('POST', '/fapi/v1/leverage') == {}
    with pytest.raises(ValueError, match='EXECUTION_STORE_NOT_ACTIVE'):
        adapter(source).request('POST', '/fapi/v1/leverage')


@pytest.mark.parametrize('condition', ['during_cancel', 'after_applied', 'unobservable', 'ownership_lost', 'trigger_crossed'])
def test_restore_distinguishes_moved_stop_loss_from_healthy_handover(tmp_path, monkeypatch, condition):
    from agentrader.bot.plans import PlanService
    from agentrader.bot.single_runner import SingleRunner
    from agentrader.shared.execution_owner import initialize_authority
    from agentrader.shared.exchange import ExchangeError
    from agentrader.shared.restore_fence import review_required

    case = singles.V2RunnerTests()
    case.setUp()
    try:
        sid = case.break_even_plan()
        request, get = case.x.request, case.x.get

        def change_on_cancel(method, path, params):
            result = request(method, path, params)
            if method == 'DELETE' and path == '/fapi/v1/algoOrder':
                transition = case.runner._session(sid)['stop_transitions'][-1]
                case.x.algos[transition['proposal']['params']['clientAlgoId']].update(algoStatus='EXPIRED', updateTime=case.x.algos[transition['proposal']['params']['clientAlgoId']].get('updateTime', 0) + 1)
            return result

        if condition == 'during_cancel':
            monkeypatch.setattr(case.x, 'request', change_on_cancel)
        result = case.runner.manage(sid, True)
        assert result['state'] == ('PROTECTION_REQUIRED' if condition == 'during_cancel' else 'STOP_MOVED')
        monkeypatch.setattr(case.x, 'request', request)
        session = case.runner._session(sid)
        stop = session['stop_transitions'][-1]['proposal']['params']
        target_cid = session['protections'][1]['params']['clientAlgoId']
        source = WebSettings(execution_database=case.path, owner='local:test',
                             application_database=tmp_path/'app.sqlite3', market_database=tmp_path/'market.sqlite3')
        ApplicationService(source).initialize()
        initialize_authority(source.execution_database)
        backup = tmp_path/'backup'
        create_backup(source, backup, governor=tmp_path/'unused')
        target = restore_settings(source, backup, tmp_path/'restored')
        before = list(case.x.calls)
        ref = hashlib.sha256(case.x.config.api_key.encode()).hexdigest()
        if condition == 'unobservable':
            def bad_read(path, params=None):
                if path == '/fapi/v1/algoOrder' and params['clientAlgoId'] == stop['clientAlgoId']:
                    raise ExchangeError('stop outcome not observable', delivery_status='READ_FAILED')
                return get(path, params)

            monkeypatch.setattr(case.x, 'get', bad_read)
            with pytest.raises(ExchangeError):
                begin_restore_handover(target, case.x, expected_account_ref=ref)
            assert adapter(source.execution_database).request('POST', '/fapi/v1/leverage') == {}
            assert case.x.calls == before
            return
        case.x.algos[stop['clientAlgoId']].update(algoStatus='EXPIRED', updateTime=case.x.algos[stop['clientAlgoId']].get('updateTime', 0) + 1)
        handover = begin_restore_handover(target, case.x, expected_account_ref=ref)
        assert handover['status'] == 'RESTORE_HANDOVER_RECOVERY_REQUIRED'
        assert handover['protection_recovery_sessions'] == [sid]
        assert handover['new_risk_authorized'] is False
        assert case.x.calls == before
        with closing(StateStore(target.execution_database)) as store:
            runner = SingleRunner(PlanService(store, source.owner), case.x, case.runner.limits)
            assert review_required(store.path, store.db)
            assert runner.manage(sid, False)['state'] == 'PROTECTION_REQUIRED'
            if condition == 'ownership_lost':
                case.x.amount += singles.number('.001')
                with pytest.raises(ValueError, match='sahip olunan gerçekleşmeler'):
                    runner.manage(sid, True)
                assert runner.book.state(sid) == 'COMMITTED'
                assert case.x.calls == before
                return
            if condition == 'trigger_crossed':
                case.x.price = '79999'
                assert runner.manage(sid, False)['state'] == 'EXIT_REQUIRED'
                assert runner.manage(sid, True)['state'] == 'EXIT_SUBMITTED'
                assert case.x.calls[-1][2]['reduceOnly'] == 'true'
                assert case.x.calls[-1][2]['quantity'] == stop['quantity']
                assert case.x.amount == 0
                assert runner.manage(sid, True)['state'] == 'CLEANUP_REQUIRED'
                assert len(case.x.calls) == len(before) + 1
                return
            assert runner.manage(sid, True)['state'] == 'STOP_MOVED'
            repaired = case.x.calls[-1][2]
            assert repaired['clientAlgoId'] != stop['clientAlgoId']
            for key in ('symbol', 'side', 'positionSide', 'quantity', 'triggerPrice', 'reduceOnly'):
                assert repaired[key] == stop[key]
            assert case.x.algos[target_cid]['algoStatus'] == 'NEW'
            assert runner.book.state(sid) == 'COMMITTED'
            assert runner.manage(sid, True)['state'] == 'MANAGING'
            assert len(case.x.calls) == len(before) + 1
    finally:
        case.tearDown()


@pytest.mark.parametrize('failure', ['final_read', 'unknown_post', 'wrong_stop_id'])
def test_moved_stop_uncertainty_leaves_no_false_application_or_resend(monkeypatch, failure):
    from agentrader.shared.exchange import ExchangeError

    case = singles.V2RunnerTests()
    case.setUp()
    try:
        sid = case.break_even_plan()
        get = case.x.get

        def interfere(path, params=None):
            result = get(path, params)
            if path == '/fapi/v1/algoOrder' and result.get('closePosition') != 'true':
                if any(method == 'DELETE' for method, _, _ in case.x.calls):
                    if failure == 'wrong_stop_id':
                        return result | {'algoId': result['algoId'] + 100}
                    raise ExchangeError('replacement read failed', delivery_status='READ_FAILED')
            return result

        if failure == 'unknown_post':
            case.x.algo_timeout = True
        else:
            monkeypatch.setattr(case.x, 'get', interfere)
        with pytest.raises((ValueError, ExchangeError)):
            case.runner.manage(sid, True)
        pending = case.runner._session(sid)['stop_transitions'][-1]
        assert pending['state'] == ('PREPARED' if failure == 'unknown_post' else 'VERIFIED')
        assert case.runner.book.state(sid) == 'COMMITTED'
        cid = pending['proposal']['params']['clientAlgoId']
        if failure == 'unknown_post':
            assert case.store.intent(cid)['state'] == 'UNKNOWN'
            broker_order = case.x.algos.pop(cid)
            before = list(case.x.calls)
            with pytest.raises(ExchangeError):
                case.runner.manage(sid, True)
            assert case.x.calls == before
            case.x.algos[cid] = broker_order
        elif failure == 'wrong_stop_id':
            case.x.algos[cid]['updateTime'] += 1
        monkeypatch.setattr(case.x, 'get', get)
        assert case.runner.manage(sid, True)['state'] == 'STOP_MOVED'
        assert sum(method == 'POST' and params.get('clientAlgoId') == cid
                   for method, _, params in case.x.calls) == 1
        assert sum(method == 'DELETE' for method, _, _ in case.x.calls) == 1
        assert case.store.db.execute('SELECT state FROM v2_cancellations').fetchone()[0] == 'TERMINAL_OBSERVED'
    finally:
        case.tearDown()


@pytest.mark.parametrize('status', ['TRIGGERING', 'FINISHED'])
def test_unresolved_moved_stop_blocks_second_exit_at_crossed_trigger(status):
    case = singles.V2RunnerTests()
    case.setUp()
    try:
        sid = case.break_even_plan()
        assert case.runner.manage(sid, True)['state'] == 'STOP_MOVED'
        stop = case.runner._session(sid)['stop_transitions'][-1]['proposal']['params']
        broker_stop = case.x.algos[stop['clientAlgoId']]
        broker_stop.update(algoStatus=status, updateTime=broker_stop['updateTime'] + 1)
        case.x.price = '79999'
        before = list(case.x.calls)
        with pytest.raises(ValueError, match='henüz (uzlaştırılmadı|eksik)'):
            case.runner.manage(sid, True)
        assert case.x.calls == before
        assert case.runner.book.state(sid) == 'COMMITTED'
    finally:
        case.tearDown()


@pytest.mark.parametrize('outcome', [
    'deadline', 'preflight', 'unknown', 'unproven', 'visible', 'late_visible',
    'ownership_changed', 'crossed', 'crossed_late_visible', 'repeated_deadline', 'prepared_restart',
])
def test_restore_stop_repair_after_definite_not_sent(tmp_path, monkeypatch, outcome):
    from agentrader.bot.plans import PlanService
    from agentrader.bot.single_runner import SingleRunner
    from agentrader.shared.execution_owner import execution_owner, initialize_authority
    from agentrader.shared.exchange import ExchangeError
    from agentrader.shared.mutation_deadline import MutationDeadline
    from agentrader.shared.restore_fence import check_dispatch, review_required

    case = singles.V2RunnerTests()
    case.setUp()
    try:
        sid = case.break_even_plan()
        assert case.runner.manage(sid, True)['state'] == 'STOP_MOVED'
        source_session = case.runner._session(sid)
        old_stop = source_session['stop_transitions'][-1]['proposal']['params']
        target_cid = source_session['protections'][1]['params']['clientAlgoId']
        source = WebSettings(execution_database=case.path, owner='local:test',
                             application_database=tmp_path/'app.sqlite3', market_database=tmp_path/'market.sqlite3')
        ApplicationService(source).initialize()
        initialize_authority(source.execution_database)
        create_backup(source, tmp_path/'backup', governor=tmp_path/'unused')
        target = restore_settings(source, tmp_path/'backup', tmp_path/'restored')
        case.x.algos[old_stop['clientAlgoId']].update(algoStatus='EXPIRED', updateTime=case.x.algos[old_stop['clientAlgoId']].get('updateTime', 0) + 1)
        ref = hashlib.sha256(case.x.config.api_key.encode()).hexdigest()
        assert begin_restore_handover(target, case.x, expected_account_ref=ref)['status'] == 'RESTORE_HANDOVER_RECOVERY_REQUIRED'
        before = len(case.x.calls)
        get = case.x.get
        request = case.x.request

        def checked_request(method, endpoint, params):
            check_dispatch(target.execution_database, method, endpoint, params)
            with execution_owner(target.execution_database):
                return request(method, endpoint, params)

        monkeypatch.setattr(case.x, 'request', checked_request)
        with closing(StateStore(target.execution_database)) as store:
            runner = SingleRunner(PlanService(store, source.owner), case.x, case.runner.limits)
            with monkeypatch.context() as fault:
                if outcome == 'preflight':
                    filter_reads = iter((False, True))

                    def fail_send_preflight(path, params=None):
                        if path == '/fapi/v1/exchangeInfo' and next(filter_reads):
                            raise ExchangeError('pre-dispatch read', delivery_status='READ_FAILED', retryable=True)
                        return get(path, params)

                    fault.setattr(case.x, 'get', fail_send_preflight)
                else:
                    fault.setattr(MutationDeadline, 'remaining', lambda self: 0)
                with pytest.raises(ExchangeError):
                    runner.manage(sid, True)
            first = runner._session(sid)['stop_transitions'][-1]
            first_params = first['proposal']['params']
            cid = first_params['clientAlgoId']
            assert first['state'] == 'PREPARED'
            assert store.intent(cid)['state'] == 'REJECTED'
            assert json.loads(store.intent(cid)['response'])['delivery_status'] == 'NOT_SENT'
            assert len(case.x.calls) == before
            if outcome == 'unknown':
                store.update(cid, 'UNKNOWN', {'delivery_status': 'UNKNOWN'})
            if outcome == 'unproven':
                store.update(cid, 'REJECTED')
            if outcome == 'visible':
                case.x.algos[cid] = first_params | {'algoStatus': 'NEW', 'algoId': 720, 'orderType': 'STOP_MARKET'}
            if outcome == 'ownership_changed':
                case.x.amount += singles.number('.001')
            if outcome in ('crossed', 'crossed_late_visible'):
                case.x.price = '79999'
            saved = store.intent(cid)

        with closing(StateStore(target.execution_database)) as store:
            runner = SingleRunner(PlanService(store, source.owner), case.x, case.runner.limits)
            assert review_required(store.path, store.db)
            if outcome in ('unknown', 'unproven', 'ownership_changed'):
                with pytest.raises((ExchangeError, ValueError)):
                    runner.manage(sid, True)
                assert len(case.x.calls) == before
                assert store.intent(cid) == saved
            elif outcome == 'visible':
                with pytest.raises(ValueError, match='borsada görünüyor'):
                    runner.manage(sid, True)
                assert len(case.x.calls) == before
                assert json.loads(store.intent(cid)['response']) == json.loads(saved['response']) | {'broker_observed': True}
                del case.x.algos[cid]
                with pytest.raises(ValueError):
                    runner.manage(sid, True)
                assert len(case.x.calls) == before
            elif outcome in ('late_visible', 'crossed_late_visible'):
                def reveal_after_initial_lookup(path, params=None):
                    if path == '/fapi/v1/algoOrder' and params['clientAlgoId'] == cid:
                        session = store.active_session(sid)
                        if (session['stop_transitions'][-1].get('retry_of') == cid
                                or any('stage_index' not in p for p in session['exits'])):
                            return first_params | {'algoStatus': 'NEW', 'algoId': 720, 'orderType': 'STOP_MARKET'}
                    return get(path, params)

                with monkeypatch.context() as visibility:
                    visibility.setattr(case.x, 'get', reveal_after_initial_lookup)
                    with pytest.raises(ValueError, match='borsada görünüyor'):
                        runner.manage(sid, True)
                assert len(case.x.calls) == before
                assert json.loads(store.intent(cid)['response']) == json.loads(saved['response']) | {'broker_observed': True}
                session = store.active_session(sid)
                next_id = (session['exits'][-1]['params']['newClientOrderId'] if outcome == 'crossed_late_visible'
                           else session['stop_transitions'][-1]['proposal']['params']['clientAlgoId'])
                assert json.loads(store.intent(next_id)['response'])['delivery_status'] == 'NOT_SENT'
                with pytest.raises(ValueError):
                    runner.manage(sid, True)
                assert len(case.x.calls) == before
            elif outcome == 'prepared_restart':
                def interrupt_before_reserve(*args, **kwargs):
                    raise SystemExit(42)

                with monkeypatch.context() as interrupt:
                    interrupt.setattr(runner, '_post', interrupt_before_reserve)
                    with pytest.raises(SystemExit):
                        runner.manage(sid, True)
                prepared = runner._session(sid)['stop_transitions'][-1]
                assert prepared['retry_of'] == cid
                assert store.intent(prepared['proposal']['params']['clientAlgoId']) is None
                assert runner.manage(sid, True)['state'] == 'STOP_MOVED'
                assert case.x.calls[-1][2] == prepared['proposal']['params']
                assert len(case.x.calls) == before + 1
            elif outcome == 'crossed':
                assert runner.manage(sid, False)['state'] == 'EXIT_REQUIRED'
                assert runner.manage(sid, True)['state'] == 'EXIT_SUBMITTED'
                assert case.x.calls[-1][2]['reduceOnly'] == 'true'
                assert case.x.amount == 0
                assert len(case.x.calls) == before + 1
            else:
                assert runner.manage(sid, False)['state'] == 'PROTECTION_REQUIRED'
                if outcome == 'repeated_deadline':
                    with monkeypatch.context() as expiration:
                        expiration.setattr(MutationDeadline, 'remaining', lambda self: 0)
                        with pytest.raises(ExchangeError):
                            runner.manage(sid, True)
                    second = runner._session(sid)['stop_transitions'][-1]
                    assert second['retry_of'] == cid
                    assert store.intent(cid) == saved
                    cid = second['proposal']['params']['clientAlgoId']
                    saved = store.intent(cid)
                    assert json.loads(saved['response'])['delivery_status'] == 'NOT_SENT'
                    assert len(case.x.calls) == before
                assert runner.manage(sid, True)['state'] == 'STOP_MOVED'
                history = runner._session(sid)['stop_transitions']
                assert history[-2]['state'] == 'NOT_SENT'
                assert history[-1]['retry_of'] == cid
                repaired = case.x.calls[-1][2]
                assert repaired['clientAlgoId'] != cid
                assert {k: v for k, v in repaired.items() if k != 'clientAlgoId'} == {
                    k: v for k, v in first_params.items() if k != 'clientAlgoId'}
                assert store.intent(cid) == saved
                assert runner.manage(sid, True)['state'] == 'MANAGING'
                assert len(case.x.calls) == before + 1
            assert case.x.algos[target_cid]['algoStatus'] == 'NEW'
            assert runner.book.state(sid) == 'COMMITTED'
    finally:
        case.tearDown()
