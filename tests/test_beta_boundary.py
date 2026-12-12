"""Remote pilot access must fail closed without changing local defaults."""
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from agentrader.api.app import create_app
from agentrader.api.session import COOKIE
from agentrader.application.settings import WebSettings


class BetaBoundaryTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.settings = WebSettings(
            application_database=folder / 'application.sqlite3',
            execution_database=folder / 'execution.sqlite3',
            market_database=folder / 'market.sqlite3',
            token='test-' + 'x' * 40, public_origin='https://beta.example.com',
        )
        self.auth = {'Authorization': 'Bearer ' + self.settings.token}
        self.market = Mock()
        self.market.catalog.return_value = {'symbols': []}
        self.hub = Mock()
        self.client = self.enterContext(TestClient(
            create_app(self.settings, market=self.market, hub=self.hub),
            base_url=self.settings.public_origin,
        ))

    def test_remote_settings_require_https_token_and_no_auto_login(self):
        for changes in (
            {'public_origin': 'http://beta.example.com'},
            {'public_origin': 'https://beta.example.com/'},
            {'public_origin': 'https://user@beta.example.com'},
            {'public_origin': 'https://beta.example.com:99999'},
            {'public_origin': 'https://beta.example.com?x=1'},
            {'token': ''}, {'local_auto_login': True},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(self.settings, **changes)

    def test_all_remote_data_reads_and_writes_require_authentication(self):
        for path in ('/api/health', '/api/markets', '/api/chart-actor', '/api/status'):
            self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.post('/api/workspaces/w/drawings', json={}).status_code, 401)
        self.market.catalog.assert_not_called()
        response = self.client.get('/api/markets', headers=self.auth)
        self.assertEqual(response.status_code, 200)

    def test_host_origin_and_spoofed_forwarding_headers_are_rejected(self):
        for headers, status in (
            ({'host': 'localhost'}, 400),
            ({'origin': 'https://evil.example.com'}, 403),
            ({'origin': 'http://beta.example.com'}, 403),
            ({'host': 'evil.example.com', 'x-forwarded-host': 'beta.example.com'}, 400),
        ):
            self.assertEqual(self.client.get('/api/markets', headers=self.auth | headers).status_code, status)
        self.assertEqual(self.client.get('/api/markets', headers=self.auth | {
            'origin': self.settings.public_origin,
        }).status_code, 200)

    def test_public_host_and_origin_accept_case_and_default_port(self):
        headers = self.auth | {'host': 'Beta.Example.com:443', 'origin': 'https://BETA.example.com:443'}
        self.assertEqual(self.client.get('/api/markets', headers=headers).status_code, 200)
        headers['host'] = 'beta.example.com:444'
        self.assertEqual(self.client.get('/api/markets', headers=headers).status_code, 400)

    def test_pair_intent_conflict_preserves_session_and_late_cookie_is_rejected(self):
        marker = 'agentrader_pair_intent'
        def pair(intent):
            self.client.cookies.set(marker, intent)
            response = self.client.post('/api/session', headers={
                **self.auth, 'X-Agentrader-Pair-Intent': intent,
            })
            self.assertEqual(response.status_code, 200)
            return response

        older = pair('a' * 32)
        current = pair('b' * 32)
        conflict = self.client.post('/api/session')
        self.assertEqual(conflict.status_code, 409)
        self.assertNotIn('set-cookie', conflict.headers)
        self.assertEqual(self.client.get('/api/session').json()['session_owner'],
                         current.json()['session_owner'])

        stale = {'Cookie': f"{COOKIE}={older.cookies[COOKIE]}; {marker}={'b' * 32}"}
        self.assertFalse(self.client.get('/api/session', headers=stale).json()['authenticated'])
        self.assertEqual(self.client.get('/api/markets', headers=stale).status_code, 401)

    def test_secure_cookie_pairing_logout_and_no_proxy_auto_login(self):
        response = self.client.post('/api/session', headers={
            'sec-fetch-site': 'same-origin', 'x-agentrader-local-session': '1',
        })
        self.assertEqual(response.status_code, 401)
        response = self.client.post('/api/session', headers=self.auth)
        self.assertEqual(response.status_code, 200)
        cookie = response.headers['set-cookie']
        for flag in ('Secure', 'HttpOnly', 'SameSite=strict', 'Path=/;'):
            self.assertIn(flag, cookie)
        self.assertNotIn(self.settings.token, cookie)
        self.assertEqual(self.client.get('/api/markets').status_code, 200)
        self.client.delete('/api/session')
        self.assertEqual(self.client.get('/api/markets').status_code, 401)

    def test_websocket_denies_anonymous_wrong_origin_and_wrong_host_before_feed(self):
        for headers in (
            {'origin': self.settings.public_origin},
            self.auth | {'origin': 'https://evil.example.com'},
            self.auth | {'origin': self.settings.public_origin, 'host': 'localhost'},
            self.auth,
        ):
            with self.subTest(headers=list(headers)), self.assertRaises(WebSocketDisconnect) as caught:
                with self.client.websocket_connect('/api/market-stream?symbol=BTCUSDT&interval=15m', headers=headers):
                    self.fail('Forbidden socket accepted')
            self.assertEqual(caught.exception.code, 1008)
        self.hub.acquire.assert_not_called()

    def test_mark_stream_uses_authenticated_socket_and_accepts_only_fresh_mark(self):
        import time
        from agentrader.api.market import mark_packet
        url = 'wss://beta.example.com/api/market-stream?symbol=ETHUSDT&price_type=MARK_PRICE'
        headers = {'origin': self.settings.public_origin}
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect(url, headers=headers):
                pass
        self.client.post('/api/session', headers=self.auth)
        now = int(time.time()*1000)
        frame = dict(e='markPriceUpdate', s='ETHUSDT', E=now, p='1462.50')
        for change in (dict(s='BTCUSDT'), dict(E=now-15001), dict(E=now+1), dict(e='kline'), dict(p='NaN'), dict(p='0')):
            self.assertIsNone(mark_packet(frame | change, 'ETHUSDT', now, 0))
        self.assertIsNone(mark_packet(frame, 'ETHUSDT', now, now))
        with patch('agentrader.api.market.PublicSocket') as socket:
            def receive():
                time.sleep(.01)
                return frame
            socket.return_value.receive.side_effect = receive
            with self.client.websocket_connect(url, headers=headers) as ws:
                packet = ws.receive_json()
                self.assertGreaterEqual(packet.pop('stream_started_at'), now)
                self.assertEqual(packet, dict(type='MARK_PRICE', symbol='ETHUSDT', price='1462.50', time=now))
            socket.assert_called_once_with('ETHUSDT', None)

    def test_websocket_accepts_secure_session_through_loopback_proxy(self):
        self.client.post('/api/session', headers=self.auth)
        from agentrader.shared.market_feed import FeedUnavailable
        self.hub.acquire.side_effect = FeedUnavailable('test unavailable')
        with self.client.websocket_connect('wss://beta.example.com/api/market-stream?symbol=BTCUSDT&interval=15m',
                                           headers={'origin': self.settings.public_origin}) as ws:
            self.assertEqual(ws.receive_json()['code'], 'MARKET_UNAVAILABLE')
        self.hub.acquire.assert_called_once_with('BTCUSDT', '15m')

    def test_logout_revokes_one_browser_for_http_and_new_websocket(self):
        from agentrader.shared.market_feed import FeedUnavailable
        first=self.client.post('/api/session',headers=self.auth).cookies[COOKIE]
        second=self.client.post('/api/session',headers=self.auth).cookies[COOKIE]
        self.assertNotEqual(first,second)
        self.client.cookies.clear()
        origin={'Origin':self.settings.public_origin}
        first_headers=origin|{'Cookie':f'{COOKIE}={first}'}
        second_headers=origin|{'Cookie':f'{COOKIE}={second}'}
        for headers in (first_headers,second_headers):
            self.assertEqual(self.client.get('/api/markets',headers=headers).status_code,200)
        for _ in range(2):
            self.assertEqual(self.client.delete('/api/session',headers=first_headers).status_code,200)
        self.assertEqual(self.client.get('/api/markets',headers=first_headers).status_code,401)
        self.assertEqual(self.client.get('/api/markets',headers=second_headers).status_code,200)
        self.assertEqual(self.client.get('/api/markets',headers=self.auth).status_code,200)
        url='wss://beta.example.com/api/market-stream?symbol=BTCUSDT&interval=15m'
        with self.assertRaises(WebSocketDisconnect) as rejected:
            with self.client.websocket_connect(url,headers=first_headers):
                self.fail('Revoked session accepted')
        self.assertEqual(rejected.exception.code,1008)
        self.hub.acquire.assert_not_called()
        self.hub.acquire.side_effect=FeedUnavailable('fixture')
        with self.client.websocket_connect(url,headers=second_headers) as ws:
            self.assertEqual(ws.receive_json()['code'],'MARKET_UNAVAILABLE')

    def test_cookie_store_failure_fails_closed_without_disabling_bearer(self):
        import sqlite3
        self.assertEqual(self.client.post('/api/session',headers=self.auth).status_code,200)
        with patch('agentrader.api.session._open_store',side_effect=sqlite3.DatabaseError):
            self.assertEqual(self.client.get('/api/markets').status_code,401)
            self.assertEqual(self.client.delete('/api/session').status_code,503)
            self.assertEqual(self.client.get('/api/markets',headers=self.auth).status_code,200)

    def test_legacy_signed_cookie_requires_pairing_again(self):
        import hashlib
        import hmac
        import time
        expires=int(time.time())+60
        digest=hmac.new(self.settings.token.encode(),f'agentrader-local-browser-v1:{expires}'.encode(),hashlib.sha256).hexdigest()
        headers={'Cookie':f'{COOKIE}={expires}.{digest}'}
        self.assertEqual(self.client.get('/api/markets',headers=headers).status_code,401)
        self.assertEqual(self.client.post('/api/session',headers=headers).status_code,401)
        self.assertEqual(self.client.post('/api/session',headers=self.auth).status_code,200)

    def test_internal_http_proxy_transport_preserves_external_origin(self):
        with TestClient(create_app(self.settings, market=self.market, hub=Mock()),
                        base_url='http://beta.example.com') as proxy:
            self.assertEqual(proxy.get('/api/markets', headers=self.auth | {
                'origin': self.settings.public_origin,
            }).status_code, 200)

    def test_terminal_requires_pairing_before_loading_chart(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Davet erişim anahtarı', response.text)
        self.assertNotIn(self.settings.token, response.text)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.client.post('/api/session', headers=self.auth)
        response = self.client.get('/')
        self.assertNotIn('Davet erişim anahtarı', response.text)

    def test_environment_loads_public_origin_without_binance_credentials(self):
        with patch.dict('os.environ', {
            'AGENTRADER_PUBLIC_ORIGIN': self.settings.public_origin,
            'AGENTRADER_WEB_TOKEN': self.settings.token,
            'AGENTRADER_LOCAL_AUTO_LOGIN': '0',
            'USERNAME': 'beta-test',
        }, clear=True):
            self.assertEqual(WebSettings.load().public_origin, self.settings.public_origin)
