"""Authenticated queue-only terminal routes. No credential loading in HTTP."""
from fastapi import APIRouter,Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from .drawings import body
from agentrader.application.bot_inbox import ACTIONS, BotInbox
from agentrader.shared.error_records import current_attempt

from .error_diagnostics import USER_READ_HEADER


def bot_router(settings):
    router=APIRouter();inbox=BotInbox(settings)

    @router.get('/api/bot/status')
    def status():return inbox.status()

    @router.get('/api/bot/snapshot')
    def snapshot(symbol:str):return inbox.cached_snapshot(symbol)

    @router.get('/api/bot/jobs')
    def recent(summary:bool=False,include_snapshots:bool=True):return {'jobs':inbox.recent(summary=summary,include_snapshots=include_snapshots)}

    @router.post('/api/bot/jobs')
    async def submit(request:Request):
        data=await body(request,'request_id action payload',limit=40000)
        attempt = current_attempt()
        if attempt is not None and type(data['action']) is str and data['action'] in ACTIONS:
            attempt.record['action'] = data['action']
            if data['action'] in ('SNAPSHOT', 'ANALYZE_PLAN') and request.headers.get('x-agentrader-background') == '1':
                attempt.record['background'] = True
        result = await run_in_threadpool(inbox.accept, data)
        if attempt is not None and not attempt.record.get('background') and result['duplicate']:
            attempt.job_result(result)
        return JSONResponse(result,status_code=200 if result['duplicate'] else 202)

    @router.get('/api/bot/jobs/{job_id}')
    def show(job_id:str, request:Request):
        result = inbox.show(job_id)
        if (attempt := current_attempt()) is not None and request.headers.get(USER_READ_HEADER):
            if result['action'] in ACTIONS:
                attempt.record['action'] = result['action']
            attempt.job_result(result)
        return result

    @router.get('/api/bot/reviews/{review_id}/confirmation')
    def confirmation(review_id: str):
        return inbox.show(inbox.confirmation_id(review_id))

    return router
