from fastapi import APIRouter,Request
from starlette.concurrency import run_in_threadpool
from .drawings import body
from agentrader.chart.chart_bindings import BindingService
from agentrader.chart.binding_catalog import catalog
from agentrader.chart.binding_eligibility import inspect_binding
from agentrader.chart.local_chart_events import LocalChartEvents
from agentrader.chart.replay_report import replay_summary
from agentrader.shared.error_records import capture_result

def binding_router(service:BindingService,hub,*,shadow=None,previews=None):
 router=APIRouter()
 events=LocalChartEvents(service.database,service.owner)
 @router.get('/api/replay-validation')
 def validation():return replay_summary()
 @router.get('/api/workspaces/{workspace_id}/local-events')
 def local_events(workspace_id:str,namespace:str='replay:local',limit:int=50):return events.list_events(workspace_id,namespace,limit)
 @router.get('/api/binding-catalog')
 def evidence():return catalog()
 @router.get('/api/workspaces/{workspace_id}/bindings')
 def listing(workspace_id:str,target_type:str|None=None,object_id:str|None=None):return service.list_bindings(workspace_id,target_type,object_id)
 @router.get('/api/workspaces/{workspace_id}/bindings/{binding_id}')
 def show(workspace_id:str,binding_id:str,revision:int=0):return service.show(workspace_id,binding_id,revision)
 @router.get('/api/workspaces/{workspace_id}/bindings/{binding_id}/eligibility')
 def eligibility(workspace_id:str,binding_id:str):return capture_result(inspect_binding(service,hub,workspace_id,binding_id))
 @router.put('/api/workspaces/{workspace_id}/bindings/{binding_id}')
 async def save(workspace_id:str,binding_id:str,request:Request):
  data=await body(request,'request_id expected_binding_revision target symbol interval scale grid_times data_snapshot_hash query rule',limit=65536)
  return await run_in_threadpool(service.save_binding, workspace_id, binding_id, **data)
 if shadow is not None:
  @router.get('/api/workspaces/{workspace_id}/bindings/{binding_id}/shadow')
  def shadow_status(workspace_id:str,binding_id:str):return shadow.status(workspace_id,binding_id)
  @router.post('/api/workspaces/{workspace_id}/bindings/{binding_id}/shadow')
  async def shadow_command(workspace_id:str,binding_id:str,request:Request):
   data=await body(request,'expected_revision definition_hash action ttl_seconds',limit=4096)
   return capture_result(await run_in_threadpool(shadow.command, workspace_id, binding_id, **data))
 if previews is not None:
  @router.get('/api/workspaces/{workspace_id}/shadow-events/{event_id}/preview')
  def preview_show(workspace_id:str,event_id:str,version:int=0):return capture_result(previews.show(workspace_id,event_id,version))
  @router.post('/api/workspaces/{workspace_id}/shadow-events/{event_id}/preview')
  async def preview_create(workspace_id:str,event_id:str,request:Request):
   data=await body(request,'expected_version inputs',limit=4096)
   return capture_result(await run_in_threadpool(previews.create, workspace_id, event_id, **data))
 return router
