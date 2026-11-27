"""Local browser pairing. The configured web token never enters persistent JS storage."""
import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from contextlib import closing

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

COOKIE = 'agentrader_local_session'
SESSION_SECONDS = 43200
COOKIE_PATTERN = re.compile(r'v2\.([0-9]{1,12})\.([A-Za-z0-9_-]{43})\.([0-9a-f]{64})',re.ASCII)


def cookie_value(settings, expires, session_id):
    payload=f'v2.{expires}.{session_id}'
    signature=hmac.new(settings.token.encode(),('agentrader-local-browser:'+payload).encode(),hashlib.sha256).hexdigest()
    return f'{payload}.{signature}'


def _verified_cookie(request, settings):
    if not settings.token:
        return None
    cookie=request.cookies.get(COOKIE,'')
    match=COOKIE_PATTERN.fullmatch(cookie)
    if not match:
        return None
    expires=int(match[1])
    now=time.time()
    if not now < expires <= now+SESSION_SECONDS+60:
        return None
    if not hmac.compare_digest(cookie,cookie_value(settings,expires,match[2])):
        return None
    return hashlib.sha256(match[2].encode()).hexdigest(),expires


def _open_store(settings,mode):
    path=settings.application_database.resolve().as_uri()
    return sqlite3.connect(f'{path}?mode={mode}',uri=True,timeout=2)


def _issue_cookie(settings):
    now=int(time.time())
    expires=now+SESSION_SECONDS
    session_id=secrets.token_urlsafe(32)
    session_hash=hashlib.sha256(session_id.encode()).hexdigest()
    with closing(_open_store(settings,'rw')) as db,db:
        db.execute("""DELETE FROM app_browser_sessions WHERE session_hash IN (
            SELECT session_hash FROM app_browser_sessions WHERE expires_at<=?
            ORDER BY expires_at,session_hash LIMIT 64)""",(now,))
        db.execute("INSERT INTO app_browser_sessions(session_hash,expires_at) VALUES(?,?)",(session_hash,expires))
    return cookie_value(settings,expires,session_id)


def authenticated(request, settings):
    if not settings.token:
        return False
    supplied = request.headers.get('authorization')
    if supplied is not None:
        return hmac.compare_digest(supplied.encode('utf-8'), ('Bearer ' + settings.token).encode())
    proof=_verified_cookie(request,settings)
    if proof is None:
        return False
    try:
        with closing(_open_store(settings,'ro')) as db:
            return db.execute("""SELECT 1 FROM app_browser_sessions
                WHERE session_hash=? AND expires_at=? AND revoked_at IS NULL""",proof).fetchone() is not None
    except (OSError,sqlite3.Error):
        return False


def session_router(settings):
    router = APIRouter()

    @router.get('/api/session')
    def status(request: Request):
        result={'enabled': bool(settings.token), 'authenticated': authenticated(request, settings)}
        if settings.local_auto_login and settings.token:result['local_auto_login']=True
        return result

    @router.post('/api/session')
    def pair(request: Request):
        local=(settings.local_auto_login and bool(settings.token)
               and request.client is not None and request.client.host in ('127.0.0.1','::1')
               and request.headers.get('sec-fetch-site')=='same-origin'
               and request.headers.get('x-agentrader-local-session')=='1')
        if not local and not authenticated(request, settings):
            return JSONResponse({'error': {'code': 'UNAUTHORIZED'}}, status_code=401)
        try:
            value=_issue_cookie(settings)
        except (OSError,sqlite3.Error):
            return JSONResponse({'error': {'code':'SESSION_STORE_UNAVAILABLE'}},status_code=503)
        response = JSONResponse({'enabled': True, 'authenticated': True})
        response.set_cookie(COOKIE, value, max_age=SESSION_SECONDS, httponly=True,
                            samesite='strict', secure=bool(settings.public_origin),
                            path='/' if settings.public_origin else '/api')
        return response

    @router.delete('/api/session')
    def unpair(request: Request):
        proof=_verified_cookie(request,settings)
        if proof is not None:
            try:
                with closing(_open_store(settings,'rw')) as db,db:
                    db.execute("""UPDATE app_browser_sessions SET revoked_at=?
                        WHERE session_hash=? AND expires_at=? AND revoked_at IS NULL""",
                        (int(time.time()),*proof))
            except (OSError,sqlite3.Error):
                return JSONResponse({'error': {'code':'SESSION_STORE_UNAVAILABLE'}},status_code=503)
        response = JSONResponse({'authenticated': False})
        response.delete_cookie(COOKIE, path='/' if settings.public_origin else '/api', httponly=True, samesite='strict',
                               secure=bool(settings.public_origin))
        return response

    return router
