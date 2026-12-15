"""Shared JSON transport: bounded GET retry, persistent cooldown, no mutation retry."""
import gzip
import json
import math
import re
import socket
import ssl
import sqlite3
import time
from contextlib import closing
from email.utils import parsedate_to_datetime
from http.client import HTTPException,HTTPSConnection,HTTPResponse
from pathlib import Path
from contextlib import contextmanager
from contextvars import ContextVar
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler

from agentrader.shared.errors import ExchangeError, LocalRateLimit
from agentrader.shared.mutation_deadline import check_mutation_deadline

_deadline=ContextVar('exchange_request_deadline',default=None)
_reads=ContextVar('exchange_get_connections',default=None)

def remaining_budget(maximum):
    deadline = _deadline.get()
    return maximum if deadline is None else min(maximum, max(0., deadline-time.monotonic()))

def response_json(response,method):
    compressed = (getattr(response, 'headers', None) or {}).get('Content-Encoding', '').lower() == 'gzip'
    if _deadline.get() is None or not isinstance(response,HTTPResponse):
        if compressed:
            return json.loads(gzip.decompress(response.read()))
        return json.load(response)
    body=bytearray()
    while response.fp is not None:
        remaining=remaining_budget(15)
        if remaining<=0:
            if method == 'GET':
                raise RequestBudgetExpired(method)
            raise ExchangeError('Yanıt için ayrılan süre doldu.', delivery_status='UNKNOWN')
        sock=getattr(getattr(response.fp,'raw',None),'_sock',None)
        if sock is not None:
            sock.settimeout(remaining)
        chunk=response.read1(65536)
        if not chunk:
            if method == 'GET' and response.length:
                raise EOFError('Incomplete HTTP response')
            break
        body.extend(chunk)
    if compressed:
        body = gzip.decompress(body)
    return json.loads(body)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class RequestBudgetExpired(ExchangeError):
    def __init__(self,method):
        super().__init__('Toplam istek bütçesi sona erdi; yeni istek gönderilmedi.',
                         delivery_status='READ_FAILED' if method=='GET' else 'NOT_SENT',retryable=method=='GET')

class PreDispatchBudgetExpired(RequestBudgetExpired):
    """The REST financial request has not started writing."""


@contextmanager
def request_budget(seconds=None):
    if seconds is None:
        yield;return
    end=time.monotonic()+max(0,seconds)
    inherited=_deadline.get()
    token=_deadline.set(min(end,inherited) if inherited is not None else end)
    pool = _reads.set(({}, [])) if inherited is None else None
    try:yield
    finally:
        _deadline.reset(token)
        if pool is not None:
            _, opened = _reads.get()
            _reads.reset(pool)
            for connection in opened:
                connection.close()


class _AuthorityHTTPSConnection(HTTPSConnection):
    """Check the financial request after connection setup and before its first write."""

    _pending_method = None
    _connecting = False

    def request(self, method, *args, **kwargs):
        self._pending_method = method if method != 'GET' else None
        self._connecting = False
        try:
            return super().request(method, *args, **kwargs)
        finally:
            self._pending_method = None

    def send(self, data):
        method = self._pending_method
        if method is not None and not self._connecting:
            if self.sock is None and self.auto_open:
                self._connecting = True
                try:
                    # A proxy tunnel may call send() for its CONNECT handshake.
                    self.connect()
                except OSError as exc:
                    transient = isinstance(exc, (TimeoutError, ConnectionError)) or (
                        isinstance(exc, socket.gaierror) and exc.errno == socket.EAI_AGAIN)
                    error = ExchangeError('REST bağlantısı kurulamadı; istek gönderilmedi.',
                                          delivery_status='NOT_SENT', retryable=transient)
                    error.request_phase = ('dns' if isinstance(exc, socket.gaierror) else
                                           'tls' if isinstance(exc, ssl.SSLError) else 'connect')
                    raise error from None
                finally:
                    self._connecting = False
            check_mutation_deadline(method)
            budget = _deadline.get()
            if budget is not None and time.monotonic() >= budget:
                raise PreDispatchBudgetExpired(method)
            from agentrader.shared.mutation_deadline import check_first_write
            check_first_write()
            self._pending_method = None
        return super().send(data)


class AuthorityHTTPSHandler(HTTPSHandler):
    def do_open(self, http_class, req, **kwargs):
        pool = _reads.get()
        if pool is None or req.get_method() != 'GET' or req.has_proxy() or req._tunnel_host:
            return super().do_open(_AuthorityHTTPSConnection, req, **kwargs)
        # Parallel readers borrow exclusively. Only a fully consumed GET can return here.
        idle, opened = pool
        available = idle.setdefault((self._context, req.host), [])
        try:
            connection = available.pop()
            connection.sock.settimeout(req.timeout)
        except IndexError:
            connection = HTTPSConnection(req.host, timeout=req.timeout, **kwargs)
            opened.append(connection)
        try:
            connection.request('GET', req.selector, headers=dict(req.header_items()))
            response = connection.getresponse()
        except HTTPException as exc:
            raise URLError(exc) from None
        response.url, response.msg = req.full_url, response.reason
        if response.status == 200 and not response.will_close:
            response._read_slot = (available, connection)
        return response


def retry_after_seconds(headers, now=None):
    value = headers.get('Retry-After') if headers else None
    if value is None: return None
    try:
        seconds = float(value)
        if not math.isfinite(seconds): return None
        return max(0, seconds)
    except (TypeError,ValueError):
        try:
            stamp = parsedate_to_datetime(str(value)[:256]).timestamp()
            return max(0, stamp-(time.time() if now is None else now))
        except (TypeError,ValueError,OverflowError): return None


def rate_headers(headers):
    result = {}
    for key,value in (headers.items() if headers else []):
        name = key.lower()
        if re.fullmatch(r'x-mbx-(?:used-weight|order-count)(?:-\d+[smhd])?',name):
            if re.fullmatch(r'\d{1,15}',str(value)):
                result[name] = int(value)
    return result


class RequestGovernor:
    """Host-wide cooldown shared by local processes and independent of API key."""
    def __init__(self,path=Path('data/request-governor.sqlite3'),clock=time.time):
        self.path, self.clock = Path(path), clock

    def check(self,host):
        if not self.path.exists(): return
        with closing(sqlite3.connect(self.path,timeout=remaining_budget(5))) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='host_limits'").fetchone(): return
            row = db.execute('SELECT until_ts FROM host_limits WHERE host=?',(host,)).fetchone()
        if row and row[0] > self.clock():
            raise LocalRateLimit('İstek bekleme süresi devam ediyor; ağ çağrısı yapılmadı.',
                                 http_status=429,delivery_status='NOT_SENT',retry_after=row[0]-self.clock())

    def record(self,host,headers,http_status=None,*,read=None):
        retry = retry_after_seconds(headers,self.clock())
        limits = rate_headers(headers)
        if http_status in (418,429) and retry is None:
            retry = 300 if http_status==418 else 60
        from agentrader.shared.rate_budget import observe,header_observations
        if not limits and retry is None: return
        observe(self,host,header_observations(limits),retry,read)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        until = self.clock()+retry if retry is not None else 0
        with closing(sqlite3.connect(self.path,timeout=remaining_budget(5))) as db:
            with db:
                db.execute('''CREATE TABLE IF NOT EXISTS host_limits (
                    host TEXT PRIMARY KEY, until_ts REAL NOT NULL, headers TEXT NOT NULL)''')
                db.execute('''INSERT INTO host_limits VALUES (?,?,?) ON CONFLICT(host) DO UPDATE SET
                    until_ts=MAX(until_ts,excluded.until_ts),headers=excluded.headers''',
                           (host,until,json.dumps(limits)))
        return retry


class JsonTransport:
    def __init__(self,governor=None,read_attempts=2,sleep=time.sleep):
        if type(read_attempts) is not int or not 1 <= read_attempts <= 3:
            raise ValueError('Okuma denemesi 1–3 olmalı.')
        self.governor = governor or RequestGovernor()
        self.read_attempts, self.sleep = read_attempts,sleep
        self.last_rate_headers = {}

    def perform(self,opener,request_factory,method,base_url,*,allow_retries=True):
        host = urlsplit(base_url).netloc
        attempts = self.read_attempts if method=='GET' and allow_retries else 1
        started = time.monotonic()
        try:
            for attempt in range(attempts):
                phase = 'budget'
                deadline=_deadline.get()
                remaining=deadline-time.monotonic() if deadline is not None else 15
                if remaining<=0:
                    raise RequestBudgetExpired(method) if method=='GET' else PreDispatchBudgetExpired(method)
                try:
                    phase = 'local_quota'
                    self.governor.check(host)
                except (sqlite3.Error,OSError):
                    raise ExchangeError('İstek sınırı kaydı okunamadı; istek gönderilmedi.',delivery_status='NOT_SENT') from None
                phase = 'request'
                request = request_factory()
                read = None
                if isinstance(self.governor,RequestGovernor):
                    from agentrader.shared.rate_budget import reserve,rest_charges
                    phase = 'local_quota'
                    try:
                        debit = reserve(self.governor,rest_charges(request))
                        if method=='GET' and urlsplit(request.full_url).path in (
                                '/fapi/v1/openOrders','/fapi/v1/openAlgoOrders','/fapi/v1/order',
                                '/fapi/v1/algoOrder','/fapi/v1/accountConfig','/fapi/v1/symbolConfig',
                                '/fapi/v3/positionRisk','/fapi/v1/userTrades','/fapi/v1/time',
                                '/fapi/v1/exchangeInfo','/fapi/v1/premiumIndex','/fapi/v1/leverageBracket',
                                '/fapi/v3/account','/fapi/v1/positionSide/dual'):
                            read = debit
                    except (sqlite3.Error,OSError):
                        raise ExchangeError('Ortak istek bütçesi kaydedilemedi; istek gönderilmedi.',delivery_status='NOT_SENT') from None
                try:
                    if deadline is not None:
                        remaining=deadline-time.monotonic()
                        if remaining<=0:
                            raise RequestBudgetExpired(method) if method=='GET' else PreDispatchBudgetExpired(method)
                    phase = 'authority'
                    check_mutation_deadline(method)
                    phase = 'connect_or_headers'
                    with opener.open(request,timeout=min(15,remaining)) as response:
                        headers = getattr(response,'headers',{})
                        self.last_rate_headers = rate_headers(headers)
                        phase = 'local_quota'
                        try:
                            if read: self.governor.record(host,headers,read=read)
                            else: self.governor.record(host,headers)
                        except ExchangeError:
                            raise ExchangeError('İstek sınırı yanıtı kaydedilemedi; gönderim durumu doğrulanmalı.',
                                delivery_status='READ_FAILED' if method=='GET' else 'UNKNOWN') from None
                        phase = 'body'
                        result = response_json(response,method)
                        if isinstance(response,HTTPResponse) and hasattr(response,'_read_slot') and response.isclosed():
                            available, connection = response._read_slot
                            available.append(connection)
                    if not isinstance(result,(dict,list)):
                        raise ValueError('Invalid root type')
                    if isinstance(result,dict) and type(result.get('code')) is int and result['code']<0:
                        phase = 'broker'
                        raise ExchangeError('Binance hata yanıtı döndürdü.',result['code'],200,
                                            delivery_status='READ_FAILED' if method=='GET' else 'UNKNOWN')
                    return result
                except HTTPError as exc:
                    phase = 'broker'
                    code,body_message = None,''
                    try:
                        payload=response_json(exc.fp or exc,method)
                        if isinstance(payload,dict):
                            code=payload.get('code') if type(payload.get('code')) is int else None
                            body_message=payload.get('msg','')
                    except (ValueError,OSError): pass
                    try:
                        retry = self.governor.record(host,exc.headers,exc.code)
                    except (sqlite3.Error,OSError,ExchangeError):
                        phase = 'local_quota'
                        raise ExchangeError('İstek sınırı yanıtı kaydedilemedi; yeni istekler durmalı.',
                                            code,exc.code,delivery_status='READ_FAILED' if method=='GET' else 'UNKNOWN') from None
                    self.last_rate_headers=rate_headers(exc.headers)
                    delivery='READ_FAILED' if method=='GET' else 'UNKNOWN'
                    if method!='GET':
                        if exc.code in (400,401,403,404,405,422) and code not in (None,-1006,-1007):
                            delivery='REJECTED'
                        elif exc.code==503 and body_message in ('Service Unavailable.',
                                'Internal error; unable to process your request. Please try again.'):
                            delivery='REJECTED'
                        elif code==-1008: delivery='REJECTED'
                    hints={-1021:'Bilgisayar saatini eşitleyin.',-1022:'Demo anahtar imzasını kontrol edin.',
                           -2014:'Demo API anahtar biçimini kontrol edin.',-2015:'Anahtar/IP/hesap izinlerini kontrol edin.',
                           -2013:'Sorgulanan emir bulunamadı; bu gönderimin reddedildiğini kanıtlamaz.',
                           -4130:'Mevcut Close-All korumasıyla çakışma.',-4509:'Close-All için açık pozisyon gerekli.'}
                    hint = 'İstek veya hesap koşullarını kontrol edin.'
                    if code in hints: hint=hints[code]
                    if exc.code in (418,429): hint='İstek sınırı; ortak bekleme süresi kaydedildi.'
                    if exc.code==451: hint='Bölgesel erişim kısıtı; hesap uygunluğunu kontrol edin.'
                    error=ExchangeError(f'HTTP {exc.code}, Binance kodu {code}. {hint}',code,exc.code,
                                        delivery_status=delivery,retry_after=retry,
                                        retryable=exc.code in (500,502,503,504),rate_limit_headers=self.last_rate_headers)
                except (URLError,TimeoutError,OSError,EOFError,sqlite3.Error) as exc:
                    cause = exc.reason if isinstance(exc, URLError) else exc
                    if method=='GET' and isinstance(cause,TimeoutError) and deadline is not None and time.monotonic()>=deadline:
                        raise RequestBudgetExpired(method) from None
                    if isinstance(cause, ssl.SSLError):
                        phase = 'tls'
                    elif isinstance(cause, socket.gaierror):
                        phase = 'dns'
                    error=ExchangeError('Ağ/TLS veya yanıt işleme hatası; gönderim durumu doğrulanmalı.',
                                        delivery_status='READ_FAILED' if method=='GET' else 'UNKNOWN',retryable=True)
                except ValueError:
                    phase = 'decode'
                    error=ExchangeError('Binance yanıtı geçerli JSON değil.',
                                        delivery_status='READ_FAILED' if method=='GET' else 'UNKNOWN')
                if method=='GET' and error.retryable and attempt+1<attempts:
                    delay=.25 * 2**attempt
                    if deadline is not None and time.monotonic()+delay>=deadline:raise error from None
                    self.sleep(delay)
                    continue
                raise error from None
        except ExchangeError as exc:
            if isinstance(exc, RequestBudgetExpired):
                exc.request_phase = 'budget'
            elif not hasattr(exc, 'request_phase'):
                exc.request_phase = phase
            exc.request_attempt = attempt + 1
            exc.elapsed_ms = round(1000 * (time.monotonic() - started))
            exc.budget_ms = None if deadline is None else round(1000 * remaining_budget(float('inf')))
            raise
