from fastapi import APIRouter,Request
from starlette.concurrency import run_in_threadpool
from .drawings import body
from agentrader.chart.price_alerts import definition

def alert_router(service,market,worker):
    router=APIRouter()

    def save_definition(value, alert_id=None, revision=0):
        checked = definition(value)
        market.selection(checked['symbol'], checked['interval'])
        return service.save(checked, alert_id, revision)

    @router.get('/api/alerts')
    def listing():return dict(schema='price-alerts/1',alerts=service.list(),events=service.events(),scope='CLOSED_AND_SAMPLED_LIVE_CANDLE_LOCAL_HISTORY',runtime_error=worker.error,order_authority=False)
    @router.post('/api/alerts',status_code=201)
    async def create(request:Request):
        data = await body(request, 'definition', limit=65536)
        return await run_in_threadpool(save_definition, data['definition'])
    @router.put('/api/alerts/{alert_id}')
    async def edit(alert_id:str,request:Request):
        data = await body(request, 'definition revision', limit=65536)
        return await run_in_threadpool(save_definition, data['definition'], alert_id, data['revision'])
    @router.post('/api/alerts/{alert_id}/action')
    async def action(alert_id:str,request:Request):
        data = await body(request, 'revision action')
        await run_in_threadpool(service.action, alert_id, **data)
        return {'ok':True}
    return router
