import {test,beforeEach} from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {act} from 'react';
import BotLiveReview from '../src/trading/BotLiveReview.tsx';
import BotConnected from '../src/trading/BotConnected.tsx';
import {draftForServer,type BotReviewResult} from '../src/trading/botApi.ts';
import {previewBotDraft} from '../src/trading/orderDraft';
import {liveCommand} from '../src/trading/BotLiveCommands.tsx';
const snapshotJob = {action:'SNAPSHOT', created_at:1, updated_at:1, error_code:null, state:'SUCCEEDED'};
const dom=new JSDOM('<html><body></body></html>',{url:'http://localhost/'});
Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,HTMLDialogElement:dom.window.HTMLDialogElement,localStorage:dom.window.localStorage,IS_REACT_ACT_ENVIRONMENT:true});
Object.assign(dom.window.HTMLDialogElement.prototype,{showModal(this:HTMLDialogElement){this.setAttribute('open','');},close(this:HTMLDialogElement){this.removeAttribute('open');}});
const {createRoot}=await import('react-dom/client');
beforeEach(()=>{window.history.replaceState({},'', '/');});
test('live command forms preserve account scope, decimal text and normal/algo identity boundaries',()=>{
 assert.deepEqual(liveCommand('SET_POSITION_MODE','BTCUSDT',{enabled:'true'},null,[],[]),{operation:'SET_POSITION_MODE',scope:{affected_products:['USD-M','COIN-M']},parameters:{enabled:true}});
 assert.deepEqual(liveCommand('BATCH_CANCEL_ORDERS','BTCUSDT',{foreign:'false'},null,[],[{client_id:'normal-1',quantity:'',price:''}]).parameters,{targets:[{namespace:'NORMAL',client_id:'normal-1'}],include_foreign:false});
 assert.throws(()=>liveCommand('CLOSE_POSITION','BTCUSDT',{session:'unverified'},null,[],[]));
 const snapshot={sessions:[{session_id:'v2-id',symbol:'ETHUSDT',engine:'v2',state:'PROTECTED',plan:{execution:{strategy:'SINGLE'}}}]} as any;
 assert.throws(()=>liveCommand('CLOSE_POSITION','BTCUSDT',{session:'v2-id'},{...snapshot,sessions:[{...snapshot.sessions[0],state:'CLOSED'}]},[],[]),/oturumu seçin/);
 const c=liveCommand('INCREASE_POSITION','BTCUSDT',{session:'v2-id',quantity:'0.000000000000000001',floor:'3000',ceiling:'3001'},snapshot,[],[]);
 assert.deepEqual(c.scope,{symbol:'ETHUSDT'});assert.equal(c.parameters.quantity,'0.000000000000000001');assert.equal(c.parameters.risk_limits,undefined);
});
test('GTD conversion uses an explicit epoch and never mutates the editor',()=>{
 const draft={...previewBotDraft,options:{tif:'GTD' as const,stp:'' as const,expires:'2030-01-01T12:00',priceMatch:'' as const}};
 const result=draftForServer(draft);assert.equal((result.options as any).expires_ms,Date.parse(draft.options.expires));assert.equal((draft.options as any).expires_ms,undefined);
});
test('execution requires an explicit checkbox and an execution-enabled worker',async()=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);let confirmed=0;
 const review:BotReviewResult={kind:'COMMAND',account_ref:'a'.repeat(64),expires_at:Date.now()/1000+60,review_digest:'b'.repeat(64),payload:{},data:{command_id:'cmd-test',state:'PREPARED',request:{operation:'CLOSE_POSITION',scope:{symbol:'BTCUSDT'},parameters:{session_id:'session'}}},risk_limits:{}};
 const render=(canExecute:boolean)=>root.render(<BotLiveReview review={review} pending={false} canExecute={canExecute} error="Ön kontrol sonucu değişti. Güncel planı yeniden önizleyin." onClose={()=>{}} onConfirm={()=>confirmed++}/>);
 try{await act(async()=>render(true));assert.match(host.querySelector('[role="alert"]')?.textContent??'',/Ön kontrol sonucu değişti/);const submit=()=>[...host.querySelectorAll('button')].find(b=>b.textContent==='Demo hesabında uygula')!;assert.ok(submit().disabled);await act(async()=>(host.querySelector('input[type=checkbox]') as HTMLInputElement).click());assert.equal(confirmed,0);assert.equal(submit().disabled,false);await act(async()=>render(false));assert.ok(submit().disabled);await act(async()=>submit().click());assert.equal(confirmed,0);await act(async()=>render(true));await act(async()=>submit().click());assert.equal(confirmed,1);}finally{await act(async()=>root.unmount());host.remove();}
});
test('expired review explains its disabled button and refresh never confirms',async()=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);let confirmations=0,previews=0;
 const review:BotReviewResult={kind:'COMMAND',account_ref:'a'.repeat(64),expires_at:Date.now()/1000-1,review_digest:'b'.repeat(64),payload:{},data:{command_id:'cmd-test',state:'PREPARED',request:{operation:'CLOSE_POSITION',scope:{symbol:'BTCUSDT'},parameters:{session_id:'session'}}},risk_limits:{}};
 try{
  await act(async()=>root.render(<BotLiveReview review={review} pending={false} canExecute onClose={()=>{}} onConfirm={()=>confirmations++} onRepreview={()=>previews++}/>));
  assert.match(host.querySelector('[role="alert"]')?.textContent??'',/süresi doldu/);
  await act(async()=>(host.querySelector('input[type=checkbox]') as HTMLInputElement).click());
  const expired=[...host.querySelectorAll('button')].find(b=>b.textContent==='Önizlemenin süresi doldu')!;
  assert.ok(expired.disabled);await act(async()=>expired.click());assert.equal(confirmations,0);
  await act(async()=>[...host.querySelectorAll('button')].find(b=>b.textContent==='Güncel ön kontrol oluştur')!.click());
  assert.equal(previews,1);assert.equal(confirmations,0);assert.equal((host.querySelector('input') as HTMLInputElement).checked,false);
 }finally{await act(async()=>root.unmount());host.remove();}
});

test('unpaired live mode shows setup instead of invented balances or execution forms',async()=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);const previous=globalThis.fetch;const calls:string[]=[];
 globalThis.fetch=async(input)=>{calls.push(String(input));return new Response(JSON.stringify({enabled:false,authenticated:false}),{status:200});};
 try{await act(async()=>root.render(<BotConnected draft={previewBotDraft} onDraft={()=>{}} onChart={()=>{}}/>));assert.match(host.textContent!,/AGENTRADER_WEB_TOKEN/);assert.equal(host.querySelector('.bot-ticket'),null);assert.equal(host.querySelector('table'),null);assert.deepEqual(calls,['/api/session']);}finally{await act(async()=>root.unmount());host.remove();globalThis.fetch=previous;}
});

test('an attempted confirmation stays blocked after expiry and does not claim no order was sent',async()=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);let confirmed=0,renewed=0;
 const review:BotReviewResult={kind:'COMMAND',account_ref:'a'.repeat(64),expires_at:Date.now()/1000-1,review_digest:'b'.repeat(64),payload:{},data:{command_id:'cmd-test',state:'PREPARED',request:{operation:'CLOSE_POSITION',scope:{symbol:'BTCUSDT'},parameters:{session_id:'session'}}},risk_limits:{}};
 const confirmation={job_id:'job-existing',action:'CONFIRM',state:'RUNNING',created_at:1,updated_at:1,error_code:null,result:null,automatic_resend:false as const};
 try{
  await act(async()=>root.render(<BotLiveReview review={review} pending={false} canExecute confirmationAttempted confirmation={confirmation} onClose={()=>{}} onConfirm={()=>confirmed++} onRepreview={()=>renewed++}/>));
  assert.match(host.textContent!,/job-existing/);assert.match(host.textContent!,/Sürenin dolması, gönderilen talebi iptal etmez/);
  assert.doesNotMatch(host.textContent!,/onay gönderilmedi/);
  assert.equal([...host.querySelectorAll('button')].some(b=>b.textContent==='Güncel ön kontrol oluştur'),false);
  const submit=[...host.querySelectorAll('button')].find(b=>b.textContent==='Onay talebi gönderildi')!;
  assert.ok(submit.disabled);await act(async()=>submit.click());assert.equal(confirmed,0);assert.equal(renewed,0);
 }finally{await act(async()=>root.unmount());host.remove();}
});

for(const needsReview of [false,true])test('confirmation displays its reason and prevents repost, review='+needsReview,async()=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);const original=globalThis.fetch;const writes:string[]=[];
 const stamp=Date.now()/1000;
 const snapshot={account_ref:'a'.repeat(64),observed_at:stamp,account:{},positions:[],orders:[],algo_orders:[],sessions:[],plans:[],commands:[],risk_limits:{},entry_halted:false};
 const review={kind:'PLAN',account_ref:snapshot.account_ref,expires_at:stamp+60,review_digest:'b'.repeat(64),payload:{draft:previewBotDraft},data:{preflight:{state:'READY',quantity:'0.001'}},risk_limits:{}};
 globalThis.fetch=async(input,init)=>{
  const url=String(input);let data:unknown;
  if(url==='/api/session')data={enabled:true,authenticated:true,session_owner:'terminal-fixture'};
  else if(url==='/api/bot/status')data={enabled:true,worker:'FRESH',execution_enabled:true};
  else if(!init?.body)data={jobs:[]};
  else{const {action}=JSON.parse(String(init.body));writes.push(action);
   const failure=needsReview?{state:'NEEDS_REVIEW',error_code:'BOT_VALIDATION_OR_PREFLIGHT_REJECTED',result:{diagnostic:{category:'PREFLIGHT',reason:'COLLATERAL_INSUFFICIENT'}}}
    :{state:'FAILED',error_code:'PLAN_PREFLIGHT_CHANGED',result:{diagnostic:{category:'CONTROL',code:'PLAN_PREFLIGHT_CHANGED'}}};
   data={job_id:'job-'+String(writes.length).repeat(40),action,created_at:stamp,updated_at:stamp,automatic_resend:false,
    ...action==='CONFIRM'?failure:{state:'SUCCEEDED',error_code:null,result:action==='SNAPSHOT'?snapshot:review}};}
  return new Response(JSON.stringify(data),{status:200});
 };
 const button=(label:string)=>{const b=[...host.querySelectorAll('button')].find(b=>b.textContent===label);assert.ok(b,label);return b;};
 try{
  await act(async()=>root.render(<BotConnected draft={previewBotDraft} onDraft={()=>{}} onChart={()=>{}}/>));
  await act(async()=>button('Yeni işlem').click());await act(async()=>button('Hesapta ön kontrol yap').click());
  await act(async()=>(host.querySelector('dialog input[type=checkbox]') as HTMLInputElement).click());
  await act(async()=>button('Demo hesabında uygula').click());
  const modal=host.querySelector('dialog')!.textContent!;
  assert.match(modal,needsReview?/USDT teminatı/:/Ön kontrol sonucu değişti/);
  assert.match(modal,needsReview?/Yeni emir göndermeyin/:/Başarısız/);
  assert.ok(button('Onay talebi gönderildi').disabled);
  await act(async()=>button('Onay talebi gönderildi').click());
  assert.equal(writes.filter(a=>a==='CONFIRM').length,1);
  if(!needsReview)assert.ok(button('Güncel ön kontrol oluştur'));
 }finally{await act(async()=>root.unmount());host.remove();globalThis.fetch=original;}
});
test('chart trade panel keeps its draft when opening the full terminal and hides account navigation',async()=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);const previous=globalThis.fetch;let opened=0;
 globalThis.fetch=async(input,init)=>new Response(JSON.stringify(String(input)==='/api/session'?{enabled:true,authenticated:true,session_owner:'terminal-fixture'}:String(input)==='/api/bot/status'?{enabled:true,worker:'FRESH',execution_enabled:false}:init?.body?{...snapshotJob,job_id:'job-read',result:{observed_at:Date.now()/1000,account:{},positions:[],orders:[],algo_orders:[],sessions:[],plans:[],commands:[],account_ref:'a'.repeat(64)}}:{jobs:[]}),{status:200});
 const draft={...previewBotDraft,entry:'65432.10'};
 try{await act(async()=>root.render(<BotConnected compact draft={draft} onDraft={()=>{}} onChart={()=>{}} onTerminal={()=>opened++}/>));assert.ok(host.querySelector('.bot-live-nav')?.hasAttribute('hidden'));assert.ok(host.querySelector('.bot-content')?.hasAttribute('hidden'));assert.equal((host.querySelector('input[value="65432.10"]') as HTMLInputElement)?.value,draft.entry);const button=[...host.querySelectorAll('button')].find(b=>b.textContent==='Tam terminal')!;assert.ok(button);await act(async()=>button.click());assert.equal(opened,1);assert.equal((host.querySelector('input[value="65432.10"]') as HTMLInputElement)?.value,draft.entry);assert.ok(host.querySelector('[aria-label="Sözleşme ve referans"]'));assert.ok(host.querySelector('[aria-label="Emir ve korumalar"]'));}finally{await act(async()=>root.unmount());host.remove();globalThis.fetch=previous;}
});
test('connected workflow reads the account, previews and submits only after explicit consent',async()=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);const previous=globalThis.fetch;const writes:any[]=[];
 const snapshot={account_ref:'a'.repeat(64),observed_at:Date.now()/1000,account:{totalWalletBalance:'123.45',availableBalance:'100',totalUnrealizedProfit:'0'},positions:[],orders:[],algo_orders:[],sessions:[],plans:[],commands:[],risk_limits:{},entry_halted:false};
 const review={kind:'PLAN',account_ref:snapshot.account_ref,expires_at:Date.now()/1000+60,review_digest:'b'.repeat(64),payload:{draft:previewBotDraft},data:{preflight:{state:'READY',quantity:'0.001'}},risk_limits:{}};
 globalThis.fetch=async(input,init)=>{const url=String(input);let data:any;
  if(url==='/api/session')data={enabled:true,authenticated:true,session_owner:'terminal-fixture'};else if(url==='/api/bot/status')data={enabled:true,worker:'FRESH',execution_enabled:true};else if(url.startsWith('/api/bot/jobs')&&!init?.body)data={jobs:[]};else if(init?.body){const body=JSON.parse(String(init.body));writes.push(body);data={job_id:'job-'+String(writes.length).repeat(40),action:body.action,state:'SUCCEEDED',created_at:Date.now()/1000,updated_at:Date.now()/1000,error_code:null,result:body.action==='SNAPSHOT'?snapshot:body.action==='PREVIEW_PLAN'?review:{state:'MANAGING'},automatic_resend:false};}else throw Error(url);
  return new Response(JSON.stringify(data),{status:200});};
 const button=(text:string)=>{const b=[...host.querySelectorAll('button')].find(b=>b.textContent===text);assert.ok(b,'missing '+text);return b;};
 try{await act(async()=>root.render(<BotConnected draft={previewBotDraft} onDraft={()=>{}} onChart={()=>{}}/>));assert.deepEqual(writes.map(w=>w.action),['SNAPSHOT']);assert.match(host.textContent!,/123,45/);assert.equal(host.querySelector('.bot-ticket'),null);await act(async()=>button('Yönetim').click());assert.equal(host.querySelector('.bot-ticket'),null);assert.equal(host.querySelectorAll('.bot-command-groups button').length,6);assert.equal(host.querySelector('.bot-command-editor select')?.querySelectorAll('option').length,4);await act(async()=>button('Hesap ayarları').click());assert.equal(host.querySelector('.bot-command-editor select')?.querySelectorAll('option').length,5);await act(async()=>button('Yeni işlem').click());assert.ok(host.querySelector('.bot-live-ticket-only'));assert.ok(host.querySelector('.bot-ticket'));await act(async()=>button('Hesapta ön kontrol yap').click());assert.deepEqual(writes.map(w=>w.action),['SNAPSHOT','PREVIEW_PLAN']);assert.ok(button('Demo hesabında uygula').disabled);await act(async()=>(host.querySelector('dialog input[type=checkbox]') as HTMLInputElement).click());assert.equal(writes.length,2);await act(async()=>button('Demo hesabında uygula').click());assert.equal(writes[2].action,'CONFIRM');assert.equal(writes[2].payload.execute_demo,true);assert.equal(writes[2].payload.review_digest,review.review_digest);assert.equal(writes[2].payload.account_ref,snapshot.account_ref);assert.equal(host.querySelector('dialog'),null);assert.equal(host.querySelector('button[aria-pressed=true]')?.textContent,'Kayıtlar');}finally{await act(async()=>root.unmount());host.remove();globalThis.fetch=previous;}
});


test('lost confirmation response can be looked up without another submission', async () => {
 const host = document.createElement('div');
 document.body.append(host);
 const root = createRoot(host), previous = globalThis.fetch;
 const snapshot = {account_ref:'a'.repeat(64), observed_at:Date.now()/1000, account:{}, positions:[], orders:[], algo_orders:[], sessions:[], plans:[], commands:[], risk_limits:{}, entry_halted:false};
 const review = {kind:'PLAN', account_ref:snapshot.account_ref, expires_at:Date.now()/1000+60, review_digest:'b'.repeat(64), payload:{draft:previewBotDraft}, data:{preflight:{state:'READY'}}, risk_limits:{}};
 let confirmations = 0;
 const lookups: (string | undefined)[] = [];
 globalThis.fetch = async (input, init) => {
   const url = String(input);
   if (url === '/api/session') return Response.json({authenticated:true,session_owner:'terminal-fixture', enabled:true});
   if (url === '/api/bot/status') return Response.json({enabled:true, worker:'FRESH', execution_enabled:true});
   if (url === '/api/bot/reviews/job-preview/confirmation') {
     lookups.push(init?.method);
     const existing = {job_id:'job-existing', action:'CONFIRM', created_at:1, updated_at:2, error_code:null, result:null};
     if (lookups.length === 2) return Response.json({...existing, job_id:'unrelated', state:'SUCCEEDED'});
     return Response.json(lookups.length === 1
       ? {...existing, state:'RUNNING'}
       : {...existing, state:'FAILED', delivery_status:'REJECTED', error_code:'BOT_EXCHANGE_UNAVAILABLE'});
   }
   if (!init?.body) return Response.json({jobs:[]});
   const action = JSON.parse(String(init.body)).action;
   if (action === 'CONFIRM') { confirmations++; throw Error('connection lost'); }
   return Response.json({...snapshotJob, job_id:'job-preview', action, result:action==='SNAPSHOT'?snapshot:review});
 };
 const button = (label:string) => {
   const found = [...host.querySelectorAll('button')].find(node => node.textContent === label);
   assert.ok(found, label);
   return found;
 };
 try {
   await act(async () => root.render(<BotConnected draft={previewBotDraft} onDraft={()=>{}} onChart={()=>{}}/>));
   await act(async () => button('Yeni işlem').click());
   await act(async () => button('Hesapta ön kontrol yap').click());
   await act(async () => host.querySelector<HTMLInputElement>('dialog input[type=checkbox]')!.click());
   await act(async () => button('Demo hesabında uygula').click());
   await act(async () => button('Kayıtlı onayı sorgula').click());
   const outcome = () => host.querySelector('dialog [aria-label="Onay talebinin sonucu"]')!.textContent!;
   assert.match(outcome(), /job-existing/);
   assert.match(outcome(), /İşleniyor/);
   assert.ok(button('Onay talebi gönderildi').disabled);
   assert.deepEqual(lookups, ['GET']);
   await act(async () => button('Kayıtlı onayı sorgula').click());
   assert.match(outcome(), /job-existing/);
   assert.match(outcome(), /İşleniyor/);
   assert.ok(button('Onay talebi gönderildi').disabled);
   await act(async () => button('Kayıtlı onayı sorgula').click());
   assert.match(outcome(), /job-existing/);
   assert.match(outcome(), /Borsa reddetti/);
   assert.doesNotMatch(outcome(), /İşleniyor/);
   assert.ok(button('Onay talebi gönderildi').disabled);
   assert.equal(confirmations, 1);
   assert.deepEqual(lookups, ['GET', 'GET', 'GET']);
 } finally {
   await act(async () => root.unmount());
   globalThis.fetch = previous;
   host.remove();
 }
});

test('an unexpired review remains confirmable after the separate account snapshot ages',async(t)=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);const previous=globalThis.fetch;const writes:string[]=[];
 const stamp=Date.now();
 const snapshot={account_ref:'a'.repeat(64),observed_at:stamp/1000,account:{},positions:[],orders:[],algo_orders:[],sessions:[],plans:[],commands:[],risk_limits:{},entry_halted:false};
 const review={kind:'PLAN',account_ref:snapshot.account_ref,expires_at:stamp/1000+60,review_digest:'b'.repeat(64),payload:{draft:previewBotDraft},data:{preflight:{state:'READY',quantity:'0.001'}},risk_limits:{}};
 globalThis.fetch=async(input,init)=>{
  const url=String(input);let data:unknown;
  if(url==='/api/session')data={enabled:true,authenticated:true,session_owner:'terminal-fixture'};
  else if(url==='/api/bot/status')data={enabled:true,worker:'FRESH',execution_enabled:true};
  else if(!init?.body)data={jobs:[]};
  else{const body=JSON.parse(String(init.body));writes.push(body.action);data={job_id:'job-'+String(writes.length).repeat(40),action:body.action,state:'SUCCEEDED',created_at:stamp/1000,updated_at:stamp/1000,error_code:null,result:body.action==='SNAPSHOT'?snapshot:review,automatic_resend:false};}
  return new Response(JSON.stringify(data),{status:200});
 };
 const button=(label:string)=>{const b=[...host.querySelectorAll('button')].find(b=>b.textContent===label);assert.ok(b);return b;};
 try{
  t.mock.timers.enable({apis:['Date','setInterval'],now:stamp});
  await act(async()=>root.render(<BotConnected draft={previewBotDraft} onDraft={()=>{}} onChart={()=>{}}/>));
  await act(async()=>button('Hesabı yenile').click());await act(async()=>button('Yeni işlem').click());await act(async()=>button('Hesapta ön kontrol yap').click());
  const snapshotsBefore = writes.filter(action => action === 'SNAPSHOT').length;
  await act(async()=>{t.mock.timers.tick(20000);});
  assert.equal(writes.filter(action => action === 'SNAPSHOT').length,snapshotsBefore);
  await act(async()=>(host.querySelector('dialog input[type=checkbox]') as HTMLInputElement).click());
  assert.equal(button('Demo hesabında uygula').disabled,false);
  await act(async()=>{t.mock.timers.tick(41000);});
  assert.equal(button('Önizlemenin süresi doldu').disabled,true);
  assert.equal(writes.includes('CONFIRM'),false);
 }finally{t.mock.timers.reset();await act(async()=>root.unmount());host.remove();globalThis.fetch=previous;}
});

test('account reads once on opening and waits for manual refresh while idle',async(t)=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);const previous=globalThis.fetch;
 const descriptor=Object.getOwnPropertyDescriptor(document,'visibilityState');const actions:string[]=[];let requests=0;
 let cached:unknown=null;
 globalThis.fetch=async(input,init)=>{requests++;const url=String(input);let data:unknown;
  if(url==='/api/session')data={enabled:true,authenticated:true,session_owner:'terminal-fixture'};
  else if(url==='/api/bot/status')data={enabled:true,worker:'FRESH',execution_enabled:false};
  else if(url.startsWith('/api/bot/snapshot'))data={snapshot:cached};
  else if(init?.body){const body=JSON.parse(String(init.body));actions.push(body.action);cached={observed_at:Date.now()/1000,account:{totalWalletBalance:'100'},account_ref:'a'.repeat(64),positions:[],orders:[],algo_orders:[],sessions:[],plans:[],commands:[],risk_limits:{},entry_halted:false};data={...snapshotJob,job_id:'job-auto-'+actions.length,result:cached};}
  else data={jobs:[]};return new Response(JSON.stringify(data),{status:200});};
 const render=(active:boolean)=>root.render(<BotConnected active={active} draft={previewBotDraft} onDraft={()=>{}} onChart={()=>{}}/>);
 try{t.mock.timers.enable({apis:['Date','setInterval'],now:Date.now()});await act(async()=>render(false));assert.equal(requests,0);
  await act(async()=>render(true));assert.deepEqual(actions,['SNAPSHOT']);assert.match(host.textContent!,/100/);
  await act(async()=>{t.mock.timers.tick(60000);});assert.deepEqual(actions,['SNAPSHOT']);
  await act(async()=>[...host.querySelectorAll('button')].find(b=>b.textContent==='Hesabı yenile')!.click());
  assert.deepEqual(actions,['SNAPSHOT','SNAPSHOT']);
  Object.defineProperty(document,'visibilityState',{configurable:true,value:'hidden'});
  await act(async()=>{t.mock.timers.tick(30000);});assert.equal(actions.length,2);
  await act(async()=>render(false));Object.defineProperty(document,'visibilityState',{configurable:true,value:'visible'});
  await act(async()=>{t.mock.timers.tick(30000);});assert.equal(actions.length,2);
  await act(async()=>render(true));
  assert.deepEqual(actions,['SNAPSHOT','SNAPSHOT']);
  assert.match(host.textContent!,/Son kayıt/);
  assert.match(host.textContent!,/100/);
  const section=[...host.querySelectorAll('button')].find(b=>b.textContent==='Yönetim')!;await act(async()=>section.click());assert.equal(new URLSearchParams(window.location.search).get('section'),'Yönetim');assert.equal(new URLSearchParams(window.location.search).get('view'),'bot');
 }finally{await act(async()=>root.unmount());host.remove();globalThis.fetch=previous;t.mock.timers.reset();if(descriptor)Object.defineProperty(document,'visibilityState',descriptor);else Reflect.deleteProperty(document,'visibilityState');}
});

test('a disconnected worker still allows draft editing but cannot save or preview an exchange operation',async()=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);const previous=globalThis.fetch;const actions:string[]=[];
 globalThis.fetch=async(input,init)=>{if(init?.body)actions.push(JSON.parse(String(init.body)).action);return new Response(JSON.stringify(String(input)==='/api/session'?{enabled:true,authenticated:true,session_owner:'terminal-fixture'}:String(input)==='/api/bot/status'?{enabled:true,worker:'NOT_READY',execution_enabled:false}:{jobs:[]}),{status:200});};
 try{await act(async()=>root.render(<BotConnected draft={previewBotDraft} onDraft={()=>{}} onChart={()=>{}}/>));assert.match(host.textContent!,/Hesap bağlantısı kapalı/);await act(async()=>[...host.querySelectorAll('button')].find(b=>b.textContent==='Yeni işlem')!.click());const input=host.querySelector('.bot-ticket input') as HTMLInputElement;assert.ok(input);assert.equal(input.closest('fieldset')?.disabled,false);for(const label of ['Hesapta ön kontrol yap','Plan taslağını kaydet']){const b=[...host.querySelectorAll('button')].find(b=>b.textContent===label)!;assert.ok(b.disabled);}assert.deepEqual(actions,[]);}finally{await act(async()=>root.unmount());host.remove();globalThis.fetch=previous;}
});

test('late account responses for the previous symbol cannot repopulate the new selection',async(t)=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);const original=globalThis.fetch;
 const stamp=Date.now();const symbols:string[]=[];let release:(response:Response)=>void=()=>{};
 const snapshot=(symbol:string,balance:string)=>({symbol,account_ref:'a'.repeat(64),observed_at:Date.now()/1000,account:{totalWalletBalance:balance},positions:[],orders:[],algo_orders:[],sessions:[],plans:[],commands:[],risk_limits:{},entry_halted:false});
 globalThis.fetch=async(input,init)=>{
  const url=String(input);
  if(url==='/api/session')return new Response(JSON.stringify({enabled:true,authenticated:true,session_owner:'terminal-fixture'}));
  if(url==='/api/bot/status')return new Response(JSON.stringify({enabled:true,worker:'FRESH',execution_enabled:false}));
  if(init?.body){const b=JSON.parse(String(init.body));symbols.push(b.payload.symbol);if(symbols.length===1)return new Promise<Response>(r=>{release=r;});return new Response(JSON.stringify({...snapshotJob,job_id:'job-eth',result:snapshot('ETHUSDT','222')}));}
  return new Response(JSON.stringify({jobs:[]}));
 };
 const render=(symbol:string)=>root.render(<BotConnected draft={{...previewBotDraft,symbol}} onDraft={()=>{}} onChart={()=>{}}/>);
 try{
  t.mock.timers.enable({apis:['Date','setInterval'],now:stamp});
  await act(async()=>render('BTCUSDT'));assert.deepEqual(symbols,['BTCUSDT']);
  await act(async()=>render('ETHUSDT'));
  await act(async()=>release(new Response(JSON.stringify({...snapshotJob,job_id:'job-btc',result:snapshot('BTCUSDT','111')}))));
  assert.doesNotMatch(host.querySelector('.bot-metrics')!.textContent!,/111/);
  await act(async()=>{t.mock.timers.tick(5000);});
  assert.deepEqual(symbols,['BTCUSDT','ETHUSDT']);assert.match(host.querySelector('.bot-metrics')!.textContent!,/222/);
 }finally{await act(async()=>root.unmount());globalThis.fetch=original;t.mock.timers.reset();host.remove();}
});

test('a paused session remains visible while creating a new plan even with a fresh worker',async()=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);const original=globalThis.fetch;const actions:string[]=[];
 const snapshot={account_ref:'a'.repeat(64),observed_at:Date.now()/1000,account:{},positions:[],orders:[],algo_orders:[],sessions:[{session_id:'session-paused',symbol:'BTCUSDT',engine:'v2',state:'PROTECTED',monitor_paused:true,plan_ref:{plan_id:'plan',version:1,digest:'d'},plan:{plan_id:'plan',version:1,symbol:'BTCUSDT',direction:'LONG'}}],plans:[],commands:[],risk_limits:{},entry_halted:false};
 globalThis.fetch=async(input,init)=>{
  const url=String(input);let data:unknown;
  if(url==='/api/session')data={enabled:true,authenticated:true,session_owner:'terminal-fixture'};
  else if(url==='/api/bot/status')data={enabled:true,worker:'FRESH',execution_enabled:false,monitors:[{session_id:'session-paused',symbol:'BTCUSDT',monitor_paused:true,monitor:{health:'STALE'}}]};
  else if(url.startsWith('/api/bot/snapshot'))data={snapshot};
  else if(init?.body){const b=JSON.parse(String(init.body));actions.push(b.action);data={...snapshotJob,job_id:'job-read',result:snapshot};}
  else data={jobs:[]};return new Response(JSON.stringify(data));
 };
 try{
  await act(async()=>root.render(<BotConnected draft={previewBotDraft} onDraft={()=>{}} onChart={()=>{}}/>));
  await act(async()=>[...host.querySelectorAll('button')].find(b=>b.textContent==='Yeni işlem')!.click());
  assert.match(host.textContent!,/Otomatik takip duraklatılmış/);
  await act(async()=>[...host.querySelectorAll('button')].find(b=>b.textContent==='Oturumu incele')!.click());
  assert.equal(new URLSearchParams(window.location.search).get('section'),'Hesap');
  assert.deepEqual(actions,[]);
 }finally{await act(async()=>root.unmount());globalThis.fetch=original;host.remove();}
});


test('account view distinguishes an observed dust leg from an unresolved order',async()=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);const original=globalThis.fetch;
 window.history.replaceState({},'', '/?view=bot&section=Hesap');
 const lot={min_qty:'0.0005',max_qty:'1',step_size:'0.0001'};
 const close_status=[
  {position_side:'LONG',direction:'LONG',broker_verified:{position_amount:'0.0002',market_lot:lot,
   protections:[{type:'STOP_MARKET',state:'NEW',broker_algo_id:42}]},
   local_protections:[{client_algo_id:'unsent-protection',type:'TAKE_PROFIT_MARKET',intent_state:'REJECTED',delivery_status:'NOT_SENT'},
     {client_algo_id:'conflicting-trail',type:'TRAILING_STOP_MARKET',intent_state:'UNKNOWN',delivery_status:'UNKNOWN',
      observed_broker_record:{algo_id:45,state:'NEW'},evidence_status:'UNVERIFIED'}],
   effective_lot:lot,next_quantity:'0',blocker:'BELOW_MARKET_MINIMUM',
   lot_blocker:'BELOW_MARKET_MINIMUM',pending_orders:[],reservation_state:'COMMITTED'},
  {position_side:'SHORT',direction:null,broker_verified:null,effective_lot:null,next_quantity:'0',
   blocker:'CLOSE_ORDER_UNRESOLVED',lot_blocker:null,
   pending_orders:[{client_order_id:'known-close',intent_state:'UNKNOWN',broker_status:null}],reservation_state:'COMMITTED'},
 ];
 const snapshot={account_ref:'a'.repeat(64),observed_at:Date.now()/1000,account:{},positions:[],orders:[],algo_orders:[],
  sessions:[{session_id:'s',symbol:'BTCUSDT',engine:'neutral-v2',state:'PROTECTED',plan_ref:{plan_id:'p',version:1,digest:'d'},
   plan:{plan_id:'p',version:1,symbol:'BTCUSDT',direction:'NEUTRAL'},
   runtime_health:{state:'NEUTRAL_CLOSE_REQUIRED',observed_at:Date.now()/1000,close_status,net_position_amount:'0.0002'}}],
  plans:[],commands:[],risk_limits:{},entry_halted:false};
 const actions:string[]=[];
 globalThis.fetch=async(input,init)=>{
  const url=String(input);let data:unknown;
  if(url==='/api/session')data={enabled:true,authenticated:true,session_owner:'terminal-fixture'};
  else if(url==='/api/bot/status')data={enabled:true,worker:'FRESH',execution_enabled:false};
  else if(init?.body){actions.push(JSON.parse(String(init.body)).action);data={...snapshotJob,job_id:'job',result:snapshot};}
  else data={jobs:[]};
  return new Response(JSON.stringify(data));
 };
 try{
  await act(async()=>root.render(<BotConnected draft={previewBotDraft} onDraft={()=>{}} onChart={()=>{}}/>));
  assert.match(host.textContent!,/Doğrulanan miktar 0.0002.*BELOW_MARKET_MINIMUM.*STOP_MARKET NEW/);
  assert.match(host.textContent!,/Borsa durumu doğrulanamadı.*known-close.*Yerel UNKNOWN/);
  assert.match(host.textContent!,/Doğrulanan borsa korumaları STOP_MARKET NEW.*Yerel koruma TAKE_PROFIT_MARKET · REJECTED · Teslim NOT_SENT/);
  assert.match(host.textContent!,/Kimlik conflicting-trail.*Doğrulanamayan borsa gözlemi 45 \/ NEW/);
  assert.doesNotMatch(host.textContent!,/Doğrulanan borsa korumaları[^·]*TRAILING_STOP_MARKET/);
  assert.deepEqual(actions,['SNAPSHOT']);
 }finally{await act(async()=>root.unmount());globalThis.fetch=original;host.remove();}
});

test('archived closing protection is displayed as an earlier observation',async()=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);const original=globalThis.fetch;
 window.history.replaceState({},'', '/?view=bot&section=Hesap');
 const stamp=Date.now()/1000;
 const leg={position_side:'LONG',direction:'LONG',broker_verified:{position_amount:'0.002',market_lot:null,
  protections:[{type:'STOP_MARKET',state:'NEW',broker_algo_id:42}]},
  effective_lot:null,next_quantity:'0',reservation_state:'COMMITTED',pending_orders:[]};
 const snapshot={account_ref:'a'.repeat(64),observed_at:stamp,account:{},positions:[],orders:[],algo_orders:[],commands:[],plans:[],risk_limits:{},entry_halted:false,
  sessions:[{session_id:'archived',symbol:'BTCUSDT',engine:'neutral-v2',state:'PROTECTED',
   plan_ref:{plan_id:'p',version:1,digest:'d'},plan:{plan_id:'p',version:1,symbol:'BTCUSDT',direction:'NEUTRAL'},
   runtime_health:{state:'NEUTRAL_CLOSE_REQUIRED',observed_at:stamp-90,close_status:[leg],net_position_amount:'0.002'}}]};
 globalThis.fetch=async(input,init)=>{
  const url=String(input);let data:unknown;
  if(url==='/api/session')data={enabled:true,authenticated:true,session_owner:'terminal-fixture'};
  else if(url==='/api/bot/status')data={enabled:true,worker:'FRESH',execution_enabled:false};
  else if(init?.body)data={...snapshotJob,job_id:'snapshot-archived',result:snapshot};
  else data={jobs:[]};
  return new Response(JSON.stringify(data));
 };
 try{
  await act(async()=>root.render(<BotConnected draft={previewBotDraft} onDraft={()=>{}} onChart={()=>{}}/>));
  assert.match(host.textContent!,/Önceki gözlemdeki net miktar 0\.002.*Önceki gözlemdeki miktar 0\.002.*Önceki koruma kaydı STOP_MARKET NEW/);
  assert.doesNotMatch(host.textContent!,/Doğrulanan borsa korumaları/);
 }finally{await act(async()=>root.unmount());globalThis.fetch=original;host.remove();}
});

test('stale monitor progress is visible and command details load without reconciliation',async()=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);const original=globalThis.fetch;const actions:string[]=[];
 window.history.replaceState({},'', '/?view=bot&section=Kayıtlar');
 const command={command_id:'cmd-detail',state:'APPLIED',result_loaded:false,request:{operation:'PUBLIC_QUERY',scope:{market_wide:true},parameters:{}}};
 const snapshot={account_ref:'a'.repeat(64),observed_at:Date.now()/1000,account:{},positions:[],orders:[],algo_orders:[],sessions:[{session_id:'s',symbol:'BTCUSDT',engine:'v2',state:'PROTECTED',monitor_paused:false,runtime_health:{state:'MANAGING',observed_at:Date.now()/1000-60},plan_ref:{plan_id:'p',version:1,digest:'d'},plan:{plan_id:'p',version:1,symbol:'BTCUSDT',direction:'LONG'}}],plans:[],commands:[command],risk_limits:{},entry_halted:false};
 globalThis.fetch=async(input,init)=>{
  const url=String(input);let data:unknown;
  if(url==='/api/session')data={enabled:true,authenticated:true,session_owner:'terminal-fixture'};
  else if(url==='/api/bot/status')data={enabled:true,worker:'FRESH',execution_enabled:false,monitors:[{session_id:'s',symbol:'BTCUSDT',monitor_paused:false,monitor:{health:'STALE',last_success_at:Date.now()/1000-95}}],progress:{phase:'MONITORING',updated_at:Date.now()/1000-40}};
  else if(init?.body){const body=JSON.parse(String(init.body));actions.push(body.action);data={...snapshotJob,job_id:'job-detail',action:body.action,result:body.action==='COMMAND_DETAIL'?{...command,result_loaded:true,result:{proof:'loaded-locally'}}:snapshot};}
  else data={jobs:[]};return new Response(JSON.stringify(data));
 };
 try{
  await act(async()=>root.render(<BotConnected draft={previewBotDraft} onDraft={()=>{}} onChart={()=>{}}/>));
  assert.match(host.textContent!,/Son izleme turu güncel veya başarılı değil/);assert.match(host.textContent!,/Worker bağlantısı canlı/);
  await act(async()=>[...host.querySelectorAll('button')].find(b=>b.textContent==='Kayıtlı ayrıntıyı yükle')!.click());
  assert.match(host.textContent!,/loaded-locally/);assert.deepEqual(actions,['SNAPSHOT','COMMAND_DETAIL']);
 }finally{await act(async()=>root.unmount());globalThis.fetch=original;host.remove();}
});

test('plan approval shows entry authority expiry separately from confirmation expiry',async()=>{
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);
 const review:BotReviewResult={kind:'PLAN',account_ref:'a'.repeat(64),expires_at:Date.now()/1000+60,review_digest:'b'.repeat(64),payload:{draft:previewBotDraft},data:{plan:{expires_at:new Date(Date.now()+300000).toISOString()},preflight:{state:'READY',quantity:'0.001'}},risk_limits:{}};
 try{await act(async()=>root.render(<BotLiveReview review={review} pending={false} canExecute={true} onClose={()=>{}} onConfirm={()=>{}}/>));assert.match(host.textContent!,/yeni giriş yetkisi en geç/);assert.match(host.textContent!,/Onay penceresi ayrı sürelidir/);}finally{await act(async()=>root.unmount());host.remove();}
});
