"""Diagnostic capture at the HTTP boundary and authenticated form rejection intake."""
from fastapi import Request
from fastapi.responses import JSONResponse, Response
from starlette.requests import ClientDisconnect

from agentrader.shared.error_records import ErrorAttempt, safe_attempt_id, use_attempt

from .boundary import boundary_error
from .drawings import body


CLIENT_PATH = '/api/diagnostics/client-errors'
USER_READ_HEADER = 'x-agentrader-user-attempt'
CLIENT_ACTIONS = {
    'PLAN_PREVIEW', 'PLAN_SAVE', 'PLAN_AUTHORIZATION', 'TERMINAL_COMMAND', 'PRICE_ALERT',
    'DRAWING_PASTE', 'CHART_DATE', 'INDICATOR_SETTINGS', 'RULE_BINDING', 'WORKSPACE_TEMPLATE',
    'CHART_APPROVAL', 'LOCAL_EVENT_HISTORY', 'PROTOTYPE_PLAN', 'PROTOTYPE_ORDER', 'PROTOTYPE_POSITION',
    'PROTOTYPE_BATCH', 'PROTOTYPE_SETTINGS', 'PROTOTYPE_SESSION',
}
CLIENT_REASONS = {'FORM_INVALID', 'INPUT_INVALID', 'SOURCE_CHANGED', 'REVIEW_INVALID', 'PACKAGE_INVALID'}


def install(app, sink, settings):
    if sink is None:
        return
    secrets = (settings.token, settings.bot_token)

    @app.post(CLIENT_PATH, status_code=204)
    async def client_error(request: Request):
        # A logged-in browser, under the same origin policy as pairing and writes.
        # The existing private API boundary has already checked the cookie proof.
        if (not getattr(request.state, 'browser_session_owner', None)
                or not request.headers.get('origin') or boundary_error(request, settings)):
            return JSONResponse({'error': {'code': 'UNAUTHORIZED'}}, status_code=403)
        data = await body(request, 'attempt_id action reason input', limit=4096)
        identity = safe_attempt_id(data['attempt_id'])
        action, reason = data['action'], data['reason']
        if (not identity or type(action) is not str or action not in CLIENT_ACTIONS
                or type(reason) is not str or reason not in CLIENT_REASONS or type(data['input']) is not dict):
            return JSONResponse({'error': {'code': 'INVALID_CLIENT_ERROR'}}, status_code=422)
        attempt = ErrorAttempt(sink, action, 'client_validation', 'browser', attempt_id=identity, secrets=secrets)
        attempt.input(data['input'])
        attempt.failure(reason, category='validation', outcome='reported_rejection')
        attempt.emit()
        return Response(status_code=204)

    @app.middleware('http')
    async def diagnose(request, call_next):
        path = request.url.path
        manual_read = request.method == 'GET' and safe_attempt_id(request.headers.get(USER_READ_HEADER))
        if (not path.startswith('/api/') or path == CLIENT_PATH or '/ui-sessions' in path
                or (request.method not in ('POST', 'PUT', 'PATCH', 'DELETE') and not manual_read)):
            return await call_next(request)
        attempt = ErrorAttempt(sink, request.method, 'http', 'agentrader.api',
                               attempt_id=manual_read or None, secrets=secrets)
        with use_attempt(attempt):
            try:
                response = await call_next(request)
            except ClientDisconnect:
                raise
            except Exception as exc:
                _request_details(attempt, request)
                attempt.failure('UNEXPECTED_EXCEPTION', category='exception', outcome='failed')
                attempt.exception(exc, frames=True)
                attempt.emit()
                raise
        if attempt.record.get('background') or attempt.emitted:
            return response
        if response.status_code >= 400 or 'outcome' in attempt.record:
            _request_details(attempt, request, include_query=response.status_code not in (401, 403))
            attempt.record['http_status'] = response.status_code
            if 'outcome' not in attempt.record:
                code = attempt.record.get('error_code') or (
                    'REQUEST_VALIDATION' if response.status_code == 422 else f'HTTP_{response.status_code}')
                category = ('validation' if response.status_code in (400, 413, 415, 422) else
                            'access' if response.status_code in (401, 403) else
                            'application' if response.status_code < 500 else 'system')
                attempt.failure(code, category=category, outcome='request_rejected' if response.status_code < 500 else 'unavailable')
            attempt.emit()
        return response


def _request_details(attempt, request, *, include_query=True):
    route = getattr(request.scope.get('route'), 'path', None)
    if route:
        attempt.record['route'] = route
    if include_query and route != '/api/session':
        attempt.input(dict(request.query_params), 'query')
