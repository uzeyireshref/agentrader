"""Defensive regression tests for restored browser sessions and live sockets."""
from contextlib import closing, nullcontext
from dataclasses import replace
from pathlib import Path
import sqlite3
import threading
import time
from unittest.mock import Mock, patch

import anyio
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from agentrader.api import session
from agentrader.api.app import create_app
from agentrader.application.bot_inbox import BotInbox
from agentrader.application.settings import WebSettings
from agentrader.maintenance.backup import create_backup, restore_drill, sha256
from agentrader.shared.restore_fence import review_required
from agentrader.shared.state import StateStore

ORIGIN = 'https://beta.example.com'
STREAM = 'wss://beta.example.com/api/market-stream?symbol=BTCUSDT&interval=15m'


@pytest.fixture
def browser(tmp_path):
    settings = WebSettings(application_database=tmp_path/'application.sqlite3',
                           execution_database=tmp_path/'execution.sqlite3',
                           market_database=tmp_path/'market.sqlite3',
                           public_origin=ORIGIN, token='fixture-'+'x'*48, bot_enabled=True)
    hub = quiet_hub()
    market = Mock()
    market.catalog.return_value = {'symbols': []}
    with TestClient(create_app(settings, market=market, hub=hub), base_url=ORIGIN) as client:
        yield settings, client, hub


def quiet_hub():
    hub = Mock()
    hub.health.side_effect = lambda: {'active':0, 'subscriptions':[]}
    return hub


def authorization(settings):
    return {'Authorization':'Bearer '+settings.token, 'Origin':ORIGIN}


def pair(client, settings):
    response = client.post('/api/session', headers=authorization(settings))
    assert response.status_code == 200
    cookie = response.cookies[session.COOKIE]
    client.cookies.clear()
    return {'Cookie':f'{session.COOKIE}={cookie}', 'Origin':ORIGIN}


def backup(settings, directory):
    create_backup(settings, directory, governor=directory.parent/'governor.sqlite3')


def restored_settings(settings, target):
    return replace(settings, application_database=target/'application.sqlite3',
                   execution_database=target/'execution.sqlite3',
                   market_database=target/'market.sqlite3')


def session_count(path):
    with closing(sqlite3.connect(path)) as db:
        return db.execute('SELECT count(*) FROM app_browser_sessions').fetchone()[0]


def test_restore_invalidates_both_saved_browser_sessions_and_allows_new_pairing(browser, tmp_path):
    settings, source, _ = browser
    first, other = pair(source, settings), pair(source, settings)
    assert first != other
    queue = BotInbox(settings)
    queue.accept(dict(request_id='running', action='CONFIRM',
        payload=dict(review_id='job-'+'c'*40, review_digest='a'*64, account_ref='b'*64, execute_demo=True)))
    queued = queue.claim()
    with closing(StateStore(settings.execution_database)) as store, store.db:
        for state in ('UNKNOWN','SUBMITTING'):
            assert store.reserve(state, '/fapi/v1/order', {'symbol':'BTCUSDT'})
            if state == 'UNKNOWN':
                store.update(state, state)
    snapshot, target = tmp_path/'backup', tmp_path/'restored'
    backup(settings, snapshot)
    assert source.delete('/api/session', headers=first).status_code == 200
    assert source.get('/api/markets', headers=first).status_code == 401
    assert source.get('/api/markets', headers=other).status_code == 200
    source_execution = sha256(settings.execution_database)
    assert restore_drill(snapshot, target, owner=settings.owner)['financial_execution_authorized'] is False
    restored = restored_settings(settings, target)
    assert session_count(restored.application_database) == 0
    assert session_count(settings.application_database) == session_count(snapshot/'application.sqlite3') == 2
    assert review_required(restored.execution_database)
    with closing(sqlite3.connect(restored.execution_database)) as db:
        assert db.execute('SELECT client_id,state FROM intents ORDER BY client_id').fetchall() == [
            ('SUBMITTING','SUBMITTING'), ('UNKNOWN','UNKNOWN')]
    result = BotInbox(restored).show(queued['job_id'])
    assert result['state'] == 'NEEDS_REVIEW' and result['automatic_resend'] is False
    assert BotInbox(restored).claim() is None
    assert BotInbox(settings).show(queued['job_id'])['state'] == 'RUNNING'
    with TestClient(create_app(restored, hub=quiet_hub()), base_url=ORIGIN) as client:
        for old in (first, other):
            assert client.get('/api/health', headers=old).status_code == 401
        assert client.get('/api/health', headers=authorization(settings)).status_code == 200
        fresh = pair(client, restored)
        assert client.get('/api/health', headers=fresh).status_code == 200
    with TestClient(create_app(restored, hub=quiet_hub()), base_url=ORIGIN) as restarted:
        assert restarted.get('/api/health', headers=fresh).status_code == 200
        assert restarted.get('/api/health', headers=first).status_code == 401
    assert sha256(settings.execution_database) == source_execution


@pytest.mark.parametrize('failure', ['session_delete','publication'])
def test_restore_does_not_publish_after_failure(browser, tmp_path, failure):
    settings, client, _ = browser
    live = pair(client, settings)
    if failure == 'session_delete':
        with closing(sqlite3.connect(settings.application_database)) as db, db:
            db.execute("""CREATE TRIGGER fixture_delete_failure BEFORE DELETE ON app_browser_sessions
                          BEGIN SELECT RAISE(ABORT,'fixture delete failure'); END""")
    snapshot, target = tmp_path/'backup', tmp_path/'restored'
    backup(settings, snapshot)
    error = sqlite3.IntegrityError if failure == 'session_delete' else OSError
    if failure == 'session_delete':
        with pytest.raises(error, match='fixture delete failure'):
            restore_drill(snapshot, target, owner=settings.owner)
    else:
        with patch.object(Path,'rename',side_effect=OSError('fixture publication failure')):
            with pytest.raises(error, match='fixture publication failure'):
                restore_drill(snapshot, target, owner=settings.owner)
    assert not target.exists()
    stage, = tmp_path.glob('.restore-*')
    assert review_required(stage/'execution.sqlite3')
    assert session_count(stage/'application.sqlite3') == int(failure == 'session_delete')
    assert client.get('/api/health', headers=live).status_code == 200


def test_old_application_backup_can_migrate_and_pair(browser, tmp_path):
    settings, _, _ = browser
    from agentrader.migrations import migrate
    snapshot, target = tmp_path/'backup', tmp_path/'restored'
    with closing(sqlite3.connect(settings.application_database)) as db, db:
        db.execute('DROP TABLE app_browser_sessions')
        db.execute('DELETE FROM app_schema_migrations WHERE version=18')
    backup(settings, snapshot)
    restore_drill(snapshot, target, owner=settings.owner)
    restored = restored_settings(settings, target)
    migrate(restored.application_database)
    assert session_count(restored.application_database) == 0
    with TestClient(create_app(restored, hub=quiet_hub()), base_url=ORIGIN) as client:
        assert client.get('/api/health', headers=pair(client, restored)).status_code == 200


def bounded_receive(socket):
    async def receive():
        with anyio.fail_after(2):
            return await socket._send_rx.receive()
    return socket.portal.call(receive)


@pytest.mark.parametrize('reason', ['logout','expiry','restore','database'])
def test_open_cookie_socket_revokes_while_feed_is_silent(browser, tmp_path, reason, caplog):
    caplog.set_level('INFO', logger='uvicorn.error.agentrader.market')
    settings, client, hub = browser
    feed = Mock()
    feed.state.packet.return_value = None
    subscribed = threading.Event()
    unsubscribe = Mock()
    feed.state.subscribe.side_effect = lambda _: subscribed.set() or unsubscribe
    hub.acquire.return_value = feed
    cookie = pair(client, settings)
    snapshot, target = tmp_path/'backup', tmp_path/'restored'
    if reason == 'restore':
        backup(settings, snapshot)
        restore_drill(snapshot, target, owner=settings.owner)
    with client.websocket_connect(STREAM, headers=cookie) as ws:
        assert subscribed.wait(2)
        if reason == 'logout':
            assert client.delete('/api/session', headers=cookie).status_code == 200
            change = {}
        elif reason == 'expiry':
            expires = int(cookie['Cookie'].split('.')[1])
            change = {'time':Mock(time=lambda:expires)}
        elif reason == 'database':
            change = {'_open_store':Mock(side_effect=sqlite3.OperationalError('fixture unavailable'))}
        else:
            read = session._open_store
            restored = restored_settings(settings, target)
            change = {'_open_store':lambda _settings, mode, **kwargs:read(restored, mode, **kwargs)}
        start = time.monotonic()
        with patch.multiple(session, **change) if change else nullcontext():
            message = bounded_receive(ws)
            assert time.monotonic()-start <= 2
            print(f'{reason}: {time.monotonic()-start:.3f}s')
            assert message['type'] == 'websocket.close' and message['code'] == 1008
            with pytest.raises(WebSocketDisconnect) as rejected:
                with client.websocket_connect(STREAM, headers=cookie):
                    pytest.fail('Invalid browser reached the feed')
            assert rejected.value.code == 1008
    expected = {'logout': 'session_revoked', 'expiry': 'session_expired',
                'restore': 'session_missing', 'database': 'session_store_unavailable'}
    assert f'phase=open reason={expected[reason]} code=1008' in caplog.text
    if reason == 'restore':
        with TestClient(create_app(restored, hub=quiet_hub()), base_url=ORIGIN) as restarted:
            with pytest.raises(WebSocketDisconnect) as rejected:
                with restarted.websocket_connect(STREAM, headers=cookie):
                    pytest.fail('A restored target accepted an invalidated session')
            assert rejected.value.code == 1008
        assert 'phase=handshake reason=session_missing_restore_context code=1008' in caplog.text
    assert cookie['Cookie'] not in caplog.text and settings.token not in caplog.text
    hub.acquire.assert_called_once()
    hub.release.assert_called_once_with(feed)
    unsubscribe.assert_called_once()


def test_another_cookie_and_bearer_remain_connected(browser):
    settings, client, hub = browser
    revoked, healthy = pair(client, settings), pair(client, settings)
    feed = Mock()
    feed.state.packet.return_value = None
    hub.acquire.return_value = feed
    with client.websocket_connect(STREAM, headers=healthy) as browser_ws, \
         client.websocket_connect(STREAM, headers=authorization(settings)) as bearer_ws:
        assert client.delete('/api/session', headers=revoked).status_code == 200
        # Both streams survive at least one idle revalidation interval.
        time.sleep(1.2)
        feed.state.packet.side_effect = lambda *args, **kwargs: (
            {'generation':1,'sequence':1,'status':'LIVE','stream_epoch':'fixture'}
            if kwargs['unchanged'] is None else None)
        for ws in (browser_ws, bearer_ws):
            assert bounded_receive(ws)['type'] == 'websocket.send'
            ws.send_text('ping')
    assert hub.release.call_count == 2


def test_revocation_during_acquire_releases_late_feed(browser):
    settings, client, hub = browser
    entered, unblock, released = threading.Event(), threading.Event(), threading.Event()
    feed = Mock()

    def acquire(*args):
        entered.set()
        assert unblock.wait(5)
        return feed

    hub.acquire.side_effect = acquire
    hub.release.side_effect = lambda _: released.set()
    cookie = pair(client, settings)
    try:
        with client.websocket_connect(STREAM, headers=cookie) as ws:
            assert entered.wait(2)
            assert client.delete('/api/session', headers=cookie).status_code == 200
            assert bounded_receive(ws)['code'] == 1008
            hub.release.assert_not_called()
            unblock.set()
            assert released.wait(2)
    finally:
        unblock.set()
    hub.release.assert_called_once_with(feed)


def test_real_sqlite_lock_closes_cookie_and_preserves_session(browser, caplog):
    settings, client, hub = browser
    caplog.set_level('INFO', logger='uvicorn.error.agentrader.market')
    feed = Mock()
    feed.state.packet.return_value = None
    subscribed = threading.Event()
    feed.state.subscribe.side_effect = lambda _: subscribed.set() or Mock()
    hub.acquire.return_value = feed
    cookie = pair(client, settings)
    with client.websocket_connect(STREAM, headers=cookie) as ws:
        assert subscribed.wait(2)
        with closing(sqlite3.connect(settings.application_database)) as db:
            assert db.execute('PRAGMA journal_mode').fetchone()[0] == 'delete'
            db.execute('BEGIN EXCLUSIVE')
            try:
                start = time.monotonic()
                assert bounded_receive(ws)['code'] == 1008
                elapsed = time.monotonic() - start
                assert elapsed <= 2
                print(f'sqlite_exclusive: {elapsed:.3f}s')
            finally:
                db.rollback()
    assert {
        'market_stream_closed phase=open reason=session_store_unavailable code=1008',
        'market_stream_closed phase=open reason=session_check_timeout code=1008',
    }.intersection(caplog.messages)
    assert client.get('/api/session', headers=cookie).json()['authenticated'] is True
    assert not settings.execution_database.exists()
    hub.release.assert_called_once_with(feed)


def test_invalid_cookie_signature_is_logged_without_credentials(browser, caplog):
    settings, client, hub = browser
    caplog.set_level('INFO', logger='uvicorn.error.agentrader.market')
    headers = pair(client, settings)
    cookie = headers['Cookie']
    headers['Cookie'] = cookie[:-1] + ('0' if cookie[-1] != '0' else '1')
    with pytest.raises(WebSocketDisconnect) as rejected:
        with client.websocket_connect(STREAM, headers=headers):
            pytest.fail('Invalid signature reached the feed')
    assert rejected.value.code == 1008
    assert 'reason=cookie_signature_invalid' in caplog.text
    assert all(value not in caplog.text for value in
               (cookie, headers['Cookie'], cookie.split('.')[2], settings.token))
    assert not settings.execution_database.exists()
    hub.acquire.assert_not_called()
