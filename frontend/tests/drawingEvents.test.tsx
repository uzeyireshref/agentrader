import {test} from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {act} from 'react';
import type {IChartApi,ISeriesApi,ISeriesPrimitive,Time} from 'lightweight-charts';
import type {Drawing,Geometry} from '../src/drawings/model.ts';
import DrawingLayer from '../src/drawings/DrawingLayer.tsx';
const dom=new JSDOM('<!doctype html><html><body></body></html>',{url:'http://localhost/'});
Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,SVGElement:dom.window.SVGElement,IS_REACT_ACT_ENVIRONMENT:true});
const {createRoot}=await import('react-dom/client');
const captures=new WeakMap<Element,Set<number>>();
Object.assign(dom.window.SVGElement.prototype,{setPointerCapture(this:Element,id:number){captures.set(this,new Set([id]));},hasPointerCapture(this:Element,id:number){return captures.get(this)?.has(id)??false;},releasePointerCapture(this:Element,id:number){captures.get(this)?.delete(id);pointer(this,'lostpointercapture',400,id);}});
function pointer(target:Element,type:string,y:number,id=1,primary=true){const event=new dom.window.MouseEvent(type,{bubbles:true,clientX:10,clientY:y,button:0});Object.defineProperties(event,{pointerId:{value:id},isPrimary:{value:primary}});target.dispatchEvent(event);}
const item:Drawing={drawing_id:'line',revision:1,workspace_id:'main',geometry:{kind:'horizontal',symbol:'BTCUSDT',price_source:'LAST_PRICE',anchors:[{time:1000,price:'100'}],label:'Test'},deleted:false,updated_at:1};
async function fixture(drawing:Drawing=item){
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);const options={handleScroll:{mouseWheel:false,pressedMouseMove:true},handleScale:{mouseWheel:false,pinch:true}};const original=structuredClone(options);const applied:unknown[]=[];const changes:Geometry[]=[];let primitive:ISeriesPrimitive<Time>|null=null;
 let scaleRows=[{time:1000},{time:1900},{time:4600}];
 const chart={options:()=>options,applyOptions:(value:unknown)=>applied.push(value),paneSize:()=>({width:800,height:500}),timeScale:()=>({timeToCoordinate:(time:number)=>{const index=scaleRows.findIndex(r=>r.time===time);return index<0?null:index*10;},options:()=>({barSpacing:10}),logicalToCoordinate:(v:number)=>Number.isInteger(v)?v*10:0,coordinateToLogical:(v:number)=>v/10})} as unknown as IChartApi;
 const series={priceScale:()=>({options:()=>({mode:0}),getVisibleRange:()=>({from:10,to:500}),setVisibleRange:()=>{throw Error('Unexpected viewport correction');}}),priceToCoordinate:(p:number)=>500-p,coordinateToPrice:(p:number)=>500-p,attachPrimitive:(p:ISeriesPrimitive<Time>)=>{primitive=p;p.attached?.({requestUpdate:()=>p.updateAllViews?.()} as never);},detachPrimitive:(p:ISeriesPrimitive<Time>)=>{p.detached?.();primitive=null;}} as unknown as ISeriesApi<'Candlestick'>;
 const groupChanges:{id:string;geometry:Geometry}[][]=[];
 const base={viewScale:'LINEAR' as 'LINEAR'|'LOG',selectedIds:undefined as string[]|undefined,changeMany:undefined as ((changes:{id:string;geometry:Geometry}[])=>Promise<void>)|undefined,symbol:'BTCUSDT',chart,series,rows:[{time:1000},{time:1900},{time:4600} ] as import('../src/types.ts').Candle[],items:[drawing],selected:'line',select:()=>{},change:async(_id:string,g:Geometry)=>{changes.push(g);},interval:'15m' as const,tick:.1,disabled:false};
 const render=async(extra:Partial<typeof base>={})=>{scaleRows=extra.rows??base.rows;await act(async()=>root.render(<DrawingLayer {...base} {...extra}/>));};await render();
 const group=host.querySelector('g[data-drawing]')!;
 const begin=async()=>{await act(async()=>{pointer(group,'pointerdown',400);pointer(group,'pointermove',380);});};
 const close=async()=>{await act(async()=>root.unmount());host.remove();};
 return {host,group,applied,original,changes,groupChanges,render,begin,close,invalidate:()=>primitive?.updateAllViews?.(),hasPrimitive:()=>primitive!==null};
}
test('release coordinates are committed even without a final pointermove',async()=>{
 const f=await fixture();try{await f.begin();await act(async()=>pointer(f.group,'pointerup',370));
 assert.equal(f.changes.length,1);assert.equal(f.changes[0].anchors[0].price,'130.0');
 }finally{await f.close();}
});
test('unchanged chart invalidations skip label geometry measurements',async()=>{
 const f=await fixture();try{
  let measurements=0;const svg=f.host.querySelector('svg')!;
  svg.getBoundingClientRect=()=>{measurements++;return {x:0,y:0,width:800,height:500} as DOMRect;};
  await act(async()=>{for(let i=0;i<20;i++)f.invalidate();});
  assert.equal(measurements,0);
 }finally{await f.close();}
});
for(const reason of ['escape','blur','pointercancel','capture-loss','symbol','interval','scale','disabled','unmount'])test('React drawing cancellation: '+reason,async()=>{const f=await fixture();await f.begin();assert.equal(f.applied.length,1);await act(async()=>{if(reason==='escape')window.dispatchEvent(new dom.window.KeyboardEvent('keydown',{key:'Escape'}));if(reason==='blur')window.dispatchEvent(new dom.window.Event('blur'));if(reason==='pointercancel')pointer(f.group,'pointercancel',380);if(reason==='capture-loss')pointer(f.group,'lostpointercapture',380);});if(reason==='symbol')await f.render({symbol:'ETHUSDT'});if(reason==='interval')await f.render({interval:'1h' as '15m'});if(reason==='scale')await f.render({viewScale:'LOG'});if(reason==='disabled')await f.render({disabled:true});if(reason==='unmount')await f.close();await act(async()=>pointer(f.group,'pointerup',380));assert.equal(f.changes.length,0);assert.equal(f.applied.length,2);assert.deepEqual(f.applied[1],f.original);if(reason!=='unmount')await f.close();});
test('React completed drag saves exactly once and capture cleanup does not cancel the save',async()=>{const f=await fixture();await f.begin();await act(async()=>pointer(f.group,'pointerup',380));assert.equal(f.changes.length,1);assert.equal(f.changes[0].anchors[0].price,'120.0');assert.equal(f.applied.length,2);await f.close();assert.equal(f.hasPrimitive(),false);});
for (const succeeds of [true, false]) {
 test('released drag holds its position until a delayed save ' + (succeeds ? 'succeeds' : 'fails'), async () => {
  const f = await fixture();
  const saves: Geometry[] = [];
  let finish!: () => void;
  const result = new Promise<void>(resolve => { finish = resolve; });
  const change = (_id: string, geometry: Geometry) => {
   saves.push(geometry);
   return result;
  };
  const position = () => Number(f.group.querySelector('.shape-line')!.getAttribute('y1'));
  try {
   await f.render({change});
   assert.equal(position(), 400);
   await f.begin();
   await act(async () => pointer(f.group, 'pointerup', 380));
   assert.equal(saves.length, 1);
   await f.render({change, disabled: true});
   assert.equal(position(), 380);
   await f.begin();
   await act(async () => pointer(f.group, 'pointerup', 360));
   assert.equal(saves.length, 1);
   assert.equal(position(), 380);

   const items = succeeds ? [{...item, revision: 2, geometry: saves[0]}] : [item];
   await act(async () => {
    await f.render({change, items});
    finish();
   });
   assert.equal(position(), succeeds ? 380 : 400);
  } finally {
   await f.close();
  }
 });
}
test('React second pointer cannot move or complete first pointer gesture',async()=>{const f=await fixture();await f.begin();await act(async()=>{pointer(f.group,'pointerdown',200,2,false);pointer(f.group,'pointermove',150,2,false);pointer(f.group,'pointerup',150,2,false);});assert.equal(f.changes.length,0);await act(async()=>pointer(f.group,'pointerup',380));assert.equal(f.changes[0].anchors[0].price,'120.0');await f.close();});
test('React drag can return to original point before release',async()=>{const f=await fixture();await f.begin();await act(async()=>{pointer(f.group,'pointermove',400);pointer(f.group,'pointerup',400);});assert.equal(f.changes[0].anchors[0].price,'100.0');await f.close();});

test('SVG line, zone and Fibonacci coordinates match independent known scale mapping',async()=>{
 for(const kind of ['trend','zone','fibonacci'] as const){const drawing={...item,geometry:{...item.geometry,kind,anchors:[{time:1900,price:'100'},{time:4600,price:'110'}]}};const f=await fixture(drawing);
  if(kind==='trend'){const line=f.host.querySelector('.shape-trend')!;assert.equal(Number(line.getAttribute('x1')),10);assert.equal(Number(line.getAttribute('x2')),20);assert.equal(Number(line.getAttribute('y1')),400);assert.equal(Number(line.getAttribute('y2')),390);}
  if(kind==='zone'){const box=f.host.querySelector('.shape-zone')!;assert.equal(Number(box.getAttribute('x')),10);assert.equal(Number(box.getAttribute('y')),390);assert.equal(Number(box.getAttribute('width')),10);assert.equal(Number(box.getAttribute('height')),10);}
  if(kind==='fibonacci'){for(const level of [0,.236,.382,.5,.618,.786,1]){const line=f.host.querySelector('[data-fib="'+level+'"]')!;assert.equal(Number(line.getAttribute('x1')),10);assert.equal(Number(line.getAttribute('x2')),20);assert.ok(Math.abs(Number(line.getAttribute('y1'))-(400-10*level))<1e-9);}}
  await f.close();
 }
});
import PerformancePanel from '../src/PerformancePanel.tsx';
test('performance panel runs only on request and cancellation removes scheduled work',async()=>{
 const nativeRaf=globalThis.requestAnimationFrame,nativeCancel=globalThis.cancelAnimationFrame;let serial=0;const queued=new Map<number,FrameRequestCallback>();globalThis.requestAnimationFrame=callback=>{queued.set(++serial,callback);return serial;};globalThis.cancelAnimationFrame=id=>{queued.delete(id);};
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);
 try{await act(async()=>root.render(<PerformancePanel candles={4000} drawings={200} status="LIVE" symbol="BTCUSDT" interval="15m"/>));assert.equal(queued.size,0);const buttons=()=>Array.from(host.querySelectorAll('button'));await act(async()=>buttons().find(b=>b.textContent==='10 sn ön kontrol')!.click());assert.equal(queued.size,1);assert.match(host.textContent!,/Ölçüm sürüyor/);await act(async()=>buttons().find(b=>b.textContent==='Ölçümü iptal et')!.click());assert.equal(queued.size,0);await act(async()=>buttons().find(b=>b.textContent==='10 sn ön kontrol')!.click());assert.equal(queued.size,1);await act(async()=>root.unmount());assert.equal(queued.size,0);}finally{host.remove();globalThis.requestAnimationFrame=nativeRaf;globalThis.cancelAnimationFrame=nativeCancel;}
});

test('unchanged viewport invalidations produce no SVG attribute mutations',async()=>{const drawing={...item,geometry:{...item.geometry,kind:'fibonacci' as const,anchors:[{time:1900,price:'100'},{time:4600,price:'110'}]}};const f=await fixture(drawing);const mutations:MutationRecord[]=[];const observer=new dom.window.MutationObserver(records=>mutations.push(...records));observer.observe(f.host,{attributes:true,subtree:true});await act(async()=>{for(let i=0;i<20;i++)f.invalidate();});assert.equal(mutations.length+observer.takeRecords().length,0);observer.disconnect();await f.close();});
test('projection cache resets when anchor handles are removed and reintroduced',async()=>{const drawing={...item,geometry:{...item.geometry,kind:'trend' as const,anchors:[{time:1900,price:'100'},{time:4600,price:'110'}]}};const f=await fixture(drawing);await f.render({selected:'other'});assert.equal(f.host.querySelectorAll('circle').length,0);await f.render({selected:'line'});const circle=f.host.querySelector('circle[data-anchor="1"]')!;assert.equal(Number(circle.getAttribute('cx')),20);assert.equal(Number(circle.getAttribute('cy')),390);await f.close();});

import {useDrawings} from '../src/drawings/useDrawings.ts';
import DrawingPanel from '../src/drawings/DrawingPanel.tsx';
test('keyless workspace loads and creates drawing without pairing or token UI',async()=>{const originalFetch=globalThis.fetch;const requests:string[]=[];let api:ReturnType<typeof useDrawings>|null=null;const host=document.createElement('div');document.body.append(host);const root=createRoot(host);globalThis.fetch=async(input,options)=>{const path=String(input);requests.push(path);if(path==='/api/workspaces/main')return Response.json({revision:0,preferences:{symbol:'BTCUSDT',interval:'15m'}});if(options?.method==='POST'){const body=JSON.parse(String(options.body));return Response.json({...item,geometry:body.geometry});}return Response.json({drawings:[]});};function Harness(){api=useDrawings('BTCUSDT','15m',()=>{});return <DrawingPanel manager={api}/>;}try{await act(async()=>root.render(<Harness/>));assert.equal(api!.loading,false);assert.equal(api!.available,true);assert.match(host.textContent!,/Sunucu kaydı açık/);assert.equal(host.querySelector('input[type=password]'),null);await act(async()=>api!.create(item.geometry));assert.equal(api!.items.length,1);assert.equal(requests.some(path=>path.includes('/api/session')),false);}finally{await act(async()=>root.unmount());host.remove();globalThis.fetch=originalFetch;}});

import AlignmentPanel from '../src/AlignmentPanel.tsx';
test('alignment panel measures DOM origin against engine and flags a missing SVG shape',async()=>{const nativeRaf=globalThis.requestAnimationFrame,nativeCancel=globalThis.cancelAnimationFrame;globalThis.requestAnimationFrame=callback=>{queueMicrotask(()=>callback(performance.now()));return 1;};globalThis.cancelAnimationFrame=()=>{};const stage=document.createElement('div');stage.className='chart-stage';stage.innerHTML='<div class="native-pane"><canvas></canvas></div><svg class="drawings-overlay"><g data-drawing="line"><line class="shape-trend" x1="2" x2="12" y1="400" y2="390"/></g></svg>';document.body.append(stage);const host=document.createElement('div');document.body.append(host);const root=createRoot(host);const pane=stage.querySelector<HTMLElement>('.native-pane')!,canvas=pane.querySelector('canvas')!,svg=stage.querySelector('svg')!;canvas.getBoundingClientRect=()=>({left:100,top:200,width:800,height:500}) as DOMRect;svg.getBoundingClientRect=()=>({left:108,top:200,width:800,height:500}) as DOMRect;const chart={chartElement:()=>pane,paneSize:()=>({width:800,height:500}),panes:()=>[{getHTMLElement:()=>pane}],timeScale:()=>({timeToCoordinate:(t:number)=>t===1900?10:t===4600?20:null})} as unknown as IChartApi;const series={priceToCoordinate:(p:number)=>500-p} as unknown as ISeriesApi<'Candlestick'>;const drawing={...item,geometry:{...item.geometry,kind:'trend' as const,anchors:[{time:1900,price:'100'},{time:4600,price:'110'}]}};try{await act(async()=>root.render(<AlignmentPanel chart={chart} series={series} rows={[{time:1900},{time:4600}] as import('../src/types.ts').Candle[]} items={[drawing]} symbol="BTCUSDT" interval="15m"/>));await act(async()=>host.querySelector('button')!.click());let report=JSON.parse(host.querySelector('pre')!.textContent!);assert.equal(report.result,'CHECKED_POINTS_PASSED');assert.equal(report.checked_points,2);assert.equal(report.overlay_canvas_offset_css_px.x,8);stage.querySelector('.shape-trend')!.remove();await act(async()=>host.querySelector('button')!.click());report=JSON.parse(host.querySelector('pre')!.textContent!);assert.equal(report.result,'FAILED');assert.equal(report.failed_drawings,1);}finally{await act(async()=>root.unmount());host.remove();stage.remove();globalThis.requestAnimationFrame=nativeRaf;globalThis.cancelAnimationFrame=nativeCancel;}});

test('React trend/Fibonacci fractional UTC anchors stay between native integer bar coordinates',async()=>{for(const kind of ['trend','zone','fibonacci'] as const){const drawing={...item,geometry:{...item.geometry,kind,anchors:[{time:3250,price:'100'},{time:4600,price:'110'}]}};const f=await fixture(drawing);const selector=kind==='trend'?'.shape-trend':kind==='zone'?'.shape-zone':'[data-fib="0"]';const shape=f.host.querySelector(selector)!;const x=Number(shape.getAttribute(kind==='zone'?'x':'x1'));assert.equal(x,15);await f.close();}});

test('selected trend handles stay after overlapping Fibonacci hit areas and edit only their own anchor',async()=>{const trend={...item,geometry:{...item.geometry,kind:'trend' as const,anchors:[{time:1900,price:'100'},{time:4600,price:'110'}]}};const fib={...trend,drawing_id:'fib',geometry:{...trend.geometry,kind:'fibonacci' as const}};const f=await fixture(trend);await f.render({items:[trend,fib]});const svg=f.host.querySelector('svg')!,handles=svg.lastElementChild!;assert.equal(handles.getAttribute('data-drawing-handles'),'line');assert.equal(f.host.querySelectorAll('g[data-drawing]').length,2);assert.equal(f.host.querySelectorAll('g[data-drawing-handles]').length,1);const anchor=handles.querySelector('[data-anchor="0"]')!;assert.equal(Number(anchor.getAttribute('cx')),10);assert.equal(Number(anchor.getAttribute('cy')),400);await act(async()=>{pointer(anchor,'pointerdown',400);pointer(handles,'pointermove',380);pointer(handles,'pointerup',380);});assert.equal(f.changes.length,1);assert.equal(f.changes[0].kind,'trend');assert.equal(f.changes[0].anchors[0].price,'120.0');assert.deepEqual(f.changes[0].anchors[1],trend.geometry.anchors[1]);assert.equal(fib.geometry.anchors[0].price,'100');await f.close();});
test('top-layer anchor drag cancels without saving and releases chart lock',async()=>{const trend={...item,geometry:{...item.geometry,kind:'trend' as const,anchors:[{time:1900,price:'100'},{time:4600,price:'110'}]}};const f=await fixture(trend);const handles=f.host.querySelector('[data-drawing-handles]')!,anchor=handles.querySelector('[data-anchor="0"]')!;await act(async()=>{pointer(anchor,'pointerdown',400);pointer(handles,'pointermove',380);window.dispatchEvent(new dom.window.KeyboardEvent('keydown',{key:'Escape'}));pointer(handles,'pointerup',380);});assert.equal(f.changes.length,0);assert.equal(f.applied.length,2);assert.deepEqual(f.applied[1],f.original);await f.close();});

 test('every Fibonacci hit area follows its own visible exact level',async()=>{
 const drawing={...item,geometry:{...item.geometry,kind:'fibonacci' as const,anchors:[{time:4600,price:'110'},{time:1900,price:'100'}]}};
 const f=await fixture(drawing);
 try{for(const level of ['0','0.236','0.382','0.5','0.618','0.786','1']){
  const visible=f.host.querySelector('.shape-line[data-fib="'+level+'"]')!,hit=f.host.querySelector('.hit-line[data-fib="'+level+'"]')!;
  for(const attribute of ['x1','x2','y1','y2'])assert.equal(hit.getAttribute(attribute),visible.getAttribute(attribute));
 }}finally{await f.close();}
 });

test('ruler renders line area summary and owns its handle drag',async()=>{
 const baseTime=1800000000,geometry:Geometry={kind:'ruler',schema:'chart-ruler/1',symbol:'BTCUSDT',price_source:'LAST_PRICE',label:'Cetvel',anchors:[{time:baseTime,price:'100'},{time:baseTime+1800,price:'110'}]};
 const f=await fixture({...item,geometry});
 try{await f.render({rows:[{time:baseTime},{time:baseTime+900},{time:baseTime+1800}] as import('../src/types.ts').Candle[],tick:.25});
  assert.equal(f.host.querySelectorAll('.ruler-area').length,1);assert.match(f.host.querySelector('.ruler-price')!.textContent!,/40 tick/);assert.match(f.host.querySelector('.ruler-context')!.textContent!,/3 mum/);
  const handles=f.host.querySelector('[data-drawing-handles]')!,anchor=handles.querySelector('[data-anchor="0"]')!;
  await act(async()=>{pointer(anchor,'pointerdown',400);pointer(handles,'pointermove',380);pointer(handles,'pointerup',380);});
  assert.equal(f.changes.length,1);assert.equal(f.changes[0].schema,'chart-ruler/1');assert.equal(f.changes[0].anchors[0].price,'120.00');assert.equal(f.changes[0].anchors[1].price,'110');
 }finally{await f.close();}
});
test('ruler pointer cancellation saves no measurement and releases the chart',async()=>{
 const drawing={...item,geometry:{...item.geometry,kind:'ruler' as const,schema:'chart-ruler/1' as const,anchors:[{time:1000,price:'100'},{time:1900,price:'100'}]}};
 const f=await fixture(drawing);try{await f.begin();await act(async()=>{pointer(f.group,'pointercancel',380);pointer(f.group,'pointerup',380);});assert.equal(f.changes.length,0);assert.equal(f.applied.length,2);}finally{await f.close();}
});

import {drawingManagement} from '../src/drawings/model.ts';
test('mixed selection drag leaves locked geometry fixed and commits free objects once',async()=>{
 const f=await fixture();const locked={...item,drawing_id:'locked',management:{...drawingManagement(),locked:true},geometry:{...item.geometry,anchors:[{time:1000,price:'130'}]}};const second={...item,drawing_id:'second',geometry:{...item.geometry,anchors:[{time:1000,price:'160'}]}};
 try{await f.render({items:[item,locked,second],selectedIds:['line','locked','second'],changeMany:async changes=>{f.groupChanges.push(changes);}});await f.begin();
  assert.equal(f.host.querySelector('[data-drawing="locked"] .shape-line')!.getAttribute('y1'),'370');
  assert.equal(f.host.querySelector('[data-drawing="second"] .shape-line')!.getAttribute('y1'),'320');
  await act(async()=>pointer(f.group,'pointerup',380));assert.equal(f.changes.length,0);assert.equal(f.groupChanges.length,1);assert.deepEqual(f.groupChanges[0].map(c=>[c.id,c.geometry.anchors[0].price]),[['line','120.0'],['second','180.0']]);
 }finally{await f.close();}
});
test('hidden and timeframe-filtered drawings are absent, locked single drag cannot save',async()=>{
 const locked={...item,management:{...drawingManagement(),locked:true}};const f=await fixture(locked);
 try{await f.begin();await act(async()=>pointer(f.group,'pointerup',380));assert.equal(f.changes.length,0);assert.equal(f.applied.length,0);
 await f.render({items:[{...item,management:{...drawingManagement(),hidden:true}}]});assert.equal(f.host.querySelector('[data-drawing]'),null);
 await f.render({items:[{...item,management:{...drawingManagement(),intervals:['1h']}}]});assert.equal(f.host.querySelector('[data-drawing]'),null);
 await f.render({interval:'1h' as '15m',items:[{...item,management:{...drawingManagement(),intervals:['1h']}}]});assert.ok(f.host.querySelector('[data-drawing]'));
 }finally{await f.close();}
});
test('group preview cancels on context change without partial writes',async()=>{const f=await fixture();try{await f.render({items:[item,{...item,drawing_id:'second'}],selectedIds:['line','second'],changeMany:async c=>{f.groupChanges.push(c);}});await f.begin();await f.render({symbol:'ETHUSDT'});await act(async()=>pointer(f.group,'pointerup',380));assert.equal(f.groupChanges.length,0);assert.equal(f.changes.length,0);assert.equal(f.applied.length,2);}finally{await f.close();}});

test('channel native geometry and validity repaint when a gap outside anchors changes no coordinates',async()=>{
 const rows=Array.from({length:12},(_,i)=>({time:1800000000+i*900})) as import('../src/types.ts').Candle[];
 const drawing:Drawing={...item,geometry:{schema:'chart-channel/1',kind:'parallel_channel',symbol:'BTCUSDT',price_source:'LAST_PRICE',label:'channel',anchors:[{time:rows[2].time,price:'100.25'},{time:rows[6].time,price:'110.75'},{time:rows[4].time,price:'115.5'}]}};
 const f=await fixture(drawing);try{await f.render({rows});assert.equal(f.group.getAttribute('style')?.includes('display: none'),false);assert.equal(f.host.querySelectorAll('[data-drawing-handles] circle').length,3);
 for(const [name,y0,y1] of [['base',399.75,389.25],['offset',389.75,379.25],['middle',394.75,384.25]] as const){const line=f.host.querySelector('[data-channel="'+name+'"]')!;assert.equal(Number(line.getAttribute('x1')),20);assert.equal(Number(line.getAttribute('x2')),60);assert.equal(Number(line.getAttribute('y1')),y0);assert.equal(Number(line.getAttribute('y2')),y1);}
 await f.render({rows:rows.filter((_,i)=>i!==10)});assert.equal((f.group as SVGElement).style.display,'none');await f.render({rows});assert.equal((f.group as SVGElement).style.display,'');
 }finally{await f.close();}
});

test('log view hides unsupported slope and restores it without saving an edit',async()=>{const drawing={...item,geometry:{...item.geometry,kind:'trend' as const,anchors:[{time:1900,price:'100'},{time:4600,price:'110'}]}};const f=await fixture(drawing);try{await f.render({viewScale:'LOG'});assert.equal((f.group as SVGElement).style.display,'none');assert.equal(f.host.querySelector('[data-drawing-handles]'),null);await f.render({viewScale:'LINEAR'});assert.equal((f.group as SVGElement).style.display,'');assert.equal(f.changes.length,0);}finally{await f.close();}});
test('log view permits selecting a horizontal level but no pointer geometry edit',async()=>{const f=await fixture();try{await f.render({viewScale:'LOG'});await f.begin();await act(async()=>pointer(f.group,'pointerup',380));assert.equal(f.changes.length,0);assert.equal(f.applied.length,0);assert.notEqual((f.group as SVGElement).style.display,'none');}finally{await f.close();}});

for(const kind of ['text','note','price_label'] as const)test('annotation '+kind+' renders safe content, hit box, and one moving anchor',async()=>{const drawing:Drawing={...item,geometry:{...item.geometry,kind,schema:'chart-annotation/1',text:kind==='price_label'?'Caption':'<script>hello</script>\nİkinci'}};const f=await fixture(drawing);try{assert.equal(f.host.querySelector('script'),null);assert.ok(f.host.querySelector('.annotation-body')!.textContent!.includes(kind==='price_label'?'100':'<script>hello</script>'));const rect=f.host.querySelector('.annotation-hit')!;assert.ok(Number(rect.getAttribute('width'))>=64);assert.equal(f.host.querySelectorAll('[data-drawing-handles] circle').length,1);await f.begin();await act(async()=>pointer(f.group,'pointerup',380));assert.equal(f.changes.length,1);assert.equal(f.changes[0].text,drawing.geometry.text);assert.equal(f.changes[0].anchors[0].price,'120.0');}finally{await f.close();}});

test('offscreen annotation anchor hides the card instead of pinning a misleading visible corner',async()=>{const drawing:Drawing={...item,geometry:{...item.geometry,kind:'note',schema:'chart-annotation/1',text:'Persistent note'}};const f=await fixture(drawing);try{await f.render({items:[{...drawing,geometry:{...drawing.geometry,anchors:[{time:1000,price:'600'}]}}]});assert.equal((f.group as SVGElement).style.display,'none');await f.render({items:[drawing]});assert.equal((f.group as SVGElement).style.display,'');assert.ok(f.host.querySelector('.annotation-body')!.textContent!.includes('Persistent note'));}finally{await f.close();}});
