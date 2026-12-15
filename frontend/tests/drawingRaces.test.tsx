import {test} from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {act} from 'react';
import {useDrawings} from '../src/drawings/useDrawings.ts';
import type {Drawing,Workspace} from '../src/drawings/model.ts';
import type {DrawingPackage} from '../src/drawings/drawingPackage.ts';
import type {Interval} from '../src/types.ts';
const dom=new JSDOM('<!doctype html><html><body></body></html>',{url:'http://localhost/'});
Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true});
const {createRoot}=await import('react-dom/client');
function deferred<T>(){let resolve!:(v:T)=>void,reject!:(e:unknown)=>void;const promise=new Promise<T>((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};}
const workspace=(revision=0,symbol='BTCUSDT'):Workspace=>({revision,preferences:{symbol,interval:'15m'}});
const item=(symbol='BTCUSDT',revision=1):Drawing=>({drawing_id:symbol,revision,workspace_id:'main',geometry:{kind:'horizontal',symbol,price_source:'LAST_PRICE',anchors:[{time:1800000000,price:String(100+revision)}],label:symbol},deleted:false,updated_at:revision});
async function harness(handler:(path:string,options?:RequestInit)=>Promise<Response>){const original=globalThis.fetch;globalThis.fetch=(input,options)=>handler(String(input),options);const host=document.createElement('div');document.body.append(host);const root=createRoot(host);let api!:ReturnType<typeof useDrawings>;const restored:string[]=[];function Harness({symbol,interval}:{symbol:string;interval:Interval}){api=useDrawings(symbol,interval,s=>restored.push(s));return <div/>;}const render=async(symbol='BTCUSDT',interval:Interval='15m')=>{await act(async()=>root.render(<Harness symbol={symbol} interval={interval}/>));};await render();return {api:()=>api,render,restored,close:async()=>{await act(async()=>root.unmount());host.remove();globalThis.fetch=original;}};}
test('real hook ignores delayed A read after A to B to A transition',async()=>{const stale=deferred<Response>();let btcReads=0;const f=await harness(async path=>{if(path==='/api/workspaces/main')return Response.json(workspace());if(path.includes('BTCUSDT'))return ++btcReads===1?stale.promise:Response.json({drawings:[item('BTCUSDT',2)]});return Response.json({drawings:[item('ETHUSDT')]});});try{await f.render('ETHUSDT');await f.render('BTCUSDT');await act(async()=>stale.resolve(Response.json({drawings:[item('BTCUSDT',1)]})));assert.equal(f.api().items[0].revision,2);assert.equal(f.api().loading,false);}finally{await f.close();}});
test('lost write response retries exactly the same request identity and body',async()=>{const bodies:string[]=[];const f=await harness(async(path,options)=>{if(options?.method==='POST'){bodies.push(String(options.body));if(bodies.length===1)throw Error('response lost');return Response.json(item('BTCUSDT',2));}if(path==='/api/workspaces/main')return Response.json(workspace());return Response.json({drawings:[item()]});});try{await act(async()=>f.api().create(item().geometry));assert.equal(f.api().retryable,true);await act(async()=>f.api().retry());assert.equal(bodies.length,2);assert.equal(bodies[0],bodies[1]);assert.equal(f.api().items.length,1);assert.equal(f.api().items[0].revision,2);assert.equal(f.api().retryable,false);}finally{await f.close();}});
test('late write for BTC never appears in ETH drawing list',async()=>{const write=deferred<Response>();const f=await harness(async(path,options)=>{if(options?.method==='PATCH')return write.promise;if(path==='/api/workspaces/main')return Response.json(workspace());return Response.json({drawings:[item(path.includes('ETHUSDT')?'ETHUSDT':'BTCUSDT')]});});try{let pending!:Promise<void>;await act(async()=>{pending=f.api().change('BTCUSDT',item().geometry);});await f.render('ETHUSDT');await act(async()=>{write.resolve(Response.json(item('BTCUSDT',2)));await pending;});assert.deepEqual(f.api().items.map(d=>d.geometry.symbol),['ETHUSDT']);assert.equal(f.api().canUndo,false);}finally{await f.close();}});
test('stale reload after a successful pending write cannot restore old revision',async()=>{const write=deferred<Response>(),stale=deferred<Response>();let btcReads=0,revision=1;const f=await harness(async(path,options)=>{if(options?.method==='PATCH')return write.promise;if(path==='/api/workspaces/main')return Response.json(workspace());if(path.includes('BTCUSDT')){btcReads++;if(btcReads===2)return stale.promise;return Response.json({drawings:[item('BTCUSDT',revision)]});}return Response.json({drawings:[item('ETHUSDT')]});});try{let pending!:Promise<void>;await act(async()=>{pending=f.api().change('BTCUSDT',item().geometry);});await f.render('ETHUSDT');await f.render('BTCUSDT');await act(async()=>{revision=2;write.resolve(Response.json(item('BTCUSDT',2)));await pending;});await act(async()=>stale.resolve(Response.json({drawings:[item('BTCUSDT',1)]})));assert.equal(f.api().loading,false);assert.equal(f.api().items[0].revision,2);}finally{await f.close();}});
test('late bootstrap cannot restore stale preferences after manual refresh',async()=>{const initial=deferred<Response>();let workspaceReads=0;const f=await harness(async path=>{if(path==='/api/workspaces/main')return ++workspaceReads===1?initial.promise:Response.json(workspace(2,'ETHUSDT'));return Response.json({drawings:[item()]});});try{await act(async()=>f.api().refresh());await act(async()=>initial.resolve(Response.json(workspace(0,'BTCUSDT'))));assert.equal(f.restored.length,0);assert.equal(f.api().available,true);}finally{await f.close();}});
test('revision conflict keeps old view until reload and reload clears unsafe retry',async()=>{let writes=0;const f=await harness(async(path,options)=>{if(options?.method==='PATCH'){writes++;return Response.json({error:{code:'DRAWING_REVISION_CONFLICT'}},{status:409});}if(path==='/api/workspaces/main')return Response.json(workspace());return Response.json({drawings:[item('BTCUSDT',writes?2:1)]});});try{await act(async()=>f.api().change('BTCUSDT',item().geometry));assert.equal(f.api().items[0].revision,1);assert.equal(f.api().retryable,true);assert.match(f.api().message,/başka bir ekranda/);await act(async()=>f.api().refresh());assert.equal(f.api().items[0].revision,2);assert.equal(f.api().retryable,false);assert.equal(f.api().canUndo,false);await act(async()=>f.api().retry());assert.equal(writes,1);}finally{await f.close();}});
test('bootstrap response after unmount cannot publish preference restoration',async()=>{const initial=deferred<Response>();const f=await harness(async()=>initial.promise);await f.close();await act(async()=>initial.resolve(Response.json(workspace())));assert.equal(f.restored.length,0);});


test('delayed bootstrap keeps user-selected market and still loads its drawings',async()=>{const initial=deferred<Response>();const f=await harness(async path=>path==='/api/workspaces/main'?initial.promise:Response.json({drawings:[item('ETHUSDT')]}));try{await f.render('ETHUSDT');await act(async()=>initial.resolve(Response.json(workspace())));assert.deepEqual(f.restored,[]);assert.equal(f.api().available,true);assert.equal(f.api().loading,false);assert.equal(f.api().items[0].geometry.symbol,'ETHUSDT');}finally{await f.close();}});

test('delayed bootstrap cannot override a market roundtrip back to initial selection',async()=>{const initial=deferred<Response>();const f=await harness(async path=>path==='/api/workspaces/main'?initial.promise:Response.json({drawings:[item()]}));try{await f.render('ETHUSDT');await f.render('BTCUSDT');await act(async()=>initial.resolve(Response.json(workspace(1,'ETHUSDT'))));assert.deepEqual(f.restored,[]);assert.equal(f.api().available,true);}finally{await f.close();}});

test('delayed bootstrap cannot override a manually changed timeframe',async()=>{const initial=deferred<Response>();const f=await harness(async path=>path==='/api/workspaces/main'?initial.promise:Response.json({drawings:[item()]}));try{await f.render('BTCUSDT','4h');await act(async()=>initial.resolve(Response.json(workspace())));assert.deepEqual(f.restored,[]);assert.equal(f.api().available,true);}finally{await f.close();}});

test('untouched initial selection still restores saved workspace preferences',async()=>{const initial=deferred<Response>();const f=await harness(async path=>path==='/api/workspaces/main'?initial.promise:Response.json({drawings:[item()]}));try{await act(async()=>initial.resolve(Response.json(workspace(2,'ETHUSDT'))));assert.deepEqual(f.restored,['ETHUSDT']);assert.equal(f.api().available,true);}finally{await f.close();}});

import {drawingManagement} from '../src/drawings/model.ts';
test('atomic group response loss retries identical payload and one undo restores both drawings',async()=>{
 const a={...item(),management:drawingManagement()},b={...item(),drawing_id:'second',management:drawingManagement()};const writes:string[]=[];let lost=true;
 const f=await harness(async(path,options)=>{if(path.includes('drawing-operations')){writes.push(String(options?.body));const body=JSON.parse(String(options?.body));if(lost){lost=false;throw Error('lost response');}return Response.json({drawings:body.operations.map((o:any)=>({...a,...o,revision:o.expected_revision+1}))});}if(path==='/api/workspaces/main')return Response.json(workspace());return Response.json({drawings:[a,b]});});
 try{await act(async()=>f.api().changeMany([a,b].map(d=>({id:d.drawing_id,geometry:{...d.geometry,label:'moved'}}))));assert.equal(f.api().retryable,true);assert.equal(f.api().items[0].geometry.label,a.geometry.label);
 await act(async()=>f.api().retry());assert.equal(writes[0],writes[1]);assert.equal(f.api().canUndo,true);assert.equal(f.api().items.length,2);
 await act(async()=>f.api().undoLast());assert.equal(JSON.parse(writes[2]).operations.length,2);assert.equal(f.api().items.every(d=>d.geometry.label===a.geometry.label),true);assert.equal(f.api().canUndo,false);assert.equal(f.api().canRedo,true);
 }finally{await f.close();}
});
test('group conflict keeps all local heads unchanged and refresh clears stale history',async()=>{const a={...item(),management:drawingManagement()},b={...a,drawing_id:'second'};let fresh=false;const f=await harness(async(path,options)=>{if(path.includes('drawing-operations'))return new Response('{}',{status:409});if(path==='/api/workspaces/main')return Response.json(workspace());return Response.json({drawings:[{...a,revision:fresh?3:1},b]});});try{await act(async()=>f.api().changeMany([a,b].map(d=>({id:d.drawing_id,geometry:{...d.geometry,label:'move'}}))));assert.equal(f.api().retryable,true);assert.deepEqual(f.api().items.map(d=>d.revision),[1,1]);assert.equal(f.api().canUndo,false);fresh=true;await act(async()=>f.api().refresh());assert.equal(f.api().items[0].revision,3);assert.equal(f.api().retryable,false);}finally{await f.close();}});
test('late group save after market switch cannot select old drawings or add history to new market',async()=>{const pending=deferred<Response>();const a={...item(),management:drawingManagement()};const f=await harness(async(path,options)=>path.includes('drawing-operations')?pending.promise:path==='/api/workspaces/main'?Response.json(workspace()):Response.json({drawings:[path.includes('ETHUSDT')?item('ETHUSDT'):a]}));try{let save!:Promise<void>;await act(async()=>{save=f.api().properties(a.drawing_id,{...drawingManagement(a),hidden:true});});await f.render('ETHUSDT');await act(async()=>{pending.resolve(Response.json({drawings:[{...a,revision:2,management:{...drawingManagement(a),hidden:true}}]}));await save;});assert.equal(f.api().items[0].geometry.symbol,'ETHUSDT');assert.equal(f.api().selected,null);assert.equal(f.api().canUndo,false);}finally{await f.close();}});

test('package paste only retries uncertain failures and reuses the original request', async () => {
 const imported = {...item(), drawing_id: 'imported', management: drawingManagement()};
 const drawingPackage: DrawingPackage = {
  schema: 'chart-drawing-package/1',
  market: {source: 'binance_usdm_demo_trade_price', environment: 'demo_public', product: 'USD-M',
   price_type: 'LAST_PRICE', symbol: 'BTCUSDT', interval: '15m'},
  items: [{geometry: imported.geometry, management: imported.management, linked_note: null}],
 };
 const writes: string[] = [];
 const f = await harness(async (path, options) => {
  if (path.endsWith('/drawing-packages/paste')) {
   writes.push(String(options?.body));
   if (writes.length === 1) return Response.json({}, {status: 422});
   if (writes.length === 2) return Response.json({}, {status: 429});
   return Response.json({drawings: [imported]});
  }
  if (path === '/api/workspaces/main') return Response.json(workspace());
  return Response.json({drawings: []});
 });
 try {
  await act(async () => { assert.equal(await f.api().pastePackage(drawingPackage), false); });
  assert.equal(f.api().retryable, false);
  await act(async () => { await f.api().retry(); });
  assert.equal(writes.length, 1);
  await act(async () => { assert.equal(await f.api().pastePackage(drawingPackage), false); });
  assert.equal(f.api().retryable, true);
  assert.deepEqual(f.api().items, []);
  await act(async () => { assert.equal(await f.api().retry(), true); });
  assert.equal(writes[2], writes[1]);
  assert.notEqual(JSON.parse(writes[1]).request_id, JSON.parse(writes[0]).request_id);
  assert.deepEqual(f.api().items, [imported]);
  assert.equal(f.api().retryable, false);
  assert.equal(f.api().canUndo, true);
 } finally {
  await f.close();
 }
});

test('drawing save locks immediately but shows feedback only for a slow request', async t => {
 t.mock.timers.enable({apis: ['setTimeout']});
 let response = deferred<Response>();
 let writes = 0;
 const f = await harness(async (path, options) => {
  if (options?.method === 'PATCH') {
   writes++;
   return response.promise;
  }
  if (path === '/api/workspaces/main') return Response.json(workspace());
  return Response.json({drawings: [item()]});
 });
 try {
  let saving!: Promise<void>;
  await act(async () => { saving = f.api().change('BTCUSDT', item().geometry); });
  assert.equal(f.api().busy, true);
  assert.equal(f.api().showSaving, false);
  await act(async () => { await f.api().change('BTCUSDT', item().geometry); });
  assert.equal(writes, 1);
  await act(async () => {
   t.mock.timers.tick(80);
   response.resolve(Response.json(item('BTCUSDT', 2)));
   await saving;
  });
  await act(async () => { t.mock.timers.tick(300); });
  assert.equal(f.api().showSaving, false);

  response = deferred<Response>();
  await act(async () => { saving = f.api().change('BTCUSDT', item().geometry); });
  await act(async () => { t.mock.timers.tick(360); });
  assert.equal(f.api().showSaving, true);
  await act(async () => {
   response.resolve(Response.json({}, {status: 409}));
   await saving;
  });
  assert.equal(f.api().busy, false);
  assert.equal(f.api().showSaving, false);
  assert.match(f.api().message, /başka bir ekranda/);
 } finally {
  await f.close();
 }
});
