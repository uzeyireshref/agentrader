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

from agentrader.shared.restore_fence import MARKER

COOKIE = 'agentrader_local_session'
SESSION_SECONDS = 43200
COOKIE_PATTERN = re.compile(r'v2\.([0-9]{1,12})\.([A-Za-z0-9_-]{43})\.(?:([0-9a-f]{32})\.)?([0-9a-f]{64})',re.ASCII)


def cookie_value(settings, expires, session_id, intent=None):
    payload=f'v2.{expires}.{session_id}'
    if intent:
        payload += '.' + intent
    signature=hmac.new(settings.token.encode(),('agentrader-local-browser:'+payload).encode(),hashlib.sha256).hexdigest()
    return f'{payload}.{signature}'


def _cookie_proof(request, settings):
    if not settings.token:
        return None, 'session_disabled'
    cookie = request.cookies.get(COOKIE, '')
    match = COOKIE_PATTERN.fullmatch(cookie)
    if not match:
        return None, 'cookie_missing_or_malformed'
    expires = int(match[1])
    if not hmac.compare_digest(cookie, cookie_value(settings, expires, match[2], match[3])):
        return None, 'cookie_signature_invalid'
    now = time.time()
    if expires <= now:
        return None, 'session_expired'
    if expires > now + SESSION_SECONDS + 60:
        return None, 'cookie_expiry_out_of_range'
    return (hashlib.sha256(match[2].encode()).hexdigest(), expires), None


def _verified_cookie(request, settings):
    return _cookie_proof(request, settings)[0]


def _open_store(settings,mode,*,timeout=2):
    path=settings.application_database.resolve().as_uri()
    return sqlite3.connect(f'{path}?mode={mode}',uri=True,timeout=timeout)


def _issue_cookie(settings, intent=None):
    now=int(time.time())
    expires=now+SESSION_SECONDS
    session_id=secrets.token_urlsafe(32)
    session_hash=hashlib.sha256(session_id.encode()).hexdigest()
    with closing(_open_store(settings,'rw')) as db,db:
        db.execute("""DELETE FROM app_browser_sessions WHERE session_hash IN (
            SELECT session_hash FROM app_browser_sessions WHERE expires_at<=?
            ORDER BY expires_at,session_hash LIMIT 64)""",(now,))
        db.execute("INSERT INTO app_browser_sessions(session_hash,expires_at) VALUES(?,?)",(session_hash,expires))
    return cookie_value(settings,expires,session_id,intent), session_hash


def authentication_failure(request, settings, *, timeout=2):
    """Return a fixed diagnostic code, or None for an authenticated request."""
    if not settings.token:
        return 'session_disabled'
    supplied = request.headers.get('authorization')
    if supplied is not None:
        if hmac.compare_digest(supplied.encode('utf-8'), ('Bearer ' + settings.token).encode()):
            return None
        return 'bearer_invalid'
    proof, failure = _cookie_proof(request, settings)
    if failure is not None:
        return failure
    match = COOKIE_PATTERN.fullmatch(request.cookies[COOKIE])
    if match[3] != request.cookies.get('agentrader_pair_intent'):
        return 'session_intent_changed'
    try:
        with closing(_open_store(settings, 'ro', timeout=timeout)) as db:
            row = db.execute("""SELECT revoked_at FROM app_browser_sessions
                WHERE session_hash=? AND expires_at=?""", proof).fetchone()
    except (OSError, sqlite3.Error):
        return 'session_store_unavailable'
    if row is None:
        # The restore marker gives context for a missing row without attributing
        # an individual cookie to a restore or adding a session lookup.
        try:
            if settings.application_database.with_name(MARKER).is_file():
                return 'session_missing_restore_context'
        except OSError:
            pass
        return 'session_missing'
    if row[0] is not None:
        return 'session_revoked'
    # The existing database hash identifies work ownership. It cannot authenticate a request.
    request.state.browser_session_owner = proof[0]
    return None


def authenticated(request, settings, *, timeout=2):
    return authentication_failure(request, settings, timeout=timeout) is None


def session_router(settings):
    router = APIRouter()

    @router.get('/api/session')
    def status(request: Request):
        failure = authentication_failure(request, settings)
        result={'enabled': bool(settings.token), 'authenticated': failure is None}
        owner = getattr(request.state, 'browser_session_owner', None)
        if owner is not None:
            result['session_owner'] = owner
        if failure != 'session_intent_changed' and settings.local_auto_login and settings.token:result['local_auto_login']=True
        return result

    @router.post('/api/session')
    def pair(request: Request):
        local=(settings.local_auto_login and bool(settings.token)
               and request.client is not None and request.client.host in ('127.0.0.1','::1')
               and request.headers.get('sec-fetch-site')=='same-origin'
               and request.headers.get('x-agentrader-local-session')=='1')
        if not local and not authenticated(request, settings):
            return JSONResponse({'error': {'code': 'UNAUTHORIZED'}}, status_code=401)
        intent = request.headers.get('x-agentrader-pair-intent')
        marker = request.cookies.get('agentrader_pair_intent')
        if intent != marker or (intent is not None and not re.fullmatch(r'[0-9a-f]{32}', intent)):
            return JSONResponse({'error': {'code': 'PAIR_INTENT_CHANGED'}}, status_code=409)
        try:
            value, owner = _issue_cookie(settings, intent)
        except (OSError,sqlite3.Error):
            return JSONResponse({'error': {'code':'SESSION_STORE_UNAVAILABLE'}},status_code=503)
        response = JSONResponse({'enabled': True, 'authenticated': True, 'session_owner': owner})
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
