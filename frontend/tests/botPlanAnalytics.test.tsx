import {test} from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {act} from 'react';
import BotPlanAnalytics from '../src/trading/BotPlanAnalytics';
import {previewBotDraft} from '../src/trading/orderDraft';

const analysisJob = {job_id:'analytics-test', action:'ANALYZE_PLAN', state:'SUCCEEDED', created_at:1, updated_at:1, error_code:null};
const sessionWork = { owner: 'analytics-fixture', signal: new AbortController().signal };

test('only explicit calculations use the server, edits hide old values',async(t)=>{
 const dom=new JSDOM('<html><body><div id="root"></div></body></html>');
 Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true});
 const {createRoot}=await import('react-dom/client');const host=document.getElementById('root')!,root=createRoot(host);
 const original=globalThis.fetch,actions:string[]=[],readGate={current:true};let fail=false;
 const stamp=Date.now(),quotes:string[]=[];
 globalThis.fetch=async(_input,init)=>{
  const request=JSON.parse(String(init?.body));actions.push(request.action);
  if(fail)throw Error('test connection lost');
  return new Response(JSON.stringify({...analysisJob,result:{state:'READY',symbol:'BTCUSDT',observed_at:Date.now()/1000,mark_time:Date.now(),mark_price:'80000',quantity:'0.001',initial_margin:'20',fee_reserve:'0.4',target_gross:'40',target_after_fee_reserve:'39.6',target_roe_percent:'198',stop_after_fee_reserve:'-20.4',reward_risk:'1.94',liquidation:[{direction:'LONG',estimated_liquidation:'70000'},{direction:'SHORT',estimated_liquidation:'0'}],strategy:'SINGLE',execution_authorized:false,order_sent:false}}));
 };
 const render=(active=true,enabled=true,draft=previewBotDraft)=>root.render(<BotPlanAnalytics {...sessionWork} draft={draft} active={active} enabled={enabled} onQuote={data=>quotes.push(data.mark_price)} readGate={readGate}/>);
 const tick=async(ms:number)=>act(async()=>{t.mock.timers.tick(ms);});
 try{
  t.mock.timers.enable({apis:['Date','setInterval'],now:stamp});
  await act(async()=>render());await tick(2000);
  const calculate=()=>act(async()=>host.querySelector('button')!.click());
  await calculate();assert.equal(actions.length,0);readGate.current=false;
  await act(async()=>render());await tick(60000);assert.equal(actions.length,0);await calculate();
  assert.deepEqual(actions,['ANALYZE_PLAN']);assert.match(host.textContent!,/39,6/);assert.match(host.textContent!,/70.000/);assert.match(host.textContent!,/Pozitif eşik hesaplanmadı/);
  assert.match(host.querySelector('[aria-label="Hesaplanan işlem"]')!.textContent!,/Plan miktarı · BTC0,001/);
  assert.equal(host.querySelector('.ticket-estimate'),null);
  const changed={...previewBotDraft,entry:'90001'};await act(async()=>render(true,true,changed));
  assert.doesNotMatch(host.textContent!,/39,6/);await tick(2000);assert.equal(actions.length,1);await calculate();assert.equal(actions.length,2);
  await act(async()=>render(false,true,changed));await tick(30000);assert.equal(actions.length,2);
  await act(async()=>render(true,false,changed));assert.doesNotMatch(host.textContent!,/39,6/);await tick(30000);assert.equal(actions.length,2);
  await act(async()=>render(true,true,changed));await tick(2000);await calculate();assert.equal(actions.length,3);
  assert.deepEqual(quotes,['80000','80000','80000']);
  fail=true;await tick(6000);assert.equal(actions.length,3);
  await tick(4000);await calculate();assert.match(host.textContent!,/test connection lost/);assert.match(host.textContent!,/39,6/);
  await tick(10000);assert.match(host.textContent!,/39,6/);assert.match(host.textContent!,/güncel piyasa fiyatı değildir/);
  await tick(45000);assert.doesNotMatch(host.textContent!,/39,6/);
  assert.ok(actions.every(a=>a==='ANALYZE_PLAN'));
 }finally{await act(async()=>root.unmount());t.mock.timers.reset();globalThis.fetch=original;dom.window.close();}
});

test('a below-minimum grid scenario shows its numbers together with execution constraints',async(t)=>{
 const dom=new JSDOM('<html><body><div id="root"></div></body></html>');
 Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true});
 const {createRoot}=await import('react-dom/client');const root=createRoot(document.getElementById('root')!),original=globalThis.fetch;
 const {defaultGrid}=await import('../src/trading/orderDraft');const actions:string[]=[];
 globalThis.fetch=async(_url,init)=>{
  actions.push(JSON.parse(String(init?.body)).action);
  return new Response(JSON.stringify({...analysisJob,result:{state:'SCENARIO',symbol:'BTCUSDT',observed_at:Date.now()/1000,calculated_at:Date.now()/1000,mark_time:Date.now()-20000,mark_price:'63500',requested_budget:'10',initial_margin:'1',notional_ceiling:'10',fee_reserve:'.02',theoretical:true,theoretical_quantity:'.0000714',rounded_quantity:'0',strategy:'GRID',constraints:['ACCOUNT_SETTINGS_MISMATCH','GRID_BUDGET_TOO_SMALL'],execution_authorized:false,order_sent:false}}));
 };
 try{
  t.mock.timers.enable({apis:['Date','setInterval'],now:Date.now()});
  await act(async()=>root.render(<BotPlanAnalytics {...sessionWork} draft={{...previewBotDraft,kind:'GRID',grid:{...defaultGrid,budget:'10'}}} active enabled/>));
  await act(async()=>document.querySelector('button')!.click());
  const metric=(label:string)=>[...document.querySelectorAll('dl>div')].find(e=>e.querySelector('dt')?.textContent?.startsWith(label))?.querySelector('dd')?.textContent;
  assert.match(document.body.textContent!,/güncel piyasa fiyatı değildir/);assert.equal(metric('Başlangıç teminatı'),'1');assert.equal(metric('Lot adımına göre miktar'),'0');
  assert.match(document.body.textContent!,/Bu değerler teoriktir/);assert.match(document.body.textContent!,/her hücrenin/);
  assert.deepEqual(actions,['ANALYZE_PLAN']);
 }finally{await act(async()=>root.unmount());globalThis.fetch=original;t.mock.timers.reset();dom.window.close();}
});

test('account settings copy is explicit, freshness gated and never changes the account',async(t)=>{
 const dom=new JSDOM('<html><body><div id="root"></div></body></html>');
 Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true});
 const {createRoot}=await import('react-dom/client');const host=document.getElementById('root')!,root=createRoot(host),original=globalThis.fetch;
 const actions:string[]=[],copies:unknown[]=[];let disconnected=false;
 globalThis.fetch=async(_url,init)=>{
  actions.push(JSON.parse(String(init?.body)).action);
  if(disconnected)throw Error('offline');
  return new Response(JSON.stringify({...analysisJob,result:{state:'SCENARIO',symbol:'BTCUSDT',observed_at:Date.now()/1000,mark_time:Date.now(),mark_price:'80000',account_leverage:20,account_margin:'CROSSED',account_position_mode:'one-way',notional_ceiling:'384.65',risk_notional_limit:'100',constraints:['ACCOUNT_SETTINGS_MISMATCH','NOTIONAL_LIMIT'],execution_authorized:false,order_sent:false}}));
 };
 try{
  t.mock.timers.enable({apis:['Date','setInterval'],now:Date.now()});
  await act(async()=>root.render(<BotPlanAnalytics {...sessionWork} draft={previewBotDraft} active enabled onApplyAccountSettings={v=>copies.push(v)}/>));
  await act(async()=>host.querySelector('button')!.click());
  const button=()=>[...host.querySelectorAll('button')].find(b=>b.textContent==='Hesaptaki ayarları taslağa aktar')!;
  const metric=(name:string)=>[...host.querySelectorAll('dt')].find(el=>el.textContent?.startsWith(name))?.nextElementSibling?.textContent;
  assert.match(host.textContent!,/20x · CROSSED · one-way/);assert.equal(copies.length,0);
  assert.equal(metric('Planın hesaplanan nominali'),'384,65');
  assert.equal(metric('Sunucunun nominal risk tavanı'),'100');
  assert.match(host.textContent!,/Plan sunucunun nominal risk tavanını aşıyor/);
  assert.equal(host.querySelector('.bot-warning')?.closest('details'),null);
  await act(async()=>button().click());assert.deepEqual(copies,[{leverage:20,margin:'CROSSED',positionMode:'one-way'}]);
  disconnected=true;await act(async()=>{t.mock.timers.tick(16000);});
  assert.ok(button().disabled);await act(async()=>button().click());assert.equal(copies.length,1);
  await act(async()=>{t.mock.timers.tick(45000);});
  assert.doesNotMatch(host.textContent!,/20x · CROSSED|nominal risk tavanını aşıyor/);
  assert.equal(metric('Sunucunun nominal risk tavanı'),'—');
  assert.ok(actions.every(a=>a==='ANALYZE_PLAN'));
 }finally{await act(async()=>root.unmount());globalThis.fetch=original;t.mock.timers.reset();dom.window.close();}
});

test('an analytics response from retired session work is discarded',async(t)=>{
 const dom=new JSDOM('<html><body><div id="root"></div></body></html>');
 Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true});
 const {createRoot}=await import('react-dom/client');
 const host=document.getElementById('root')!,root=createRoot(host),original=globalThis.fetch;
 const previous = new AbortController();
 let finish: (response: Response) => void = () => assert.fail('Analytics request did not start');
 globalThis.fetch=async(_url,init)=>{
  assert.equal(new Headers(init?.headers).get('X-Agentrader-Session-Owner'),'previous-owner');
  return new Promise(resolve=>{finish=resolve;});
 };
 try{
  t.mock.timers.enable({apis:['Date','setInterval'],now:Date.now()});
  await act(async()=>root.render(<BotPlanAnalytics draft={previewBotDraft} active enabled owner="previous-owner" signal={previous.signal}/>));
  await act(async()=>host.querySelector('button')!.click());
  previous.abort();
  await act(async()=>finish(Response.json({...analysisJob,result:{
   state:'READY',symbol:'BTCUSDT',observed_at:Date.now()/1000,mark_time:Date.now(),mark_price:'951.75',strategy:'SINGLE',
  }})));
  assert.doesNotMatch(host.textContent!,/951,75/);
 }finally{await act(async()=>root.unmount());globalThis.fetch=original;t.mock.timers.reset();dom.window.close();}
});

test('a rejected or incomplete nominal draft retains only independently priced outcomes',async()=>{
 const {renderToStaticMarkup}=await import('react-dom/server');
 const {default:TicketEstimate}=await import('../src/trading/TicketEstimate');
 const {defaultExecution}=await import('../src/trading/orderDraft');
 const draft={...previewBotDraft,amount:'4000',entry:'',stop:'40000',target:'',orderType:'MARKET' as const,
  execution:{...defaultExecution,leverage:'80',margin:'CROSSED' as const}};
 const render=(d=draft,mark?:string)=>new JSDOM(renderToStaticMarkup(<TicketEstimate draft={d} mark={mark}/>)).window.document.body.textContent!;
 assert.match(render(),/50,00 USDT/);
 assert.doesNotMatch(render(),/Stopta teorik|Lot yuvarlaması öncesi/);
 assert.match(render(draft,'46666.50'),/-571,42 USDT/);
 assert.match(render({...draft,stop:'',target:'50000'},'46666.50'),/Hedefte teorik brüt kâr/);
 assert.doesNotMatch(render({...draft,stop:'',target:'50000'},'46666.50'),/Stopta teorik/);
 const paper=(sizing:'MARGIN'|'MAX_LOSS')=>new JSDOM(renderToStaticMarkup(<TicketEstimate draft={{...draft,sizing,amount:'50'}} mark="50000"/>)).window.document.body.textContent!;
 assert.match(paper('MARGIN'),/4.000,00 USDT/);
 assert.match(paper('MAX_LOSS'),/250,00 USDT/);
 const insufficient=renderToStaticMarkup(<TicketEstimate draft={draft} mark="50000" balance="49.99"/>);
 assert.match(insufficient,/kullanılabilir bakiyeyi aşıyor/);
 assert.match(render({...draft,side:'Short',stop:'48000',target:'40000'},'46666.50'),/Brüt getiri \/ risk/);
});

test('fixed limit quantity and balance share use the existing USDT plan contract',async()=>{
 const {draftForServer}=await import('../src/trading/botApi');
 const {updateBotDraft,marginShare}=await import('../src/trading/orderDraft');
 const {draftValidation}=await import('../src/trading/orderValidation');
 const input={...previewBotDraft,entry:'90000.1',amount:'0.0007',sizing:'QUANTITY' as const,
  source:{drawingId:'d',revision:2,workspace:'w'}};
 const server=draftForServer(input);
 assert.equal(server.sizing,'NOTIONAL');
 assert.equal(server.amount,'63.00007');
 assert.deepEqual(server.source,input.source);
 assert.ok(draftValidation(input,'1').message);
 assert.equal(draftValidation(input,'0.1').message,'');
 assert.equal(marginShare('830.20',25),'207.55');
 assert.equal(marginShare('0.00000001',10),'0.000000001');
 for(const value of ['','0','-2','NaN']) assert.equal(marginShare(value,25),null);
 for(const patch of [{symbol:'ETHUSDT'},{orderType:'MARKET' as const},{sizing:'MARGIN' as const}])
  assert.equal(updateBotDraft(input,patch).amount,'');
 assert.equal(updateBotDraft({...input,targets:[{price:input.target,percent:'100'}]},{target:''}).targets![0].price,'');
});

test('analysis and preview serialize the visible stop after a protection dependency changes',async()=>{
 const {draftForServer}=await import('../src/trading/botApi');
 const {defaultExecution}=await import('../src/trading/orderDraft');
 const disabled={...previewBotDraft,stopEnabled:false};
 for (const patch of [{execution:{...defaultExecution,margin:'CROSSED' as const}},
   {sizing:'MAX_LOSS' as const},{trailing:{activation:'90000',distance:'50',step:'5',nativeStop:false}},{breakEven:'1'}]) {
  assert.equal(draftForServer({...disabled,...patch}).stopEnabled,true);
 }
 assert.equal(draftForServer(disabled).stopEnabled,false);
 assert.equal(disabled.stopEnabled,false);
});

test('Mark stream is display-only, isolates symbols and closes on hide',async()=>{
 const {useMarkStream,readMark}=await import('../src/trading/markStream');
 const now=Date.now();
 const frame={type:'MARK_PRICE',symbol:'ETHUSDT',price:'1450.25',time:now};
 const packet=JSON.stringify({...frame,time:now+1200,stream_started_at:now+1300});
 assert.equal(readMark(packet,'ETHUSDT',now,now-200)?.observed_at,(now-300)/1000);
 assert.equal(readMark(packet,'ETHUSDT',now+15000,now-200),null);
 assert.equal(readMark(packet,'ETHUSDT',now,now+1),null);
 for(const delta of [{price:'0'},{symbol:'BTCUSDT'},{type:'kline'},{time:now-15001},{time:now+1}]){
  assert.equal(readMark(JSON.stringify({...frame,...delta}),'ETHUSDT',now),null);
 }
 const dom=new JSDOM('<div id="root"></div>',{url:'https://test.invalid',pretendToBeVisual:true});
 Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true});
 const {createRoot}=await import('react-dom/client');
 const host=document.getElementById('root')!,root=createRoot(host);
 const prev=globalThis.WebSocket;
 const clients:Socket[]=[];
 class Socket {
  closed=false;
  onmessage?: (e:{data:string})=>void;
  constructor(public url:string){clients.push(this);}
  close(){this.closed=true;}
  sendFrame(){
    const stamp=Date.now()+1200;
    this.onmessage?.({data:JSON.stringify({...frame,time:stamp,stream_started_at:stamp+50})});
  }
 }
 globalThis.WebSocket=Socket as unknown as typeof WebSocket;
 function View({symbol}:{symbol:string}){return <span>{useMarkStream(symbol,true)?.price??'waiting'}</span>;}
 try{
  await act(async()=>root.render(<View symbol="ETHUSDT"/>));
  assert.match(clients[0].url,/^wss:.*market-stream.*price_type=MARK_PRICE/);
  await act(async()=>clients[0].sendFrame());assert.equal(host.textContent,'1450.25');
  await act(async()=>root.render(<View symbol="BTCUSDT"/>));assert.ok(clients[0].closed);
  await act(async()=>clients[0].sendFrame());assert.equal(host.textContent,'waiting');
  Object.defineProperty(document,'visibilityState',{value:'hidden'});
  await act(async()=>{document.dispatchEvent(new dom.window.Event('visibilitychange'));});
  assert.ok(clients[1].closed);assert.equal(clients.length,2);
 }finally{await act(async()=>root.unmount());globalThis.WebSocket=prev;dom.window.close();}
});
