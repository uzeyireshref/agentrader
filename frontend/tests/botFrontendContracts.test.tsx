import {test} from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {act} from 'react';
import BotConnected from '../src/trading/BotConnected';
import BotPlanForm from '../src/trading/BotPlanForm';
import {previewBotDraft} from '../src/trading/orderDraft';
import {workerCanExecute} from '../src/trading/botConnection';
import {parseBotSnapshot, parseCachedBotSnapshot} from '../src/trading/botSnapshot';
import type {BotJob, BotStatus} from '../src/trading/botApi';

const healthy: BotStatus = {
  enabled: true, worker: 'FRESH', execution_enabled: true, protection_enabled: true,
  readiness: {state:'READY', reasons:[], live:true, progressing:true}, error_code:null,
  product:'USD-M', environment:'demo',
};
const proofFault: BotStatus = {...healthy, execution_enabled:false,
  error_code:'WORKER_READINESS_STORAGE_UNAVAILABLE',
  readiness:{...healthy.readiness!, state:'NOT_READY', reasons:['WORKER_READINESS_STORAGE_UNAVAILABLE']},
};
const readOnly: BotStatus = {...healthy, execution_enabled:false, protection_enabled:false,
  readiness:{...healthy.readiness!, state:'NOT_READY', reasons:['READ_ONLY']},
};
const snapshot = () => ({
  account_ref:'synthetic', observed_at: Date.now()/1000, account:{availableBalance:'0'},
  positions:[], orders:[], algo_orders:[], plans:[], commands:[], entry_halted:false, risk_limits:{},
  sessions:[{session_id:'fixture', symbol:'BTCUSDT', engine:'v2', state:'MANAGING',
    plan:{plan_id:'fixture-plan',version:1,symbol:'BTCUSDT',direction:'LONG',execution:{strategy:'SINGLE'}}, monitor_paused:false}],
});
const job = (job_id: string, state: string, fields: Partial<BotJob> = {}): BotJob => ({
  job_id, state, action:'CONFIRM', created_at:1, updated_at:2, result:null,
  error_code:null, automatic_resend:false, ...fields,
});
const review = () => job('review','SUCCEEDED',{action:'PREVIEW_CONTROL',result:{
  kind:'CONTROL', account_ref:'synthetic-owner', expires_at:Date.now()/1000+60,
  review_digest:'test-digest', risk_limits:{}, payload:{kind:'HALT_ENTRY',close_position:false},
  data:{symbol:'BTCUSDT',session_id:'fixture',engine:'v2',state:'MANAGING'},
}});

async function mount(section:string, fetcher?: typeof fetch) {
  const dom = new JSDOM('<html><body><div id="root"></div></body></html>',{url:'http://localhost/?view=bot&section='+encodeURIComponent(section),pretendToBeVisual:true});
  Object.assign(globalThis,{window:dom.window,document:dom.window.document,
    HTMLElement:dom.window.HTMLElement, HTMLDialogElement:dom.window.HTMLDialogElement,
    HTMLDetailsElement:dom.window.HTMLDetailsElement, IS_REACT_ACT_ENVIRONMENT:true,
    requestAnimationFrame:dom.window.requestAnimationFrame.bind(dom.window)});
  Object.assign(dom.window.HTMLDialogElement.prototype,{
    showModal(this:HTMLDialogElement){this.open=true;this.querySelector('button')?.focus();},
    close(this:HTMLDialogElement){this.open=false;},
  });
  const {createRoot}=await import('react-dom/client');
  const host=document.getElementById('root')!;
  const root=createRoot(host);
  const original=globalThis.fetch;
  if(fetcher)globalThis.fetch=fetcher;
  return {host,root,dom,cleanup:async()=>{await act(async()=>root.unmount());globalThis.fetch=original;dom.window.close();}};
}
const terminal = <BotConnected draft={previewBotDraft} onDraft={()=>{}} onChart={()=>{}}/>;
function button(host:ParentNode,label:string) {
  const value = [...host.querySelectorAll('button')].find(b => b.textContent?.trim() === label);
  assert.ok(value, label);
  return value;
}
const disabled = (b:HTMLButtonElement) => b.matches(':disabled');

test('account history keeps signed amounts separate and clears unverified results',async()=>{
  let variant = 'complete';
  const calls:string[] = [];
  const ctx = await mount('Geçmiş',async (url,init)=>{
    if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if(url==='/api/bot/status')return Response.json(readOnly);
    if(String(url).startsWith('/api/bot/snapshot'))return Response.json({snapshot:snapshot()});
    if(init?.method!=='POST')return Response.json({jobs:[]});
    const {action,payload}=JSON.parse(String(init.body));
    calls.push(action);
    const {start_ms,end_ms}=payload.parameters;
    assert.equal(payload.operation,'QUERY_HISTORY');
    assert.deepEqual(payload.scope,{account_wide:true});
    assert.equal(end_ms-start_ms+1,7*86400000);
    const records=variant==='empty'?[]:[
      ['REALIZED_PNL','0.30','USDT'],['COMMISSION','-.1','USDT'],['FUNDING_FEE','-0.01','USDT'],
      ['TRANSFER','800','USDT'],['COMMISSION',variant==='invalid'?'NaN':'-0.007','BNB'],
    ].map(([incomeType,income,asset],i)=>({incomeType,income,asset,time:end_ms-i,tranId:i+1}));
    return Response.json(job('history','SUCCEEDED',{action,result:{
      state:variant==='failed'?'READ_FAILED':'APPLIED',
      request:{...payload,account_ref:variant==='other'?'other':'synthetic',product:'USD-M',environment:'demo'},
      result:{kind:'INCOME',namespace:'INCOME',requested_start_ms:start_ms,requested_end_ms:variant==='range'?end_ms-1:end_ms,
        complete:true,pagination_complete:variant!=='partial',stable_reads:variant!=='unstable',
        records,record_count:records.length},
    }}));
  });
  try {
    await act(async()=>ctx.root.render(terminal));
    assert.deepEqual(calls,[]);
    for(variant of ['complete','partial','unstable','invalid','other','range','failed','empty']){
      await act(async()=>button(ctx.host,'Geçmişi getir').click());
      const body=ctx.host.textContent!;
      if(variant==='complete'){
        assert.match(body,/Net sonuç · 0\.19 USDT/);
        assert.match(body,/Net sonuç · -0\.007 BNB/);
        assert.doesNotMatch(body,/800 USDT/);
      }else{
        assert.doesNotMatch(body,/Net sonuç ·/);
        assert.match(body,variant==='empty'?/hareketi yok/:/Geçmiş doğrulanamadı/);
      }
    }
    assert.deepEqual(calls,Array(8).fill('READ_COMMAND'));
  } finally {await ctx.cleanup();}
});

test('contextual management and feedback links preserve read-only navigation',async()=>{
  const posts:string[]=[];
  const ctx=await mount('Geri bildirim',async (url,init)=>{
    if(init?.method==='POST')posts.push(String(url));
    if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if(url==='/api/bot/status')return Response.json(readOnly);
    if(String(url).startsWith('/api/bot/snapshot'))return Response.json({snapshot:snapshot()});
    return Response.json({jobs:[]});
  });
  try {
    await act(async()=>ctx.root.render(terminal));
    const click=async(label:string)=>act(async()=>button(ctx.host,label).click());
    assert.ok(ctx.host.querySelector('textarea'));
    await click('Hesap');
    assert.match(ctx.host.textContent!,/BTCUSDT/);
    await click('Pozisyon ve hesap ayarları');
    await click('Hesap ayarları');
    assert.equal(ctx.host.querySelectorAll('.bot-command-groups button').length,3);
    await click('Emirler');
    await click('Zamanlayıcı ve toplu emirler');
    assert.equal(ctx.host.querySelectorAll('.bot-command-groups button').length,2);
    await click('Toplu işlemler');
    await click('Yönetim');
    assert.equal(ctx.host.querySelectorAll('.bot-command-groups button').length,6);
    await click('Kayıtlar');
    await click('Geri bildirim');
    assert.ok(ctx.host.querySelector('textarea'));
    assert.deepEqual(posts,[]);
  } finally {await ctx.cleanup();}
});

for (const variant of ['grid','neutral','stale','paused','wrong-owner','inconsistent','missing-fee']) {
 test('grid account view · '+variant,async()=>{
  const neutral=variant==='neutral';
  const ctx=await mount('Hesap',async url=>{
   if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
   if(url==='/api/bot/status')return Response.json(readOnly);
   if(!String(url).startsWith('/api/bot/snapshot'))return Response.json({jobs:[]});
   const base=snapshot(),s=base.sessions[0],observed=base.observed_at-(variant==='stale'?35:0);
   const legs=(neutral?['LONG','SHORT']:['LONG']).map(side=>({side,cells:neutral?2:4,quantity:'0.0009'}));
   const grid={legs,lower:'73000',upper:'78000',notional_ceiling:'288.00',fee_reserve:'0.5760',
    gross:'0.30',commission:variant==='missing-fee'?null:'0.03',net:variant==='missing-fee'?null:variant==='inconsistent'?'0.29':'0.27',
    pending:4,filled_exits:1};
   const health={session_id:variant==='wrong-owner'?'other':s.session_id,state:neutral?'NEUTRAL_RUNNING':'GRID_RUNNING',
    observed_at:observed,last_success_at:observed,grid,grid_position:'0.0009',grid_positions:{LONG:'0',SHORT:'-0.0009'}};
   return Response.json({snapshot:{...base,sessions:[{...s,engine:neutral?'neutral-v2':'grid-v2',runtime_health:health,
    plan:{...s.plan,direction:neutral?'NEUTRAL':'LONG',execution:{strategy:neutral?'NEUTRAL_GRID':'GRID'}},monitor_paused:variant==='paused'}]}});
  });
  try {
   await act(async()=>ctx.root.render(terminal));
   const monitor=ctx.host.querySelector('.grid-monitor');
   if(!['grid','neutral','missing-fee'].includes(variant)){
    assert.equal(monitor,null);
    assert.match(ctx.host.textContent!,/Güncel grid sonuçları doğrulanamadı/);
    return;
   }
   assert.match(monitor!.textContent!,neutral?/SHORT · 2 hücre/:/LONG · 4 hücre/);
   assert.match(monitor!.textContent!,/Bekleyen emir4Tam dolan çıkış1/);
   assert.equal(monitor!.querySelector('strong')!.textContent,variant==='missing-fee'?'—':'0,27');
  } finally {await ctx.cleanup();}
 });
}

test('proof-only failure keeps terminal read and protective preview, fails closed for increase and recovers', async () => {
  let status = proofFault;
  const posts:string[]=[];
  const ctx=await mount('Yönetim',async (url,init) => {
    if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if(url==='/api/bot/status')return Response.json(status);
    if(String(url).startsWith('/api/bot/snapshot'))return Response.json({snapshot:snapshot()});
    if(init?.body){
      const data=JSON.parse(String(init.body));
      posts.push(data.action);
      assert.equal(data.action,'SNAPSHOT');
      return Response.json(job('read','SUCCEEDED',{action:'SNAPSHOT',result:snapshot()}),{status:202});
    }
    return Response.json({jobs:[]});
  });
  try {
    await act(async()=>ctx.root.render(terminal));
    assert.equal(disabled(button(ctx.host,'Hesabı yenile')),false);
    assert.equal(disabled(button(ctx.host,'Hesapta ön kontrol yap')),false);
    await act(async()=>button(ctx.host,'Hesabı yenile').click());
    assert.deepEqual(posts,['SNAPSHOT']);
    const op = ctx.host.querySelector('select')!;
    assert.equal(op.value,'REDUCE_POSITION');
    await act(async()=>{op.value='INCREASE_POSITION';op.dispatchEvent(new ctx.dom.window.Event('change',{bubbles:true}));});
    assert.equal(disabled(button(ctx.host,'Hesapta ön kontrol yap')),true);
    await act(async()=>button(ctx.host,'Kayıtlar').click());
    const poll=async()=>{await act(async()=>document.dispatchEvent(new ctx.dom.window.Event('visibilitychange')));};
    status=healthy;
    await poll();
    await act(async()=>button(ctx.host,'Yönetim').click());
    assert.equal(disabled(button(ctx.host,'Hesapta ön kontrol yap')),false);
    status={...healthy,worker:'NOT_READY'};
    await poll();
    assert.equal(disabled(button(ctx.host,'Hesabı yenile')),true);
    assert.equal(workerCanExecute({...proofFault,protection_enabled:undefined},true),false);
    assert.equal(workerCanExecute({...healthy,readiness:{...healthy.readiness!,reasons:['ENTRY_HALTED']}}),false);
  } finally {await ctx.cleanup();}
});

test('terminal job list and details distinguish broker delivery without a fresh submission', async () => {
  const codes=['UNKNOWN','NOT_SENT','REJECTED','FUTURE_CODE'];
  const rows=codes.map(code=>job(code,'FAILED',{delivery_status:code,result_loaded:false,error_code:'BOT_EXCHANGE_UNAVAILABLE'}));
  const ctx=await mount('Kayıtlar',async (url, init)=>{
    assert.equal(init?.body,undefined);
    if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if(url==='/api/bot/status')return Response.json(readOnly);
    if(String(url).startsWith('/api/bot/snapshot'))return Response.json({snapshot:{...snapshot(),commands:[
      {command_id:'cmd-unknown',operation:'REDUCE_POSITION',state:'UNKNOWN'},
      {command_id:'cmd-missed',operation:'REDUCE_POSITION',state:'NOT_SENT'},
    ]}});
    if(String(url).includes('/api/bot/jobs/')){
      const code=String(url).split('/').at(-1)!;
      return Response.json(job(code,'FAILED',{error_code:'BOT_EXCHANGE_UNAVAILABLE',
        result:{diagnostic:{category:'EXCHANGE',delivery_status:code}}}));
    }
    return Response.json({jobs:[...rows,job('pending','PENDING'),job('review-needed','NEEDS_REVIEW'),job('success','SUCCEEDED'),
      job('budget-expired','SUCCEEDED',{result_state:'NOT_SENT'}),
      job('uncertain-close','SUCCEEDED',{result_state:'UNKNOWN',close_phase:'FULL_FILL'})]});
  });
  try {
    await act(async()=>ctx.root.render(terminal));
    const labels=()=>[...ctx.host.querySelectorAll('.bot-job-state')].map(node=>node.textContent);
    const expected=['Sonuç belirsiz · inceleme gerekiyor','Gönderilmedi','Borsa reddetti',
      'Borsa teslimatı doğrulanamadı','Sırada','İnceleme gerekiyor','Talep işlendi','Gönderilmedi',
      'Emir tamamen gerçekleşti. Oturum ve rezerv durumu henüz doğrulanmadı. Tekrar emir göndermeyin.'];
    assert.match(ctx.host.textContent!, /Listede inceleme bekleyen 1 talep var. Son kayıt/);
    assert.doesNotMatch(ctx.host.textContent!, /mevcut işin ve oturumun/);
    assert.deepEqual(labels(),expected);
    assert.match(ctx.host.textContent!,/REDUCE_POSITION · Sonuç belirsiz/);
    assert.match(ctx.host.textContent!,/REDUCE_POSITION · Gönderilmedi/);
    await act(async()=>ctx.host.querySelector('summary')!.click());
    assert.deepEqual(labels(),expected);
  } finally {await ctx.cleanup();}
});

test('only the current close for the original confirmation supersedes the first reply', async () => {
  for (const state of ['UNKNOWN', 'APPLIED', 'unrelated', 'stale', 'staleApplied']) {
    const ctx = await mount('Kayıtlar', async (url, init) => {
      assert.equal(init?.body, undefined);
      if (url === '/api/session') return Response.json({authenticated:true, session_owner:'terminal-fixture', enabled:true});
      if (url === '/api/bot/status') return Response.json(readOnly);
      if (String(url).startsWith('/api/bot/snapshot')) {
        const close = {
          command_id:'original', confirmation_id:state === 'unrelated' ? 'other' : 'mine',
          operation:'CLOSE_POSITION', request:{operation:'CLOSE_POSITION', parameters:{session_id:'fixture'}},
          state:state === 'stale' ? 'PREPARED' : state === 'UNKNOWN' ? state : 'APPLIED',
          close_phase:state === 'stale' ? null : 'FULL_FILL',
          source_plan_state:state === 'APPLIED' || state === 'staleApplied' ? 'CLOSED' : 'MANAGING',
        };
        return Response.json({snapshot:{...snapshot(), observed_at:state.startsWith('stale') ? 1 : Date.now()/1000, commands:[close]}});
      }
      return Response.json({jobs:[job('mine','SUCCEEDED',{result_state:'UNKNOWN',close_phase:'FULL_FILL'})]});
    });
    try {
      await act(async () => ctx.root.render(terminal));
      const content = ctx.host.textContent!;
      assert.doesNotMatch(content, /Sonuç belirsiz/, state);
      if (state === 'APPLIED') {
        assert.match(content, /Güncel kapanış sonucu · Uygulandı/);
        assert.doesNotMatch(content, /henüz doğrulanmadı/);
      } else {
        assert.match(content, /henüz doğrulanmadı/, state);
      }
      if (state === 'unrelated' || state.startsWith('stale')) assert.doesNotMatch(content, /Güncel kapanış sonucu/, state);
    } finally {
      await ctx.cleanup();
    }
  }
});

test('terminal preserves independent reads and recovers invalid successful job summaries', async () => {
  let response:unknown={unexpected:[]};
  const ctx=await mount('Kayıtlar',async (url,init)=>{
    if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if(url==='/api/bot/status')return Response.json(healthy);
    if(String(url).startsWith('/api/bot/snapshot'))return Response.json({snapshot:snapshot()});
    if(init?.body)return Response.json(job('snapshot','SUCCEEDED',{action:'SNAPSHOT',result:snapshot()}));
    return Response.json(response);
  });
  const poll=async()=>{await act(async()=>document.dispatchEvent(new ctx.dom.window.Event('visibilitychange')));};
  try {
    await act(async()=>ctx.root.render(terminal));
    assert.match(ctx.host.textContent!,/İş kayıtları doğrulanamadı/);
    assert.doesNotMatch(ctx.host.textContent!,/henüz işlem kaydı yok/);
    assert.equal(disabled(button(ctx.host,'Hesabı yenile')),false);
    response={jobs:[job('tracked','PENDING')]};
    await poll();
    assert.match(ctx.host.textContent!,/Sırada/);
    response={jobs:[null]};
    await poll();
    assert.match(ctx.host.textContent!,/önceki okumaya ait/);
    assert.match(ctx.host.textContent!,/Sırada/);
    response={jobs:[]};
    await poll();
    assert.match(ctx.host.textContent!,/henüz işlem kaydı yok/);
    assert.doesNotMatch(ctx.host.textContent!,/İş kayıtları doğrulanamadı/);
  } finally {await ctx.cleanup();}
});

test('late terminal review loses authority after logout and reauthentication', async () => {
  let authed=true, owner='previous', aborted:AbortSignal|null|undefined;
  let release:((r:Response)=>void)|undefined;
  const ctx=await mount('Hesap',async (url,init)=>{
    if(url==='/api/session')return Response.json({authenticated:authed,enabled:true,session_owner:authed?owner:undefined});
    if(url==='/api/bot/status')return Response.json(readOnly);
    if(String(url).startsWith('/api/bot/snapshot'))return Response.json({snapshot:snapshot()});
    if(init?.body){
      assert.equal(JSON.parse(String(init.body)).action,'PREVIEW_CONTROL');
      aborted=init.signal;
      return new Promise(resolve=>{release=resolve;});
    }
    return Response.json({jobs:[]});
  });
  const poll=async()=>{await act(async()=>document.dispatchEvent(new ctx.dom.window.Event('visibilitychange')));};
  try {
    await act(async()=>ctx.root.render(terminal));
    await act(async()=>button(ctx.host,'Yeni girişleri durdur').click());
    assert.ok(release);
    authed=false;
    await poll();
    assert.ok(aborted?.aborted);
    assert.match(ctx.host.textContent!,/Yerel oturum kapalı/);
    authed=true;
    owner='new';
    await poll();
    await act(async()=>release!(Response.json(review(),{status:202})));
    assert.equal(ctx.host.querySelector('dialog'),null);
    assert.doesNotMatch(ctx.host.textContent!,/synthetic-ow/);
  } finally {await ctx.cleanup();}
});

test('asynchronous terminal review Escape restores the initiating key control', async () => {
  const ctx=await mount('Hesap',async (url,init)=>{
    if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if(url==='/api/bot/status')return Response.json(readOnly);
    if(String(url).startsWith('/api/bot/snapshot'))return Response.json({snapshot:snapshot()});
    if(init?.body) {
      assert.equal(JSON.parse(String(init.body)).action,'PREVIEW_CONTROL');
      button(ctx.host,'Yeni girişleri durdur').blur();
      return Response.json(review(),{status:202});
    }
    return Response.json({jobs:[]});
  });
  try {
    await act(async()=>ctx.root.render(terminal));
    const opener=button(ctx.host,'Yeni girişleri durdur');
    opener.focus();
    await act(async()=>opener.click());
    const dialog=ctx.host.querySelector('dialog')!;
    assert.equal(dialog.open,true);
    await act(async()=>dialog.dispatchEvent(new ctx.dom.window.Event('cancel',{cancelable:true})));
    assert.equal(ctx.host.querySelector('dialog'),null);
    assert.equal(document.activeElement,opener);
  } finally {await ctx.cleanup();}
});

test('SINGLE explains stopless peer restrictions and post-only distance before consent', async () => {
  const ctx=await mount('Yeni işlem');
  const show=(gtx:boolean)=>ctx.root.render(<BotPlanForm
    draft={{...previewBotDraft,kind:'SINGLE',orderType:'LIMIT',stopEnabled:!gtx,
      options:{tif:gtx?'GTX':'GTC',stp:'',expires:''}}}
    onDraft={()=>{}} onPreview={()=>{}}/>);
  try {
    await act(async()=>show(true));
    assert.match(ctx.host.textContent??'',/açık pozisyonun riski doğrulanır/);
    assert.match(ctx.host.textContent??'',/GTX yalnız deftere yazılır/);
    await act(async()=>show(false));
    assert.doesNotMatch(ctx.host.textContent??'',/açık pozisyonun riski doğrulanır|GTX yalnız deftere yazılır/);
    assert.match(ctx.host.textContent??'',/Emir hemen eşleşebilir.*sapma sınırına takılmaz/);
  } finally {await ctx.cleanup();}
});

test('SINGLE order form uses exact broker origin, bounds and an explicit mark copy', async () => {
  const ctx=await mount('Yeni işlem');
  let previews=0, changed:string|undefined;
  const floor={minPrice:'0.000000000000000001',maxPrice:'0.000000000000000021',tickSize:'0.000000000000000002'};
  const render=(entry:string, filter= floor)=>ctx.root.render(<BotPlanForm priceFilter={filter}
    marketPrice="0.000000000000000006" draft={{...previewBotDraft,entry,stop:'0.000000000000000003',target:'0.000000000000000019'}}
    onDraft={value=>{changed=value.entry;}} onPreview={()=>{previews++;}}/>);
  const preview=async()=>{await act(async()=>button(ctx.host,'Hesapta ön kontrol yap').click());};
  try {
    await act(async()=>render('0.000000000000000006'));
    await preview();
    assert.equal(previews,0);
    assert.equal(ctx.host.querySelector('input[name=entry]')?.getAttribute('aria-invalid'),'true');
    await act(async()=>render('0.000000000000000007'));
    await preview();
    assert.equal(previews,1);
    assert.equal(changed,undefined);
    await act(async()=>button(ctx.host,'Referans fiyatına aktar').click());
    assert.equal(changed,'0.000000000000000007');
    await act(async()=>render('0.000000000000000007',{...floor,maxPrice:'0.000000000000000005'}));
    await preview();
    assert.equal(previews,1);
  } finally {await ctx.cleanup();}
});

test('fine tick at an ordinary price keeps the exact terminal draft through preview', async () => {
  const ctx=await mount('Yeni işlem',async (url,init)=>{
    if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if(url==='/api/bot/status')return Response.json(readOnly);
    if(String(url).startsWith('/api/bot/snapshot')){
      const observed_at=Date.now()/1000;
      const mark={symbol:'BTCUSDT',price:'100',observed_at,time:Date.now()};
      return Response.json({snapshot:{...snapshot(),symbol:'BTCUSDT',mark,observed_at,sessions:[]}});
    }
    if(init?.body){
      const jobInput=JSON.parse(String(init.body));
      assert.equal(jobInput.action,'PREVIEW_PLAN');
      observed = jobInput.payload.draft;
      return Response.json(job('preview','NEEDS_REVIEW',{action:'PREVIEW_PLAN'}),{status:202});
    }
    return Response.json({jobs:[]});
  });
  const draft={...previewBotDraft,entry:'100.000000000000000003',stop:'100.000000000000000001',target:'100.000000000000000005'};
  let observed:unknown;
  try {
    await act(async()=>ctx.root.render(<BotConnected draft={draft} onDraft={()=>{}} onChart={()=>{}}
      priceFilter={{minPrice:'0.000000000000000001',maxPrice:'10000.01',tickSize:'0.000000000000000002'}}/>));
    await act(async()=>button(ctx.host,'Hesapta ön kontrol yap').click());
    assert.deepEqual(observed,{...draft,keepRemainder:true});
  } finally {await ctx.cleanup();}
});

test('cached and worker snapshots reject mismatched or partial product identity',()=>{
  const base=snapshot(), demo={...base,product:'USD-M',environment:'demo'};
  for(const value of [base,demo]){
    assert.equal(parseBotSnapshot(value,'BTCUSDT'),value);
    assert.equal(parseCachedBotSnapshot({snapshot:value},'BTCUSDT'),value);
  }
  for(const value of [{...demo,product:'COIN-M'},{...demo,environment:'live'},
    {...base,product:'USD-M'},{...base,environment:'demo'}]){
    assert.throws(()=>parseBotSnapshot(value,'BTCUSDT'));
    assert.throws(()=>parseCachedBotSnapshot({snapshot:value},'BTCUSDT'));
  }
});

test('account snapshots accept unset risk limits and reject unset freshness',()=>{
  const risk_limits = {
    max_notional: null, max_positions: null, max_trade_loss: null,
    max_total_loss: null, max_daily_loss: null, max_age_seconds: 15,
  };
  const value = {...snapshot(), risk_limits};
  assert.deepEqual(parseBotSnapshot(value, 'BTCUSDT').risk_limits, risk_limits);
  assert.throws(() => parseBotSnapshot({...value, risk_limits: {...risk_limits, max_age_seconds: null}}, 'BTCUSDT'));
});

test('a pending account refresh leaves fresh controls usable and an invalid result blocks them', async()=>{
  let finish!: (response: Response) => void;
  const data = snapshot();
  const btc = data.sessions[0];
  data.sessions.push({...btc,session_id:'eth',symbol:'ETHUSDT',plan:{...btc.plan,symbol:'ETHUSDT',plan_id:'eth-plan'}});
  const ctx = await mount('Yönetim', async (url, init) => {
    if (url === '/api/session') return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if (url === '/api/bot/status') return Response.json(healthy);
    if (String(url).startsWith('/api/bot/snapshot')) return Response.json({snapshot:data});
    if (init?.body) return new Promise<Response>(resolve => {finish = resolve;});
    return Response.json({jobs:[]});
  });
  const prepare = () => button(ctx.host, 'Hesapta ön kontrol yap');
  try {
    await act(async()=>ctx.root.render(terminal));
    assert.equal(disabled(prepare()), false);
    const [operation, session] = ctx.host.querySelectorAll('select');
    const choose = (el:HTMLSelectElement, value:string) => act(async()=>{
      el.value=value; el.dispatchEvent(new ctx.dom.window.Event('change',{bubbles:true}));
    });
    await choose(operation,'CLOSE_POSITION');
    const scope = () => ctx.host.querySelector('.bot-scope-label strong')?.textContent;
    await choose(session,'eth');
    assert.equal(scope(),'ETHUSDT');
    await choose(session,'');
    assert.equal(scope(),'Oturum seçin');
    await choose(session,'fixture');
    assert.equal(scope(),'BTCUSDT');
    await choose(session,'eth');
    await act(async()=>button(ctx.host,'Hesap ayarları').click());
    assert.equal(scope(),previewBotDraft.symbol);
    await act(async()=>button(ctx.host,'Pozisyon').click());
    assert.equal(scope(),'ETHUSDT');
    await act(async()=>button(ctx.host, 'Hesabı yenile').click());
    assert.ok(finish);
    assert.equal(disabled(prepare()), false);
    await act(async()=>finish(Response.json(job('snapshot', 'SUCCEEDED', {action:'SNAPSHOT',result:{}}), {status:202})));
    assert.equal(disabled(prepare()), true);
  } finally { await ctx.cleanup(); }
});

for (const age of [0, 90, -60]) {
  test(`position sides, chart target and snapshot freshness at age ${age}s`, async () => {
    const positions = [['BOTH','-0.02'], ['BOTH','1'], ['LONG','2'], ['SHORT','-3'],
      ['LONG','-1'], ['UNKNOWN','1'], ['BOTH','-0.000']].map(([positionSide,positionAmt],i)=>({
      symbol:'PAIR'+i+'USDT', positionSide,positionAmt,entryPrice:'50000',markPrice:'49000',
      unRealizedProfit:'20',liquidationPrice:'60000',analytics:{roe_percent:'10',liquidation_distance_percent:'22.45'},
    }));
    const ctx=await mount('Hesap',async url=>{
      if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
      if(url==='/api/bot/status')return Response.json(healthy);
      if(String(url).startsWith('/api/bot/snapshot'))return Response.json({snapshot:{...snapshot(),
        account:{totalUnrealizedProfit:'93.75'},observed_at:Date.now()/1000-age,positions}});
      return Response.json({jobs:[]});
    });
    try {
      let chart='';
      await act(async()=>ctx.root.render(<BotConnected draft={previewBotDraft} onDraft={()=>{}} onChart={s=>{chart=s;}}/>));
      const rows=[...ctx.host.querySelectorAll('tbody tr:first-child')].map(row=>[...row.querySelectorAll('td')].map(c=>c.textContent));
      assert.equal(ctx.host.querySelectorAll('.bot-metrics strong')[2].textContent,age===0?'93,75':'—');
      if (age < 0) {
        assert.deepEqual(rows, []);
        assert.match(ctx.host.textContent!, /Hesap verisi yok/);
        return;
      }
      assert.deepEqual(rows.map(r=>r[1]),['Short','Long','Long','Short','Doğrulanamadı','Doğrulanamadı']);
      assert.deepEqual(rows[0].slice(2,4),['0.02','50.000,00']);
      assert.equal(rows[4][2],'-1');
      assert.deepEqual(rows[0].slice(4),age===0?['49.000,00','20,00','10,00','60.000,00','22,45']:Array(5).fill('—'));
      button(ctx.host,'PAIR3USDT').click();
      assert.equal(chart,'PAIR3USDT');
    } finally {await ctx.cleanup();}
  });
}

test('position risk keeps account settings and plans scoped to fresh matching evidence', async()=>{
  const stamp=Date.now()/1000;
  const position={symbol:'BTCUSDT',positionSide:'BOTH',positionAmt:'-0.02',markPrice:'49000',
    positionInitialMargin:'196',management:{session_id:'fixture',observed_at:stamp,planned_stop:'52000',
      planned_targets:['46000'],protections:[{type:'STOP_MARKET',trigger:'51000',source:'OPEN_LIST'}]}};
  const base=snapshot();
  const payload={...base,observed_at:stamp,product:'USD-M',environment:'demo',symbol:'BTCUSDT',
    settings:{leverage:5,margin:'ISOLATED',positionMode:'one-way'},
    sessions:[{...base.sessions[0],plan:{...base.sessions[0].plan,direction:'SHORT'},
      runtime_health:{state:'MANAGING',observed_at:stamp,net_position_amount:'-0.02'}}],
    positions:[position,{...position,symbol:'ETHUSDT',positionInitialMargin:undefined}]};
  const ctx=await mount('Hesap',async url=>{
    if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if(url==='/api/bot/status')return Response.json(healthy);
    if(String(url).startsWith('/api/bot/snapshot'))return Response.json({snapshot:payload});
    return Response.json({jobs:[]});
  });
  try {
    await act(async()=>ctx.root.render(terminal));
    const [btc,eth]=[...ctx.host.querySelectorAll('.position-risk')].map(el=>el.textContent!);
    assert.match(btc,/Nominal USDT980,00Başlangıç teminatı USDT196,00/);
    assert.match(btc,/5× · İzole/);
    assert.match(btc,/51\.000,00 \(açık listede\)/);
    assert.match(btc,/Take ProfitDoğrulanamadı/);
    assert.match(btc,/Plan · Stop 52\.000,00 · Hedef 46\.000,00/);
    assert.match(eth,/Eşleşen bot oturumu yok/);
    assert.doesNotMatch(eth,/İzole|Bot izliyor|Plan · Stop|51\.000/);
  } finally {await ctx.cleanup();}
});

for (const scenario of ['close','reduce','wrong-session','wrong-account','mismatch','paused','duplicate','grid','multi-target','unknown','stale']) {
  test('position action from account row · '+scenario, async()=>{
    const stamp=Date.now()/1000 - (scenario==='stale' ? 60 : 0);
    const base=snapshot();
    const id='v2-'+'b'.repeat(28);
    const session={...base.sessions[0], session_id:id, symbol:'ETHUSDT',monitor_paused:scenario==='paused',
      engine:scenario==='grid'?'grid-v2':'v2',
      plan_ref:{plan_id:'fixture-plan',version:1,digest:'test-digest'},
      plan:{...base.sessions[0].plan,symbol:'ETHUSDT',execution:{strategy:scenario==='grid'?'GRID':'SINGLE'}},
      runtime_health:{state:'MANAGING',observed_at:stamp,net_position_amount:scenario==='mismatch'?'2.01':'2'},
      entry_observation:{status:'PARTIALLY_FILLED',quantity:'3',filled:'2',unfilled:'1',observed_ms:stamp*1000}};
    const position={symbol:'ETHUSDT',positionSide:'LONG',positionAmt:'2.00',
      management:{session_id:id,observed_at:stamp,planned_stop:'100',planned_targets:scenario==='multi-target'?['200','220']:['200'],protections:[]}};
    const payload={...base,product:'USD-M',environment:'demo',observed_at:stamp,
      positions:[position],sessions:scenario==='duplicate'?[session,session]:[session],
      commands:scenario==='unknown'?[{command_id:'prior',state:'UNKNOWN',request:{operation:'CLOSE_POSITION',parameters:{session_id:id}}}]:[]};
    const posts:{action:string;payload:Record<string,unknown>}[]=[];
    const ctx=await mount('Hesap',async(url,init)=>{
      if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
      if(url==='/api/bot/status')return Response.json(healthy);
      if(String(url).startsWith('/api/bot/snapshot'))return Response.json({snapshot:payload});
      if(init?.body){
        const body=JSON.parse(String(init.body));
        posts.push(body);
        const request={...structuredClone(body.payload),account_ref:scenario==='wrong-account'?'other':'synthetic',
          product:'USD-M',environment:'demo',exchange:'binance'};
        if(scenario==='wrong-session')request.parameters.session_id='other';
        if(body.action==='CONFIRM')return Response.json(job('confirmation','NEEDS_REVIEW'));
        return Response.json(job('row-preview','SUCCEEDED',{action:'PREVIEW_COMMAND',result:{
          kind:'COMMAND',account_ref:'synthetic',review_digest:'original-digest',expires_at:stamp+60,
          risk_limits:{},payload:{},data:{command_id:'cmd-row',state:'PREPARED',request}}}));
      }
      return Response.json({jobs:[]});
    });
    try {
      await act(async()=>ctx.root.render(terminal));
      const actions=ctx.host.querySelector('.position-actions');
      if(['paused','duplicate','grid','unknown','stale','mismatch'].includes(scenario)){
        assert.equal(actions?.querySelector('button')??null,null);
        assert.equal(posts.length,0);
        return;
      }
      assert.ok(actions);
      if(scenario==='multi-target'){
        assert.deepEqual([...actions.querySelectorAll('button')].map(b=>b.textContent),['Kapat']);
        return;
      }
      if(scenario==='reduce'){
        await act(async()=>button(actions,'Azalt').click());
        const input=actions.querySelector('input')!;
        const enter=async(value:string)=>act(async()=>{
          Object.getOwnPropertyDescriptor(ctx.dom.window.HTMLInputElement.prototype,'value')!.set!.call(input,value);
          input.dispatchEvent(new ctx.dom.window.Event('input',{bubbles:true}));
        });
        await enter('100');
        await act(async()=>button(actions,'Azaltmayı incele').click());
        assert.equal(posts.length,0);
        await enter('25,5');
        await act(async()=>button(actions,'Azaltmayı incele').click());
      } else {
        await act(async()=>{button(actions,'Kapat').click();button(actions,'Kapat').click();});
      }
      assert.deepEqual(posts,[{...posts[0],action:'PREVIEW_COMMAND',payload:{
        operation:scenario==='reduce'?'REDUCE_POSITION':'CLOSE_POSITION',scope:{symbol:'ETHUSDT'},
        parameters:{session_id:id,...(scenario==='reduce'?{reduction:{kind:'PERCENT',value:'25.5'}}:{})}}}]);
      if(scenario==='wrong-session'||scenario==='wrong-account'){
        assert.equal(ctx.host.querySelector('dialog'),null);
        assert.match(ctx.host.textContent!,/seçilen pozisyonla eşleşmedi/);
        return;
      }
      const dialog=ctx.host.querySelector('dialog')!;
      assert.match(dialog.textContent!,/Son gözlenen miktar 2.00 · Dolmayan giriş 1/);
      const send=button(dialog,'Demo hesabında uygula');
      assert.ok(send.disabled);
      await act(async()=>dialog.querySelector('input')!.click());
      await act(async()=>{send.click();send.click();});
      assert.deepEqual(posts.map(p=>p.action),['PREVIEW_COMMAND','CONFIRM']);
      assert.deepEqual(posts[1].payload,{review_id:'row-preview',review_digest:'original-digest',account_ref:'synthetic',execute_demo:true});
    } finally {await ctx.cleanup();}
  });
}

test('reopened records read the original reduction receipt without a second command',async()=>{
  const command={command_id:'cmd-original',state:'UNKNOWN',result_loaded:false,
    request:{operation:'REDUCE_POSITION',scope:{symbol:'BTCUSDT'},parameters:{session_id:'fixture'}}};
  const posts:unknown[]=[];
  const ctx=await mount('Kayıtlar',async(url,init)=>{
    if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if(url==='/api/bot/status')return Response.json(healthy);
    if(String(url).startsWith('/api/bot/snapshot'))return Response.json({snapshot:{...snapshot(),commands:[command]}});
    if(init?.body){
      const {action,payload}=JSON.parse(String(init.body));
      posts.push({action,payload});
      return Response.json(job('detail','SUCCEEDED',{action,result:{...command,result_loaded:true,
        result:{filled_quantity:'0.2',requested_quantity:'0.5',remaining_quantity:'1.8'}}}));
    }
    return Response.json({jobs:[]});
  });
  try {
    await act(async()=>ctx.root.render(terminal));
    await act(async()=>button(ctx.host,'Kayıtlı ayrıntıyı yükle').click());
    assert.deepEqual(posts,[{action:'COMMAND_DETAIL',payload:{command_id:'cmd-original'}}]);
    assert.match(ctx.host.textContent!,/Son kayıtta gerçekleşen miktar 0\.2 \/ 0\.5 · Kalan pozisyon 1\.8/);
    assert.match(ctx.host.textContent!,/Sonuç belirsiz/);
  } finally {await ctx.cleanup();}
});

for (const scenario of ['partial','missing','collision','foreign','protection','stale','grid','neutral',
  'wrong-broker','wrong-session','late-fill','cancel','algo-cancel','edit']) {
  test('open order row · '+scenario,async()=>{
    const base=snapshot(), grid=scenario==='grid', neutral=scenario==='neutral';
    const binding={session_id:'fixture',role:grid||neutral?'OPEN':'ENTRY',
      amend:grid?'QUANTITY':neutral?null:'PRICE_QUANTITY',cancel:true};
    const row={symbol:'BTCUSDT',clientOrderId:'same',orderId:71,price:'50000',origQty:'0.03',
      executedQty:scenario==='missing'?undefined:'0.01',status:'PARTIALLY_FILLED',timeInForce:'GTC',
      type:'LIMIT',side:'BUY',positionSide:'BOTH',management:scenario==='foreign'?undefined:binding};
    const algo={symbol:'BTCUSDT',clientAlgoId:'same',algoId:71,orderType:'STOP_MARKET',
      side:'SELL',algoStatus:'NEW',triggerPrice:'48000',closePosition:true,positionSide:'BOTH',
      management:{...binding,role:scenario==='algo-cancel'?'OPTIONAL_TRAILING':'CORE_PROTECTION',amend:null}};
    const payload={...base,environment:'demo',product:'USD-M',observed_at:base.observed_at-(scenario==='stale'?60:0),
      sessions:[{...base.sessions[0],engine:grid?'grid-v2':neutral?'neutral-v2':'v2',
        plan:{...base.sessions[0].plan,execution:{strategy:grid?'GRID':neutral?'NEUTRAL_GRID':'SINGLE'}}}],
      orders:scenario==='collision'?[row,{...row,orderId:72}]:[row],algo_orders:[algo]};
    const posts:{action:string;payload:Record<string,unknown>}[]=[];
    const ctx=await mount('Emirler',async(url,init)=>{
      if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
      if(url==='/api/bot/status')return Response.json(healthy);
      if(String(url).startsWith('/api/bot/snapshot'))return Response.json({snapshot:payload});
      if(init?.body){
        const body=JSON.parse(String(init.body));
        posts.push(body);
        const request={...body.payload,account_ref:'synthetic',product:'USD-M',environment:'demo',exchange:'binance'};
        const session_id=scenario==='wrong-session'?'wrong':'fixture';
        const target={namespace:scenario==='algo-cancel'?'ALGO':'NORMAL',client_id:'same',owned:true,
          broker_id:scenario==='wrong-broker'?72:71,symbol:'BTCUSDT',session_id};
        const member={...request.parameters.changes?.[0],order_id:71,symbol:'BTCUSDT',side:'BUY',position_side:'BOTH',
          before_quantity:'0.030',before_price:'50000',before_filled:scenario==='late-fill'?'0.02':'0.01',session_id};
        const prepared_details={cancellation:{targets:[target]},batch:{session_id,commands:[member]}};
        return Response.json(job('order-preview','SUCCEEDED',{action:'PREVIEW_COMMAND',result:{
          kind:'COMMAND',account_ref:'synthetic',review_digest:'digest',expires_at:Date.now()/1000+60,
          risk_limits:{},payload:{},data:{command_id:'cmd-row',state:'PREPARED',request,prepared_details}}}));
      }
      return Response.json({jobs:[]});
    });
    try {
      await act(async()=>ctx.root.render(terminal));
      const rows=ctx.host.querySelectorAll('.open-order');
      const normal=rows[0], conditional=rows[rows.length-1];
      if (scenario==='partial') {
        assert.match(normal.textContent!,/0,01 \/ 0,03Kalan 0,02 · %33,33/);
        assert.match(conditional.textContent!,/Pozisyonun tamamı/);
        assert.doesNotMatch(conditional.textContent!,/Kalan/);
        return;
      }
      if (['missing','foreign','collision','stale','protection','neutral'].includes(scenario)){
        if (scenario==='missing')assert.match(normal.textContent!,/Kalan —/);
        const target=scenario==='protection'?conditional:normal;
        assert.doesNotMatch(target.textContent!,/Düzenle/);
        if(scenario!=='neutral')assert.doesNotMatch(target.textContent!,/İptali incele/);
        assert.equal(posts.length,0);
        return;
      }
      if(['cancel','algo-cancel','wrong-broker'].includes(scenario)){
        const btn=button(scenario==='algo-cancel'?conditional:normal,'İptali incele');
        await act(async()=>{btn.click();btn.click();});
        assert.deepEqual(posts[0].payload,{operation:'CANCEL_SELECTED_ORDERS',scope:{symbol:'BTCUSDT'},
          parameters:{targets:[{namespace:scenario==='algo-cancel'?'ALGO':'NORMAL',client_id:'same'}],include_foreign:false}});
      } else {
        await act(async()=>button(normal,'Düzenle').click());
        const [quantity,price]=normal.querySelectorAll('input');
        assert.equal(price.disabled,grid);
        const change=async(value:string)=>act(async()=>{
          Object.getOwnPropertyDescriptor(ctx.dom.window.HTMLInputElement.prototype,'value')!.set!.call(quantity,value);
          quantity.dispatchEvent(new ctx.dom.window.Event('input',{bubbles:true}));
        });
        for(const invalid of ['0.01','0.04','0.03']){
          await change(invalid);
          await act(async()=>button(normal,'Değişikliği incele').click());
          assert.equal(posts.length,0);
        }
        await change('0,025');
        await act(async()=>button(normal,'Değişikliği incele').click());
        assert.deepEqual(posts[0].payload,{operation:'BATCH_AMEND_ORDERS',scope:{symbol:'BTCUSDT'},
          parameters:{session_id:'fixture',row_observation:{order_id:71,filled:'0.01'},changes:[{client_id:'same',quantity:'0.025',price:'50000'}]}});
      }
      assert.deepEqual(posts.map(p=>p.action),['PREVIEW_COMMAND']);
      if(['wrong-broker','wrong-session','late-fill'].includes(scenario)){
        assert.equal(ctx.host.querySelector('dialog'),null);
        assert.match(ctx.host.textContent!,/Emir veya dolum bilgisi değişti/);
      } else {
        const dialog=ctx.host.querySelector('dialog')!;
        if (scenario==='edit' || scenario==='grid')
          assert.match(dialog.textContent!,/Yeni toplam 0,025 · Yeni kalan 0,015/);
        if (scenario==='cancel') assert.match(dialog.textContent!,/İptal yalnız kalan miktarı etkiler/);
        assert.ok(button(dialog,'Demo hesabında uygula').disabled);
        await act(async()=>button(dialog,'Vazgeç').click());
        assert.equal(posts.length,1);
      }
    } finally {await ctx.cleanup();}
  });
}

test('position values use compact Turkish display while retaining exact source values',async()=>{
  const position={symbol:'BTCUSDT',positionSide:'LONG',positionAmt:'0.0123',entryPrice:'41250.7',
    markPrice:'41237.96079633',unRealizedProfit:'0.69808637',liquidationPrice:'31969.57437249',
    analytics:{roe_percent:'0.5472273047450207806',liquidation_distance_percent:'33.17117998527'}};
  const ctx=await mount('Hesap',async url=>{
    if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if(url==='/api/bot/status')return Response.json(healthy);
    if(String(url).startsWith('/api/bot/snapshot'))return Response.json({snapshot:{...snapshot(),positions:[position,
      {...position,symbol:'TESTUSDT',markPrice:'0.0000123456',liquidationPrice:'0'}]}});
    return Response.json({jobs:[]});
  });
  try{
    await act(async()=>ctx.root.render(terminal));
    const cells=[...ctx.host.querySelectorAll('tbody tr:first-child td')];
    assert.deepEqual(cells.slice(2,9).map(cell=>cell.textContent),['0.0123','41.250,70','41.237,96','0,70','0,55','31.969,57','33,17']);
    assert.equal(cells[6].querySelector('span')?.title,position.analytics.roe_percent);
    assert.match(ctx.host.textContent!,/0,0000123456/);
  }finally{await ctx.cleanup();}
});

test('manual mode stays local on reopen, symbol switches and monitor changes', async t=>{
  let jobs=0,amount='1';
  const ctx=await mount('Hesap',async(url,init)=>{
    if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if(url==='/api/bot/status')return Response.json({...healthy,monitors:[{session_id:'s',symbol:'BTCUSDT',monitor:{health:'FRESH',last_position:{amount,observed_at:Date.now()/1000}}}]});
    if(String(url).startsWith('/api/bot/snapshot'))return Response.json({snapshot:String(url).includes('BTCUSDT')?{...snapshot(),observed_at:Date.now()/1000-600}:null});
    if(init?.body){
      const body=JSON.parse(String(init.body));
      assert.equal(body.action,'SNAPSHOT');jobs++;
      return Response.json(job('snapshot','SUCCEEDED',{action:'SNAPSHOT',result:{...snapshot(),symbol:body.payload.symbol}}));
    }
    return Response.json({jobs:[]});
  });
  try{
    t.mock.timers.enable({apis:['Date','setInterval'],now:Date.now()});
    await act(async()=>ctx.root.render(terminal));
    assert.equal(jobs,0);
    const checkbox=()=>[...ctx.host.querySelectorAll('label')].find(l=>l.textContent?.includes('Hesabı yalnızca elle yenile'))!.querySelector('input')!;
    await act(async()=>checkbox().click());
    await act(async()=>ctx.root.render(null));
    await act(async()=>ctx.root.render(terminal));
    assert.equal(checkbox().checked,true);
    await act(async()=>ctx.root.render(<BotConnected draft={{...previewBotDraft,symbol:'ETHUSDT'}} onDraft={()=>{}} onChart={()=>{}}/>));
    await act(async()=>t.mock.timers.tick(5000));
    amount='2';
    await act(async()=>t.mock.timers.tick(5000));
    await act(async()=>button(ctx.host,'Yeni işlem').click());
    await act(async()=>button(ctx.host,'Hesap').click());
    assert.equal(jobs,0);
    await act(async()=>button(ctx.host,'Hesabı yenile').click());
    assert.equal(jobs,1);
    amount='3';
    for(let i=0;i<6;i++)await act(async()=>t.mock.timers.tick(5000));
    assert.equal(jobs,1);
    assert.match(ctx.host.textContent!,/Elle yenileme açık/);
  }finally{await ctx.cleanup();t.mock.timers.reset();}
});

test('settled reduction and a stale session after restart each refresh once without another confirmation',async t=>{
  let reads=0;
  let settled=['other'];
  const ctx=await mount('Yönetim',async(url,init)=>{
    if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if(url==='/api/bot/status')return Response.json({...healthy,monitors:[],settled_reductions:settled});
    if(String(url).startsWith('/api/bot/snapshot'))return Response.json({snapshot:null});
    if(init?.body){
      assert.equal(JSON.parse(String(init.body)).action,'SNAPSHOT');
      reads++;
      const sessions=reads===3 ? [{...snapshot().sessions[0],entry_observation:{
        status:'PARTIALLY_FILLED',quantity:'0.0009',filled:'0.0004',unfilled:'0.0005',observed_ms:Date.now()}}] : [];
      const result={...snapshot(),sessions,commands:[{command_id:'original',operation:'CLOSE_POSITION',
        request:{operation:'CLOSE_POSITION',parameters:{session_id:'fixture'}},state:reads===1?'UNKNOWN':'APPLIED'}]};
      return Response.json(job('snapshot','SUCCEEDED',{action:'SNAPSHOT',result}),{status:202});
    }
    return Response.json({jobs:[]});
  });
  try {
    t.mock.timers.enable({apis:['Date','setInterval'],now:Date.now()});
    await act(async()=>ctx.root.render(terminal));
    await act(async()=>t.mock.timers.tick(15000));
    assert.equal(reads,1);
    assert.doesNotMatch(ctx.host.textContent!,/Hesap görünümü doğrulanamadı/);
    settled=['original'];
    for(let i=0;i<4;i++)await act(async()=>t.mock.timers.tick(15000));
    assert.equal(reads,2);
    await act(async()=>button(ctx.host,'Hesabı yenile').click());
    assert.equal(reads,3);
    for(let i=0;i<4;i++)await act(async()=>t.mock.timers.tick(15000));
    assert.equal(reads,4);
  } finally {await ctx.cleanup();t.mock.timers.reset();}
});

test('visible account renews unchanged exposure, recovers from failure and respects manual mode',async t=>{
  const reads:string[]=[];
  const view=(markPrice:string,positionAmt='1')=>({...snapshot(),product:'USD-M',environment:'demo',
    positions:[{symbol:'BTCUSDT',positionSide:'BOTH',positionAmt,markPrice,unRealizedProfit:'12.34'}]});
  const ctx=await mount('Hesap',async(url,init)=>{
    if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if(url==='/api/bot/status')return Response.json({...readOnly,monitors:[]});
    if(String(url).startsWith('/api/bot/snapshot'))return Response.json({snapshot:view('49000')});
    if(!init?.body)return Response.json({jobs:[]});
    reads.push(JSON.parse(String(init.body)).action);
    assert.equal(new Headers(init.headers).get('X-Agentrader-Background'),'1');
    return Response.json(job('read-'+reads.length,reads.length===2?'FAILED':'SUCCEEDED',{
      action:'SNAPSHOT',result:reads.length===2?null:view(String(49000+reads.length),reads.length===4?'0.00':'1'),
    }));
  });
  const tick=async(ms:number)=>act(async()=>t.mock.timers.tick(ms));
  const row=()=>ctx.host.querySelector('.account-positions')?.textContent??'';
  try{
    t.mock.timers.enable({apis:['Date','setInterval'],now:Date.now()});
    await act(async()=>ctx.root.render(terminal));
    await tick(5000);
    assert.deepEqual(reads,[]);
    await tick(5000);
    assert.match(row(),/49\.001/);
    await tick(10000);
    assert.match(row(),/BTCUSDT/);
    assert.doesNotMatch(row(),/49\.001|12,34/);
    await tick(5000);
    assert.match(row(),/49\.003/);
    const manual=ctx.host.querySelector<HTMLInputElement>('.account-refresh input')!;
    await act(async()=>manual.click());
    await tick(30000);
    assert.equal(reads.length,3);
    Object.defineProperty(document,'visibilityState',{configurable:true,value:'hidden'});
    await act(async()=>manual.click());
    await tick(30000);
    assert.equal(reads.length,3);
    Object.defineProperty(document,'visibilityState',{configurable:true,value:'visible'});
    await act(async()=>document.dispatchEvent(new ctx.dom.window.Event('visibilitychange')));
    assert.match(ctx.host.textContent!,/Açık pozisyon yok/);
    await tick(30000);
    assert.deepEqual(reads,Array(4).fill('SNAPSHOT'));
  }finally{await ctx.cleanup();t.mock.timers.reset();}
});

test('idle status polling does not refresh the account, position changes and manual reads do', async t=>{
  let jobs = 0;
  let cacheReads = 0;
  let amount = '1';
  const ctx = await mount('Yönetim', async (url, init) => {
    if (url === '/api/session') return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if (url === '/api/bot/status') return Response.json({...healthy,monitors:[{symbol:'BTCUSDT',session_id:'one',monitor:{health:'FRESH',last_position:{amount,observed_at:Date.now()/1000}}}]});
    if (String(url).startsWith('/api/bot/snapshot')) {
      cacheReads++;
      return Response.json({snapshot:null});
    }
    if (init?.body) {
      assert.equal(JSON.parse(String(init.body)).action, 'SNAPSHOT');
      jobs++;
      return Response.json(job('snapshot','SUCCEEDED',{action:'SNAPSHOT',result:snapshot()}),{status:202});
    }
    return Response.json({jobs:[]});
  });
  try {
    t.mock.timers.enable({apis:['Date','setInterval'],now:Date.now()});
    await act(async()=>ctx.root.render(terminal));
    for (let i=0; i<12; i++) await act(async()=>t.mock.timers.tick(5000));
    assert.doesNotMatch(ctx.host.textContent!,/Hesap görünümü doğrulanamadı/);
    assert.equal(cacheReads,1);
    assert.equal(jobs,1);
    assert.doesNotMatch(ctx.host.textContent!,/Güncel hesap görünümü bekleniyor|Yeni giriş onayı için güncel izleme gerekiyor/);
    for(const temporary of ['1.0000','','1.00']) {
      amount=temporary;
      await act(async()=>t.mock.timers.tick(5000));
      assert.equal(jobs,1);
    }
    amount='2';
    for (let i=0;i<3;i++) await act(async()=>t.mock.timers.tick(5000));
    assert.equal(jobs,2);
    await act(async()=>button(ctx.host,'Hesabı yenile').click());
    assert.equal(jobs,3);
  } finally { await ctx.cleanup(); t.mock.timers.reset(); }
});

test('invalid snapshot cache and successful worker payload are isolated and later reads recover',async()=>{
  const incomplete={account_ref:'fixture',observed_at:Date.now()/1000};
  let cache:unknown=incomplete;
  let payload:unknown={...snapshot(),sessions:[],account:{availableBalance:'0'}};
  let requests=0;
  const ctx=await mount('Hesap',async(url,init)=>{
    if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if(url==='/api/bot/status')return Response.json(healthy);
    if(String(url).startsWith('/api/bot/snapshot'))return Response.json({snapshot:cache});
    if(init?.body){
      assert.equal(JSON.parse(String(init.body)).action,'SNAPSHOT');
      requests++;
      return Response.json(job('snapshot','SUCCEEDED',{action:'SNAPSHOT',result:payload}),{status:202});
    }
    return Response.json({jobs:[]});
  });
  const refresh=()=>act(async()=>button(ctx.host,'Hesabı yenile').click());
  try{
    await act(async()=>ctx.root.render(terminal));
    assert.equal(requests,1);
    assert.match(ctx.host.textContent!,/Açık pozisyon yok/);
    assert.equal(ctx.host.querySelectorAll('.bot-metrics strong')[1]?.textContent,'0');
    payload={...snapshot(),sessions:[{...snapshot().sessions[0],runtime_health:{
      state:'MANAGING',observed_at:Date.now()/1000,close_status:[{position_side:'BOTH'}],
    }}]};
    await refresh();
    assert.match(ctx.host.textContent!,/Hesap görünümü doğrulanamadı/);
    assert.doesNotMatch(ctx.host.textContent!,/Açık pozisyon yok|Demo işlemleri açık/);
    assert.equal(ctx.host.querySelectorAll('.bot-metrics strong')[1]?.textContent,'—');
    await act(async()=>button(ctx.host,'Kayıtlar').click());
    assert.match(ctx.host.textContent!,/henüz işlem kaydı yok/);
    payload={...snapshot(),sessions:[],account:{availableBalance:'125.50'}};
    await refresh();
    await act(async()=>button(ctx.host,'Hesap').click());
    assert.doesNotMatch(ctx.host.textContent!,/Hesap görünümü doğrulanamadı/);
    assert.match(ctx.host.textContent!,/Açık pozisyon yok/);
    assert.match(ctx.host.querySelectorAll('.bot-metrics strong')[1]?.textContent??'',/125,5/);
    assert.equal(requests,3);
  } finally {await ctx.cleanup();}
});

test('retired authentication completions cannot change new terminal readiness or loading', async t => {
  for (const completion of ['success', '401', '503', 'network', 'timeout', 'abort', 'parse']) {
    await t.test(completion, async sub => {
      let owner = 'previous', sessionReads = 0;
      let finishOld!: (response: Response) => void, rejectOld!: (error: Error) => void;
      let finishSnapshot!: (response: Response) => void;
      const session = (id: string) => Response.json({enabled:true, authenticated:true, session_owner:id});
      const ctx = await mount('Kayıtlar', async (input, init) => {
        const url = String(input);
        if (url === '/api/session') {
          if (++sessionReads !== 2) return session(owner);
          return new Promise<Response>((resolve, reject) => {
            finishOld = resolve;
            rejectOld = reject;
            init?.signal?.addEventListener('abort', () => reject(init.signal?.reason), {once:true});
          });
        }
        if (url === '/api/bot/status') return Response.json(readOnly);
        if (url.startsWith('/api/bot/snapshot')) return Response.json({snapshot:snapshot()});
        if (url === '/api/bot/jobs' && init?.method === 'POST') {
          assert.equal(new Headers(init.headers).get('X-Agentrader-Session-Owner'), 'new');
          return new Promise<Response>(resolve => { finishSnapshot = resolve; });
        }
        return Response.json({jobs:[]});
      });
      try {
        sub.mock.timers.enable({apis:['setTimeout']});
        await act(async () => ctx.root.render(terminal));
        await act(async () => document.dispatchEvent(new ctx.dom.window.Event('visibilitychange')));
        assert.equal(sessionReads, 2);
        assert.ok(finishOld);
        await act(async () => { sub.mock.timers.tick(1000); });
        owner = 'new';
        const reads = ctx.host.querySelector<HTMLInputElement>('label.bot-check input')!;
        await act(async () => reads.click());
        assert.equal(sessionReads, 3);
        assert.equal(disabled(button(ctx.host, 'Hesabı yenile')), false);
        await act(async () => button(ctx.host, 'Hesabı yenile').click());
        assert.ok(finishSnapshot);
        assert.equal(button(ctx.host, 'Hesap yenileniyor…').getAttribute('aria-busy'), 'true');

        await act(async () => {
          switch (completion) {
            case 'success': finishOld(session('previous')); break;
            case '401': finishOld(Response.json({error:{code:'UNAUTHORIZED'}}, {status:401})); break;
            case '503': finishOld(Response.json({error:{code:'HTTP_503'}}, {status:503})); break;
            case 'network': rejectOld(new TypeError('Retired network failure')); break;
            case 'timeout': sub.mock.timers.tick(14000); break;
            case 'abort': rejectOld(new DOMException('Retired abort', 'AbortError')); break;
            case 'parse': finishOld(new Response('not JSON')); break;
          }
        });
        assert.equal(button(ctx.host, 'Hesap yenileniyor…').getAttribute('aria-busy'), 'true');
        assert.doesNotMatch(ctx.host.textContent!, /Retired|UNAUTHORIZED|HTTP_503|JSON|Yerel erişim/);
        await act(async () => finishSnapshot(Response.json(job('new-snapshot','SUCCEEDED',{
          action:'SNAPSHOT',result:{...snapshot(),account:{availableBalance:'315.25'}},
        }),{status:202})));
        assert.equal(disabled(button(ctx.host, 'Hesabı yenile')), false);
        assert.match(ctx.host.textContent!, /315,25/);
        assert.equal(sessionReads, 3);
      } finally { await ctx.cleanup(); sub.mock.timers.reset(); }
    });
  }
});

test('current authentication failure reports readiness loss and the same session recovers', async () => {
  let offline = false;
  const ctx = await mount('Hesap', async input => {
    const url = String(input);
    if (url === '/api/session') {
      if (offline) throw new TypeError('Current connection failed');
      return Response.json({enabled:true,authenticated:true,session_owner:'stable'});
    }
    if (url === '/api/bot/status') return Response.json(readOnly);
    if (url.startsWith('/api/bot/snapshot')) return Response.json({snapshot:snapshot()});
    return Response.json({jobs:[]});
  });
  const poll = () => act(async () => document.dispatchEvent(new ctx.dom.window.Event('visibilitychange')));
  try {
    await act(async () => ctx.root.render(terminal));
    offline = true;
    await poll();
    assert.equal(disabled(button(ctx.host, 'Hesabı yenile')), true);
    assert.match(ctx.host.textContent!, /Current connection failed/);
    offline = false;
    await poll();
    assert.equal(disabled(button(ctx.host, 'Hesabı yenile')), false);
    assert.doesNotMatch(ctx.host.textContent!, /Current connection failed/);
  } finally { await ctx.cleanup(); }
});

test('timed-out snapshot finalization cannot release a newer session snapshot', async t => {
  let owner = 'previous', oldSignal: AbortSignal|undefined;
  let finishNew!: (response: Response) => void;
  const owners: (string|null)[] = [];
  const ctx = await mount('Kayıtlar', async (input, init) => {
    const url = String(input);
    if (url === '/api/session') return Response.json({enabled:true, authenticated:true, session_owner:owner});
    if (url === '/api/bot/status') return Response.json(readOnly);
    if (url.startsWith('/api/bot/snapshot')) return Response.json({snapshot:snapshot()});
    if (url === '/api/bot/jobs' && init?.method === 'POST') {
      const requestedOwner = new Headers(init.headers).get('X-Agentrader-Session-Owner');
      owners.push(requestedOwner);
      if (requestedOwner === 'previous') {
        return Response.json(job('old-snapshot','PENDING',{action:'SNAPSHOT'}),{status:202});
      }
      return new Promise<Response>(resolve => { finishNew = resolve; });
    }
    if (url === '/api/bot/jobs/old-snapshot') {
      return new Promise<Response>((_resolve,reject) => {
        oldSignal = init?.signal ?? undefined;
        oldSignal?.addEventListener('abort', () => reject(oldSignal?.reason), {once:true});
      });
    }
    return Response.json({jobs:[]});
  });
  try {
    t.mock.timers.enable({apis:['setTimeout']});
    await act(async () => ctx.root.render(terminal));
    await act(async () => button(ctx.host, 'Hesabı yenile').click());
    await act(async () => { t.mock.timers.tick(1000); });
    assert.ok(oldSignal);
    await act(async () => { t.mock.timers.tick(1000); });
    owner = 'new';
    await act(async () => ctx.host.querySelector<HTMLInputElement>('label.bot-check input')!.click());
    await act(async () => button(ctx.host, 'Hesabı yenile').click());
    assert.ok(finishNew);
    await act(async () => { t.mock.timers.tick(14000); });
    assert.ok(oldSignal.aborted);
    assert.equal(button(ctx.host, 'Hesap yenileniyor…').getAttribute('aria-busy'), 'true');
    assert.doesNotMatch(ctx.host.textContent!, /AbortError|aborted|sonucu.*doğrulanamadı/i);
    assert.deepEqual(owners,['previous','new']);
    await act(async () => finishNew(Response.json(job('new-snapshot','SUCCEEDED',{
      action:'SNAPSHOT',result:{...snapshot(),account:{availableBalance:'315.25'}},
    }),{status:202})));
    assert.equal(disabled(button(ctx.host, 'Hesabı yenile')), false);
    assert.match(ctx.host.textContent!, /315,25/);
  } finally { await ctx.cleanup(); t.mock.timers.reset(); }
});

test('opening a ticket and switching contracts loads the matching mark and account settings', async () => {
  const reads:string[]=[];
  const ctx=await mount('Yeni işlem',async (url,init)=>{
    if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if(url==='/api/bot/status')return Response.json({...healthy,monitors:[]});
    if(String(url).startsWith('/api/bot/snapshot')){
      const symbol=new URL(String(url),'https://terminal.test').searchParams.get('symbol')!;
      reads.push(symbol);
      const observed_at=Date.now()/1000;
      const mark={symbol,price:symbol==='BTCUSDT'?'90000':'3000',observed_at,time:Date.now()};
      const settings={leverage:symbol==='BTCUSDT'?3:5,margin:'ISOLATED',positionMode:'hedge'};
      return Response.json({snapshot:{...snapshot(),symbol,observed_at,mark,settings,sessions:[]}});
    }
    assert.equal(init?.body,undefined);
    return Response.json({jobs:[]});
  });
  const render=(symbol:string,entry:string)=>ctx.root.render(<BotConnected draft={{...previewBotDraft,symbol,entry}}
    onDraft={()=>assert.fail('reading a mark must not change the draft')} onChart={()=>{}} symbols={['BTCUSDT','ETHUSDT']}/>);
  try {
    await act(async()=>render('BTCUSDT','90010'));
    assert.match(ctx.host.textContent!,/Mark 90000 USDT · Güncel/);
    assert.equal(ctx.host.querySelector<HTMLInputElement>('input[name=entry]')?.value,'90010');
    await act(async()=>render('ETHUSDT','3010'));
    assert.ok(reads.includes('ETHUSDT'));
    assert.match(ctx.host.textContent!,/Mark 3000 USDT · Güncel/);
    assert.match(ctx.host.textContent!,/Hesapta 5×/);
    assert.doesNotMatch(ctx.host.textContent!,/Mark 90000 USDT/);
    assert.equal(ctx.host.querySelector<HTMLInputElement>('input[name=entry]')?.value,'3010');
  } finally { await ctx.cleanup(); }
});
test('a late BTC response cannot delay or replace a newly selected ETH quote', async () => {
  let releaseBtc!: (value:Response)=>void;
  const quote=(symbol:string,price:string)=>{
    const observed_at=Date.now()/1000;
    return Response.json({snapshot:{...snapshot(),symbol,observed_at,sessions:[],
      mark:{symbol,price,observed_at,time:Date.now()}}});
  };
  const ctx=await mount('Yeni işlem',async (url,init)=>{
    if(url==='/api/session')return Response.json({authenticated:true,session_owner:'terminal-fixture',enabled:true});
    if(url==='/api/bot/status')return Response.json(healthy);
    if(String(url).endsWith('symbol=BTCUSDT'))return new Promise<Response>(resolve=>{releaseBtc=resolve;});
    if(String(url).endsWith('symbol=ETHUSDT'))return quote('ETHUSDT','3000');
    assert.equal(init?.body,undefined);
    return Response.json({jobs:[]});
  });
  const render=(symbol:string)=>ctx.root.render(<BotConnected draft={{...previewBotDraft,symbol,entry:'3010'}}
    onDraft={()=>assert.fail('quote updated the manual limit')} onChart={()=>{}}/>);
  try {
    await act(async()=>render('BTCUSDT'));
    assert.ok(releaseBtc);
    await act(async()=>render('ETHUSDT'));
    assert.match(ctx.host.textContent!,/Mark 3000 USDT/);
    await act(async()=>releaseBtc(quote('BTCUSDT','90000')));
    assert.match(ctx.host.textContent!,/Mark 3000 USDT/);
    assert.doesNotMatch(ctx.host.textContent!,/Mark 90000 USDT/);
    assert.equal(ctx.host.querySelector<HTMLInputElement>('input[name=entry]')?.value,'3010');
  } finally {await ctx.cleanup();}
});
