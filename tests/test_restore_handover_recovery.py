"""Restore cutover and recovery regressions, using isolated stores and fake brokers."""
from contextlib import closing
from dataclasses import replace
import hashlib
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

import pytest

from agentrader.application.bot_inbox import BotInbox
from agentrader.maintenance.backup import create_backup, restore_drill
from agentrader.maintenance.restore_review import complete_restore_review
from agentrader.shared.locking import ExecutionBusy
from agentrader.shared.restore_fence import MARKER, review_required
import test_grid_runner as grids
import test_neutral as neutrals
from test_restore_execution_fence import FlatAccount, make_backup
import test_v2_runner as singles


def restore_settings(settings, backup, target):
    restore_drill(backup, target, owner=settings.owner)
    return replace(settings, execution_database=target / 'execution.sqlite3',
                   application_database=target / 'application.sqlite3',
                   market_database=target / 'market.sqlite3')


def complete(settings):
    exchange = FlatAccount()
    account = hashlib.sha256(exchange.config.api_key.encode()).hexdigest()
    return complete_restore_review(settings, exchange, expected_account_ref=account)


def test_restore_cannot_cut_over_during_source_send(tmp_path):
    settings, backup = make_backup(tmp_path)
    ready = tmp_path / 'sending'
    child_code = """
from pathlib import Path
import sys,time
from agentrader.shared.exchange import DemoExchange
from agentrader.shared.config import Config
class Wire:
    def perform(self,*args,**kwargs):
        Path(sys.argv[2]).touch()
        while True: time.sleep(.05)
DemoExchange(Config('restore-test-key','restore-test-secret'),database=sys.argv[1],
             transport=Wire()).request('POST','/fapi/v1/leverage')
"""
    child = subprocess.Popen([sys.executable, '-c', child_code, str(settings.execution_database), str(ready)],
                             cwd=Path(__file__).resolve().parents[1])
    try:
        deadline = time.monotonic() + 12
        while not ready.exists() and child.poll() is None and time.monotonic() < deadline:
            time.sleep(.025)
        assert ready.exists() and child.poll() is None
        restored = restore_settings(settings, backup, tmp_path / 'restored')
        with pytest.raises(ExecutionBusy):
            complete(restored)
        assert review_required(restored.execution_database)
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=10)
    with pytest.raises(ValueError, match='RESTORE_INTERRUPTED_DISPATCH_UNRECONCILED'):
        complete(restored)
    assert review_required(restored.execution_database)


def test_preexisting_unresolved_confirm_blocks_restore_exit(tmp_path):
    settings, _ = make_backup(tmp_path)
    with closing(sqlite3.connect(settings.application_database)) as app, app:
        app.execute("UPDATE app_bot_jobs SET state='RUNNING'")
    BotInbox(settings).recover()
    backup = tmp_path / 'second'
    create_backup(settings, backup, governor=tmp_path / 'unused.sqlite3')
    restored = restore_settings(settings, backup, tmp_path / 'restored')
    with pytest.raises(ValueError, match='RESTORE_APPLICATION_RECONCILIATION_REQUIRED'):
        complete(restored)
    assert review_required(restored.execution_database)


@pytest.mark.parametrize('index', [0, 1])
def test_single_replaces_terminal_protection_with_new_identity(index):
    case = singles.V2RunnerTests()
    case.setUp()
    try:
        case.authorize()
        sid = case.open()['session_id']
        old = case.store.active_session(sid)['protections'][index]['params']['clientAlgoId']
        case.x.algos[old].update(algoStatus='CANCELED', updateTime=case.x.algos[old].get('updateTime', 0) + 1)
        (case.path.parent / MARKER).touch()
        case.x.calls.clear()
        assert case.runner.manage(sid, True)['state'] == 'MANAGING'
        assert len(case.x.calls) == 1
        method, route, params = case.x.calls[0]
        assert (method, route) == ('POST', '/fapi/v1/algoOrder')
        assert params['clientAlgoId'] != old and params['closePosition'] == 'true'
        replacement = case.x.algos[params['clientAlgoId']]
        assert replacement['algoStatus'] == 'NEW'
        assert case.x.algos[old]['algoStatus'] == 'CANCELED'
        for key in ('symbol', 'type', 'triggerPrice', 'side', 'positionSide'):
            assert replacement[key] == case.x.algos[old][key]
        assert case.runner.manage(sid, True)['state'] == 'MANAGING'
        assert len(case.x.calls) == 1
        assert case.runner.book.state(sid) == 'COMMITTED'
    finally:
        case.tearDown()


@pytest.mark.parametrize('fixture', [grids.GridRunnerTests, neutrals.NeutralTests])
@pytest.mark.parametrize('restoring', [True, False])
def test_restore_reconciles_explicit_operator_close(fixture, restoring):
    case = fixture()
    case.setUp()
    try:
        sid = case.start()
        neutral = fixture is neutrals.NeutralTests
        if neutral:
            case.x.fill(case.order(0))
            case.runner.manage(sid, True)
        amount = case.x.legs['BTCUSDT', 'LONG'] if neutral else case.x.amount
        assert amount > 0
        if restoring:
            (case.path.parent / MARKER).touch()
        for order in case.x.orders.values():
            if order['status'] in ('NEW', 'PARTIALLY_FILLED'):
                order['status'] = 'CANCELED'
        for algo in case.x.algos.values():
            if algo['algoStatus'] == 'NEW':
                algo.update(algoStatus='CANCELED', updateTime=algo.get('updateTime', 0) + 1)
        params = dict(symbol='BTCUSDT', side='SELL', type='MARKET', quantity=str(amount),
                      positionSide='LONG' if neutral else 'BOTH', newClientOrderId='operator-close')
        if not neutral:
            params['reduceOnly'] = 'true'
        observed = case.x.request('POST', '/fapi/v1/order', params)
        with pytest.raises(ValueError, match='yabancı emir'):
            case.runner.manage(sid, False)
        from agentrader.maintenance.restore_operator import reconcile_operator_close
        from agentrader.shared.execution_owner import initialize_authority
        initialize_authority(case.store.path)
        with pytest.raises(ValueError):
            reconcile_operator_close(case.runner, sid, [observed['orderId'] + 100])
        assert case.runner.book.state(sid) == 'COMMITTED'
        case.x.calls.clear()
        case.x.supports_trade_cursor = True
        journal = [tuple(row) for row in case.store.db.execute(
            'SELECT client_id,state,response FROM intents ORDER BY client_id')]
        with case.store.db:
            event = 'restore_operator_close_verified' if restoring else 'operator_close_verified'
            case.store.db.execute(f"""CREATE TRIGGER fail_manual_audit BEFORE INSERT ON events
                WHEN NEW.event='{event}'
                BEGIN SELECT RAISE(ABORT, 'simulated failure'); END""")
        with pytest.raises(sqlite3.IntegrityError, match='simulated failure'):
            reconcile_operator_close(case.runner, sid, [observed['orderId']])
        assert case.store.active_session(sid) and case.runner.book.state(sid) == 'COMMITTED'
        assert case.store.db.execute(
            'SELECT 1 FROM session_trade_checkpoints WHERE session_id=?', (sid,)).fetchone() is None
        assert [tuple(row) for row in case.store.db.execute(
            'SELECT client_id,state,response FROM intents ORDER BY client_id')] == journal
        case.store.db.execute('DROP TRIGGER fail_manual_audit')
        result = reconcile_operator_close(case.runner, sid, [observed['orderId']])
        assert result['state'] == 'CLOSED'
        assert case.runner.book.state(sid) == 'RELEASED'
        assert case.store.db.execute(
            'SELECT digest FROM session_trade_checkpoints WHERE session_id=?', (sid,)).fetchone()
        assert reconcile_operator_close(case.runner, sid, [observed['orderId']])['state'] == 'CLOSED'
        assert not case.x.calls
    finally:
        case.tearDown()



def test_live_single_external_close_releases_reservation_without_broker_writes():
    from agentrader.maintenance.restore_operator import reconcile_operator_close
    from agentrader.shared.execution_owner import initialize_authority

    case = singles.V2RunnerTests()
    case.setUp()
    try:
        case.authorize()
        sid = case.open()['session_id']
        session = case.store.active_session(sid)
        stop, target = [row['params']['clientAlgoId'] for row in session['protections']]
        with case.store.db:
            case.store.db.execute('DELETE FROM single_protection_evidence WHERE session_id=?',(sid,))
            case.store.db.execute('DELETE FROM intents WHERE client_id=?',(target,))
        case.store.update(stop,'REJECTED',{'delivery_status':'NOT_SENT'})
        case.x.algos.clear()
        case.store.halt('review external close')
        original_get = case.x.get

        def get(path, params=None):
            if path == '/fapi/v3/account':
                return {'positions':original_get('/fapi/v3/positionRisk')}
            return original_get(path, params)

        case.x.get = get
        close = case.x.request('POST','/fapi/v1/order',dict(symbol='BTCUSDT',side='SELL',positionSide='BOTH',
            type='MARKET',reduceOnly='true',quantity=str(case.x.amount),newClientOrderId='external-live-close'))
        case.x.calls.clear()
        initialize_authority(case.store.path)
        assert reconcile_operator_close(case.runner,sid,[close['orderId']])['state']=='CLOSED'
        assert case.runner.book.state(sid)=='RELEASED'
        assert case.store.halt_reason()=='review external close'
        assert not case.x.calls
    finally:
        case.tearDown()


def test_idle_source_must_release_lease_and_cannot_restart_after_handover(tmp_path):
    from agentrader.maintenance.restore_review import begin_restore_handover
    from agentrader.shared.exchange import DemoExchange
    from test_restore_execution_fence import RecordingTransport

    settings, backup = make_backup(tmp_path)
    exchange = FlatAccount()
    wire = RecordingTransport()
    source = DemoExchange(exchange.config, database=settings.execution_database, transport=wire)
    source.request('POST', '/fapi/v1/leverage')
    ready = tmp_path / 'idle'
    child_code = """
import sys,time
from pathlib import Path
from agentrader.shared.locking import execution_lock,execution_lock_path
with execution_lock(execution_lock_path(sys.argv[1])):
    Path(sys.argv[2]).touch()
    while True: time.sleep(.05)
"""
    child = subprocess.Popen([sys.executable,'-c',child_code,str(settings.execution_database),str(ready)])
    try:
        deadline = time.monotonic()+12
        while not ready.exists() and child.poll() is None and time.monotonic()<deadline:
            time.sleep(.025)
        assert ready.exists()
        restored = restore_settings(settings, backup, tmp_path / 'restored')
        target = DemoExchange(exchange.config, database=restored.execution_database, transport=wire)
        assert target.get('/fapi/v3/positionRisk') == {}
        with pytest.raises(ValueError, match='RESTORE_RECONCILIATION_REQUIRED'):
            target.request('POST','/fapi/v1/leverage')
        account = hashlib.sha256(exchange.config.api_key.encode()).hexdigest()
        with pytest.raises(ExecutionBusy):
            begin_restore_handover(restored, exchange, expected_account_ref=account)
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=10)
    assert begin_restore_handover(restored, exchange, expected_account_ref=account)['status'] == 'RESTORE_HANDOVER_COMPLETED'
    assert review_required(restored.execution_database)
    with pytest.raises(ValueError, match='EXECUTION_STORE_NOT_ACTIVE'):
        source.request('POST','/fapi/v1/leverage')
    assert complete(restored)['status'] == 'RESTORE_REVIEW_COMPLETED'
    target.request('POST','/fapi/v1/leverage')
    duplicate = tmp_path / 'copy.sqlite3'
    duplicate.write_bytes(settings.execution_database.read_bytes())
    with pytest.raises(ValueError, match='EXECUTION_STORE_NOT_ACTIVE'):
        DemoExchange(exchange.config, database=duplicate, transport=wire).request('POST','/fapi/v1/leverage')
    assert wire.methods == ['POST','GET','POST']


def test_single_does_not_replace_unobservable_uncertain_stop():
    from agentrader.shared.exchange import ExchangeError

    case = singles.V2RunnerTests()
    case.setUp()
    try:
        case.authorize()
        sid = case.open()['session_id']
        cid = case.store.active_session(sid)['protections'][0]['params']['clientAlgoId']
        del case.x.algos[cid]
        case.store.update(cid,'UNKNOWN')
        (case.path.parent / MARKER).touch()
        case.x.calls.clear()
        with pytest.raises(ExchangeError):
            case.runner.manage(sid,True)
        assert case.x.calls == [] and case.store.intent(cid)['state'] == 'UNKNOWN'
        assert case.runner.book.state(sid) == 'COMMITTED'
    finally:
        case.tearDown()



def test_single_replaces_terminal_moved_stop_at_same_level():
    case = singles.V2RunnerTests()
    case.setUp()
    try:
        sid = case.break_even_plan()
        assert case.runner.manage(sid, True)['state']=='STOP_MOVED'
        session = case.store.active_session(sid)
        old = session['stop_transitions'][-1]['proposal']['params']
        case.x.algos[old['clientAlgoId']].update(algoStatus='CANCELED', updateTime=case.x.algos[old['clientAlgoId']].get('updateTime', 0) + 1)
        (case.path.parent/MARKER).touch()
        case.x.calls.clear()
        assert case.runner.manage(sid, False)['state']=='PROTECTION_REQUIRED'
        assert case.runner.manage(sid, True)['state']=='STOP_MOVED'
        assert len(case.x.calls)==1
        new = case.x.calls[0][2]
        assert new['clientAlgoId'] != old['clientAlgoId']
        assert new['triggerPrice']==old['triggerPrice'] and new['reduceOnly']=='true'
        assert case.runner.manage(sid, True)['state']=='MANAGING'
    finally:
        case.tearDown()


def test_confirm_with_exact_unconsumed_command_proof_does_not_hold_exit(tmp_path):
    import json
    from agentrader.application.bot_inbox import checksum
    from agentrader.bot.exchange_commands import ExchangeCommands
    from agentrader.shared.records import digest
    from agentrader.shared.state import StateStore

    settings, _ = make_backup(tmp_path)
    exchange = FlatAccount()
    owner=settings.owner
    account=hashlib.sha256(exchange.config.api_key.encode()).hexdigest()
    command_id='cmd-'+'c'*40
    body=dict(command_id=command_id, owner=owner, account_ref=account,
              request={'operation':'SET_LEVERAGE'})
    command_digest=digest(body)
    with closing(StateStore(settings.execution_database)) as store:
        ExchangeCommands(exchange, store, owner)
        with store.db:
            store.db.execute('INSERT INTO exchange_commands VALUES (?,?,?,?,?,?,?,NULL)',
                             (command_id,json.dumps(body),command_digest,account,owner,'SET_LEVERAGE','PREPARED'))
    inbox=BotInbox(settings)
    preview=inbox.accept(dict(request_id='preview',action='PREVIEW_COMMAND',
                             payload=dict(operation='SET_LEVERAGE',scope={},parameters={})))
    review=dict(kind='COMMAND', account_ref=account, payload=dict(command_id=command_id,digest=command_digest))
    review['review_digest']=checksum(review)
    with closing(sqlite3.connect(settings.application_database)) as app, app:
        app.execute("UPDATE app_bot_jobs SET state='SUCCEEDED',result=?,result_hash=? WHERE job_id=?",
                    (json.dumps(review),checksum(review),preview['job_id']))
    confirmed=inbox.accept(dict(request_id='confirmation',action='CONFIRM',
                                payload=dict(review_id=preview['job_id'],review_digest=review['review_digest'],
                                             account_ref=account,execute_demo=True)))
    with closing(sqlite3.connect(settings.application_database)) as app, app:
        app.execute("UPDATE app_bot_jobs SET state='RUNNING' WHERE job_id=?",(confirmed['job_id'],))
    inbox.recover()
    backup=tmp_path/'proof-backup'
    create_backup(settings,backup,governor=tmp_path/'unused.sqlite3')
    restored=restore_settings(settings,backup,tmp_path/'restored')
    assert complete(restored)['status']=='RESTORE_REVIEW_COMPLETED'
    with closing(StateStore(restored.execution_database)) as store:
        assert store.db.execute('SELECT state FROM exchange_commands').fetchone()[0]=='CANCELED'



def test_grid_operator_close_allows_completed_handover(tmp_path):
    from agentrader.application.service import ApplicationService
    from agentrader.application.settings import WebSettings
    from agentrader.bot.grid_runner import GridRunner
    from agentrader.bot.plans import PlanService
    from agentrader.maintenance.restore_operator import reconcile_operator_close
    from agentrader.maintenance.restore_review import begin_restore_handover
    from agentrader.shared.state import StateStore

    case = grids.GridRunnerTests()
    case.setUp()
    try:
        sid = case.start()
        source = WebSettings(execution_database=case.path, owner='local:test',
                             application_database=tmp_path/'app.sqlite3', market_database=tmp_path/'market.sqlite3')
        ApplicationService(source).initialize()
        from agentrader.shared.execution_owner import initialize_authority
        initialize_authority(source.execution_database)
        backup=tmp_path/'backup'
        create_backup(source,backup,governor=tmp_path/'governor.sqlite3')
        restored=restore_settings(source,backup,tmp_path/'restored')
        expected=hashlib.sha256(case.x.config.api_key.encode()).hexdigest()
        assert begin_restore_handover(restored, case.x, expected_account_ref=expected)['status']=='RESTORE_HANDOVER_COMPLETED'

        for order in case.x.orders.values():
            if order['status'] in ('NEW','PARTIALLY_FILLED'):
                order['status']='CANCELED'
        for algo in case.x.algos.values():
            if algo['algoStatus']=='NEW':
                algo.update(algoStatus='CANCELED', updateTime=algo.get('updateTime', 0) + 1)
        close = case.x.request('POST','/fapi/v1/order',dict(symbol='BTCUSDT',side='SELL',positionSide='BOTH',
            type='MARKET',reduceOnly='true',quantity=str(case.x.amount),newClientOrderId='external-close'))
        with closing(StateStore(restored.execution_database)) as store:
            runner=GridRunner(PlanService(store,source.owner),case.x,case.runner.limits)
            assert reconcile_operator_close(runner,sid,[close['orderId']])['state']=='CLOSED'
        account=FlatAccount()
        account.config=case.x.config
        assert complete_restore_review(restored,account,expected_account_ref=expected)['status']=='RESTORE_REVIEW_COMPLETED'
        assert not review_required(restored.execution_database)
    finally:
        case.tearDown()
