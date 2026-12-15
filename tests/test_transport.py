import gzip
import hmac
import io
import json
import os
import shutil
import ssl
import subprocess
import tempfile
import unittest
from http.client import HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import Mock,patch
from urllib.error import HTTPError,URLError
from urllib.parse import parse_qs,urlsplit
from urllib.request import Request

from agentrader.shared.config import Config
from agentrader.shared.exchange import DemoExchange
from agentrader.shared.errors import ExchangeError
from agentrader.shared.mutation_deadline import MutationDeadline, MutationDeadlineExpired, send_mutation
from agentrader.shared.transport import JsonTransport,RequestGovernor,retry_after_seconds,rate_headers


def http(status,code=-1000,message='secret-canary',headers=None):
    return HTTPError('https://demo-fapi.binance.com/secret-signed-url',status,'',headers or {},
                     io.BytesIO(json.dumps({'code':code,'msg':message}).encode()))


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.governor=Mock()
        self.governor.record.return_value=None
        self.sleep=Mock()
        self.transport=JsonTransport(self.governor,sleep=self.sleep)
        self.opener=Mock()
        self.factory=lambda:Request('https://demo-fapi.binance.com/fapi/v1/ping')

    def call(self,method='GET'):
        return self.transport.perform(self.opener,self.factory,method,'https://demo-fapi.binance.com')

    def test_get_retries_transient_network_failure_with_bound(self):
        self.opener.open.side_effect=[URLError('secret'),io.BytesIO(b'{}')]
        self.assertEqual(self.call(),{})
        self.assertEqual(self.opener.open.call_count,2)
        self.sleep.assert_called_once_with(.25)

    def test_bulk_gets_accept_gzip_and_preserve_signature_scope(self):
        exchange=DemoExchange(Config('key','secret'),transport=self.transport)
        exchange.opener=self.opener
        for name in ('exchangeInfo','symbolConfig','leverageBracket'):
            response=io.BytesIO(gzip.compress(b'{"symbols":[]}' if name=='exchangeInfo' else b'[]'))
            response.headers={'Content-Encoding':'gzip'}
            self.opener.open.return_value=response
            self.assertEqual(exchange.get('/fapi/v1/'+name),{'symbols':[]} if name=='exchangeInfo' else [])
            request=self.opener.open.call_args.args[0]
            self.assertEqual(request.get_header('Accept-encoding'),'gzip')
            self.assertEqual('signature=' in request.full_url,name!='exchangeInfo')

    def test_expired_response_body_is_read_budget_or_unknown_write(self):
        from http.client import HTTPResponse
        from agentrader.shared.transport import RequestBudgetExpired, request_budget, response_json

        response=Mock(spec=HTTPResponse)
        response.fp=object()
        response.headers={}
        with request_budget(5), patch('agentrader.shared.transport.remaining_budget',return_value=0):
            with self.assertRaises(RequestBudgetExpired):
                response_json(response,'GET')
            with self.assertRaises(ExchangeError) as caught:
                response_json(response,'POST')
        self.assertEqual(caught.exception.delivery_status,'UNKNOWN')

    def test_socket_timeout_at_read_deadline_preserves_budget_reason(self):
        from agentrader.shared.transport import RequestBudgetExpired, request_budget
        with patch('agentrader.shared.transport.time.monotonic',return_value=0) as now, request_budget(1):
            def timeout(*args,**kwargs):
                now.return_value=1
                raise URLError(TimeoutError())
            self.opener.open.side_effect=timeout
            with self.assertRaises(RequestBudgetExpired):self.call()
            self.opener.open.assert_called_once()

    def test_mutations_never_retry_timeout(self):
        for method in ('POST','PUT','DELETE'):
            with self.subTest(method=method):
                self.opener.open.reset_mock();self.opener.open.side_effect=TimeoutError('secret')
                with self.assertRaises(ExchangeError) as caught:self.call(method)
                self.assertEqual(self.opener.open.call_count,1)
                self.assertEqual(caught.exception.delivery_status,'UNKNOWN')
                self.assertNotIn('secret',str(caught.exception))

    def test_read_retry_is_bounded(self):
        self.opener.open.side_effect=URLError('offline')
        with self.assertRaises(ExchangeError):self.call()
        self.assertEqual(self.opener.open.call_count,2)

    def test_http_503_variants_preserve_uncertainty(self):
        for message,expected in [('Unknown error, please check your request or try again later.','UNKNOWN'),
                                  ('Service Unavailable.','REJECTED'),('unrecognized','UNKNOWN')]:
            with self.subTest(message=message):
                self.opener.open.reset_mock();self.opener.open.side_effect=http(503,message=message)
                with self.assertRaises(ExchangeError) as caught:self.call('POST')
                self.assertEqual(caught.exception.delivery_status,expected)
                self.assertEqual(self.opener.open.call_count,1)
                self.assertNotIn('signed-url',str(caught.exception))

    def test_http_400_timeout_code_is_still_unknown(self):
        self.opener.open.side_effect=http(400,-1007)
        with self.assertRaises(ExchangeError) as caught:self.call('POST')
        self.assertEqual(caught.exception.delivery_status,'UNKNOWN')

    def test_definitive_order_rejection_preserves_code_without_body(self):
        self.opener.open.side_effect=http(400,-2019)
        with self.assertRaises(ExchangeError) as caught:self.call('POST')
        self.assertEqual(caught.exception.delivery_status,'REJECTED')
        self.assertEqual(caught.exception.code,-2019)
        self.assertNotIn('secret-canary',str(caught.exception))

    def test_rate_limit_does_not_retry(self):
        self.opener.open.side_effect=http(429,headers={'Retry-After':'30'})
        self.governor.record.return_value=30
        with self.assertRaises(ExchangeError) as caught:self.call()
        self.assertEqual(self.opener.open.call_count,1)
        self.assertEqual(caught.exception.retry_after,30)
        self.sleep.assert_not_called()

    def test_invalid_json_mutation_is_unknown(self):
        self.opener.open.return_value=io.BytesIO(b'<html>secret</html>')
        with self.assertRaises(ExchangeError) as caught:self.call('POST')
        self.assertEqual(caught.exception.delivery_status,'UNKNOWN')
        self.assertEqual(self.opener.open.call_count,1)

    def test_http_success_with_error_payload_is_not_success(self):
        self.opener.open.return_value=io.BytesIO(b'{"code":-1007,"msg":"secret-canary"}')
        with self.assertRaises(ExchangeError) as caught:self.call('POST')
        self.assertEqual(caught.exception.delivery_status,'UNKNOWN')
        self.assertEqual(caught.exception.code,-1007)
        self.assertNotIn('secret-canary',str(caught.exception))
        self.assertEqual(self.opener.open.call_count,1)

    def test_block_before_send_does_not_create_network_request(self):
        self.governor.check.side_effect=ExchangeError('cooldown',delivery_status='NOT_SENT')
        with self.assertRaises(ExchangeError) as caught:self.call('POST')
        self.assertEqual(caught.exception.delivery_status,'NOT_SENT')
        self.opener.open.assert_not_called()

    def test_signed_get_is_rebuilt_on_each_read_attempt(self):
        x=DemoExchange(Config('key','secret'),transport=self.transport)
        x.opener=self.opener
        self.opener.open.side_effect=[URLError('offline'),io.BytesIO(b'{}')]
        with patch('agentrader.shared.exchange.time.time',side_effect=[1,2]):
            x.get('/fapi/v3/account')
        urls=[c.args[0].full_url for c in self.opener.open.call_args_list]
        self.assertIn('timestamp=1000',urls[0]);self.assertIn('timestamp=2000',urls[1])
        self.assertNotEqual(urls[0],urls[1])
        for url in urls:
            query, signature = urlsplit(url).query.rsplit('&signature=', 1)
            self.assertEqual(signature, hmac.digest(b'secret', query.encode(), 'sha256').hex())

    def test_authority_expiry_after_verified_tls_blocks_the_first_http_write(self):
        folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        certificate=folder/'certificate.pem'
        private_key=folder/'private.pem'
        openssl=shutil.which('openssl')
        if openssl is None and os.name=='nt':
            git=shutil.which('git')
            if git:
                bundled=Path(git).resolve().parents[1]/'usr'/'bin'/'openssl.exe'
                if bundled.is_file():
                    openssl=str(bundled)
        self.assertIsNotNone(openssl,'OpenSSL is required to create the loopback TLS test certificate')
        subprocess.run([openssl,'req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                        '-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1',
                        '-keyout',str(private_key),'-out',str(certificate)],
                       check=True,capture_output=True,timeout=30)
        wall=[100.0]
        after_connect=[101.0]
        drop_reply=[False]
        requests=[]
        reads=[]

        class Endpoint(BaseHTTPRequestHandler):
            def do_GET(self):
                reads.append(self.client_address)
                self.protocol_version='HTTP/1.1'
                self.close_connection=False
                self.send_response(200)
                self.send_header('Content-Length','2')
                self.end_headers()
                self.wfile.write(b'{}')
                if len(reads)==5:
                    self.close_connection=True

            def do_POST(self):
                requests.append((self.path,wall[0]))
                if drop_reply[0]:
                    wall[0]=102.0
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{}')

            def log_message(self,*args):
                pass

        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(certificate,private_key)
        with ThreadingHTTPServer(('127.0.0.1',0),Endpoint) as server:
            server.socket=tls.wrap_socket(server.socket,server_side=True)
            thread=Thread(target=server.serve_forever,daemon=True)
            thread.start()
            connect=HTTPSConnection.connect

            def finish_tls(connection):
                connect(connection)
                wall[0]=after_connect[0]

            try:
                with (patch.dict(os.environ,{'SSL_CERT_FILE':str(certificate),'no_proxy':'127.0.0.1'}),
                      patch('agentrader.shared.exchange.BASE_URL',f'https://127.0.0.1:{server.server_port}'),
                      patch.object(HTTPSConnection,'connect',finish_tls)):
                    exchange=DemoExchange(Config('loopback-key','loopback-secret'),transport=self.transport)
                    from agentrader.shared.transport import request_budget
                    for _ in range(2):
                        with request_budget(5):
                            for _ in range(2):
                                self.assertEqual(exchange.get('/fapi/v1/time'),{})
                    self.assertEqual(reads[0],reads[1])
                    self.assertEqual(reads[2],reads[3])
                    self.assertNotEqual(reads[1],reads[2])
                    with request_budget(5):
                        self.assertEqual(exchange.get('/fapi/v1/time'),{})
                        self.assertEqual(exchange.get('/fapi/v1/time'),{})
                    self.assertNotEqual(reads[4],reads[5])
                    for connected, drop, expected in ((101.0,False,'NOT_SENT'),(101.01,False,'NOT_SENT'),
                                                      (100.99,False,None),(100.99,True,'UNKNOWN')):
                        with self.subTest(connected=connected,drop=drop), request_budget(5):
                            wall[0]=100.0
                            after_connect[0]=connected
                            drop_reply[0]=drop
                            requests.clear()
                            deadline=MutationDeadline(101.0,lambda:wall[0])
                            params={'symbol':'BTCUSDT','leverage':10}
                            if expected:
                                error_type=MutationDeadlineExpired if expected=='NOT_SENT' else ExchangeError
                                with self.assertRaises(error_type) as error:
                                    send_mutation(exchange,'POST','/fapi/v1/leverage',params,deadline)
                                self.assertEqual(error.exception.delivery_status,expected)
                            else:
                                self.assertEqual(send_mutation(exchange,'POST','/fapi/v1/leverage',params,deadline),{})
                            if expected=='NOT_SENT':
                                self.assertEqual(requests,[])
                            else:
                                [(url,written_at)]=requests
                                self.assertEqual(written_at,connected)
                                self.assertEqual(urlsplit(url).path,'/fapi/v1/leverage')
                                self.assertIn('signature',parse_qs(urlsplit(url).query))
            finally:
                server.shutdown()
                thread.join(timeout=5)


class GovernorTests(unittest.TestCase):
    def test_clock_sample_expires_on_age_or_wall_clock_jump(self):
        from agentrader.shared.exchange import sync_for_reads
        x=DemoExchange(Config())
        x.get=Mock(return_value={'serverTime':100000})
        with patch('agentrader.shared.exchange.time') as clock:
            for elapsed,wall,calls in [(0,100,1),(9,109,1),(10,110,2),(11,109,3)]:
                clock.monotonic.return_value,clock.time.return_value=elapsed,wall
                sync_for_reads(x)
                self.assertEqual(x.get.call_count,calls)
                self.assertEqual(x.offset_ms, {0: 0, 9: 0, 10: -10000, 11: -9000}[elapsed])

    def test_timestamp_rejection_refreshes_only_reads_once(self):
        for method,path,count in [('GET','/fapi/v3/account',2),('POST','/fapi/v1/order',1)]:
            transport=Mock();transport.perform.side_effect=ExchangeError('hidden',-1021)
            x=DemoExchange(Config('key','secret'),transport=transport)
            with patch.object(x,'sync_time') as sync:
                with self.assertRaises(ExchangeError):x.request(method,path)
            self.assertEqual(transport.perform.call_count,count)
            self.assertEqual(sync.call_count,count-1)

    def test_retry_after_numeric_date_invalid_and_safe_headers(self):
        self.assertEqual(retry_after_seconds({'Retry-After':'5'}),5)
        self.assertEqual(retry_after_seconds({'Retry-After':'Thu, 01 Jan 1970 00:02:00 GMT'},100),20)
        self.assertIsNone(retry_after_seconds({'Retry-After':'NaN'}))
        self.assertIsNone(retry_after_seconds({'Retry-After':'secret'}))
        self.assertEqual(rate_headers({'X-MBX-USED-WEIGHT-1M':'45','X-MBX-ORDER-COUNT-10S':'1',
                                      'X-MBX-APIKEY':'secret','X-MBX-USED-WEIGHT':'secret'}),
                         {'x-mbx-used-weight-1m':45,'x-mbx-order-count-10s':1})

    def test_cooldown_survives_new_instance_and_is_host_scoped(self):
        now=[100]
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            path=Path(folder)/'limit.sqlite3';g=RequestGovernor(path,lambda:now[0])
            g.record('demo-fapi.binance.com',{'Retry-After':'20'},429)
            restarted=RequestGovernor(path,lambda:now[0])
            with self.assertRaises(ExchangeError) as caught:restarted.check('demo-fapi.binance.com')
            self.assertEqual(caught.exception.delivery_status,'NOT_SENT')
            restarted.check('fapi.binance.com')
            now[0]=121;restarted.check('demo-fapi.binance.com')

    def test_new_shorter_cooldown_cannot_shorten_existing_ban(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            g=RequestGovernor(Path(folder)/'limit.sqlite3',lambda:100)
            g.record('host',{'Retry-After':'200'},418)
            g.record('host',{'Retry-After':'1'},429)
            with self.assertRaises(ExchangeError) as caught:g.check('host')
            self.assertEqual(caught.exception.retry_after,200)
