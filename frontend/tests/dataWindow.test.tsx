import {defaultVwapIndicators} from '../src/indicators/indicatorConfig';
import {formatIndicator} from '../src/indicators/indicatorFormat';
import {indicatorOutputs} from '../src/indicators/series';
import vwapFixture from './fixtures/vwap-parity.json';
import {defaultFullIndicators,type IndicatorConfig} from '../src/indicators/indicatorConfig';
import multiFixture from './fixtures/g05-multi-parity.json';
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {act} from 'react';
import {JSDOM} from 'jsdom';
import type {IChartApi,ISeriesApi,MouseEventParams,Time} from 'lightweight-charts';
import DataWindow from '../src/chart/DataWindow.tsx';
import {displayValue,marketReadiness} from '../src/chart/chartReadiness.ts';
import {initialState,type Candle,type ChartState} from '../src/types.ts';
const dom=new JSDOM('<body></body>',{url:'http://localhost'});Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true});
const {createRoot}=await import('react-dom/client');
const row=(time=1800000000,close=100):Candle=>({time,open:100,high:110,low:90,close,volume:0,quote_volume:0,close_time:time*1000+899999,closed:false});
const view=(rows=[row()],status='LIVE'):ChartState=>({...initialState('BTCUSDT','15m'),candles:rows,status,received_at:1800000000000});
test('readiness rejects old context, empty LIVE and blocked proof independently of transport',()=>{assert.equal(marketReadiness(view(),'ETHUSDT','15m').rows.length,0);assert.equal(marketReadiness(view(),'ETHUSDT','15m').fresh,false);assert.equal(marketReadiness(view([]),'BTCUSDT','15m').status,'EMPTY');assert.equal(marketReadiness({...view(),data_proof:{state:'BLOCKED',blocked_reasons:['GRID_GAP']} as ChartState['data_proof']},'BTCUSDT','15m').status,'GAP');});
test('display zero is distinct from unavailable; render failure is not inspectable',()=>{assert.equal(displayValue(0,3),'0,000');assert.equal(displayValue(undefined),'—');assert.equal(displayValue(NaN),'—');assert.equal(marketReadiness(view([row()],'RENDER_ERROR'),'BTCUSDT','15m').inspectable,false);assert.equal(marketReadiness(view([row()],'STALE'),'BTCUSDT','15m').inspectable,true);});
async function fixture(){const host=document.createElement('div');document.body.append(host);const root=createRoot(host);let handler:((e:MouseEventParams<Time>)=>void)|null=null;const chart={subscribeCrosshairMove:(f:typeof handler)=>handler=f,unsubscribeCrosshairMove:(f:typeof handler)=>{if(f===handler)handler=null;}} as unknown as IChartApi;const series={} as ISeriesApi<'Candlestick'>;const render=async(state=view(),key='BTCUSDT:15m',symbol='BTCUSDT',enabled=false,configs?:IndicatorConfig[],onAnchor?:(row:Candle)=>void)=>{await act(async()=>root.render(<DataWindow key={key} symbol={symbol} interval="15m" view={state} chart={chart} series={series} tick={.25} showEma={enabled} showRsi={enabled} indicators={configs} onSetVwapAnchor={onAnchor} drawings={{loading:false,busy:false,showSaving:false,message:'',retryable:false,count:0}} history={{busy:false,error:false}} onRefreshDrawings={()=>{}}/>));};const click=async(text:string)=>{const b=[...host.querySelectorAll('button')].find(x=>x.textContent===text)!;await act(async()=>b.click());};const emit=async(c:Candle|null=row())=>{await act(async()=>handler?.({time:c?.time,point:c?{x:10,y:10}:undefined,seriesData:new Map(c?[[series,c]]:[])} as unknown as MouseEventParams<Time>));};await render();return {host,render,click,emit,handler:()=>handler,close:async()=>{await act(async()=>root.unmount());host.remove();}};}
test('data window shows latest OHLCV, real zero and inactive indicators separately',async()=>{const f=await fixture();try{assert.match(f.host.textContent!,/Son mum/);assert.match(f.host.textContent!,/Hacim0,000/);assert.match(f.host.textContent!,/EMA 20 · CLOSEKapalı/);assert.match(f.host.textContent!,/0 çizim hazır/);}finally{await f.close();}});
test('crosshair selection pins across pointer exit and updates selected timestamp without following other bars',async()=>{const f=await fixture();try{const a=row(),b=row(1800000900,105);await f.render(view([a,b]));await f.click('İmleci izle');await f.emit(a);await f.emit(null);await f.click('Sabitle');await f.emit(b);assert.match(f.host.textContent!,/Sabitlenen mum/);await f.render(view([{...a,close:101},b]));assert.equal(f.host.querySelector('[aria-label="Mum değerleri"] div:nth-child(4) dd')!.textContent,'101,00');}finally{await f.close();}});
test('context remount and queued old handler cannot label new market or retain a pinned selection',async()=>{const f=await fixture();try{await f.click('İmleci izle');await f.emit();await f.click('Sabitle');const old=f.handler();await f.render({...view([]),symbol:'ETHUSDT'},'ETHUSDT:15m','ETHUSDT');await act(async()=>old?.({time:row().time,seriesData:new Map()} as unknown as MouseEventParams<Time>));assert.match(f.host.textContent!,/ETHUSDT/);assert.equal(f.host.querySelector('[data-selection-mode]')!.getAttribute('data-selection-mode'),'latest');assert.equal(f.host.querySelector('[aria-label="Mum değerleri"] dd')!.textContent,'—');}finally{await f.close();}});
test('warmup, stale and render error produce distinct output reasons rather than zero or fresh data',async()=>{const f=await fixture();try{await f.render(view([row()]),'BTCUSDT:15m','BTCUSDT',true);assert.match(f.host.textContent!,/EMA 20 · CLOSEYetersiz geçmiş/);await f.render(view([row()],'STALE'));assert.match(f.host.textContent!,/güncel olduğu doğrulanmadı/);await f.render(view([row()],'RENDER_ERROR'),'BTCUSDT:15m','BTCUSDT',true);assert.match(f.host.textContent!,/Grafik güncellenemedi/);assert.match(f.host.textContent!,/EMA 20 · CLOSEKullanılamıyor/);assert.equal(f.host.querySelector('[aria-label="Mum değerleri"] dd')!.textContent,'—');}finally{await f.close();}});

test('negative BB offset reports missing selected value independently of warmup',async()=>{const f=await fixture();try{const configs=defaultFullIndicators();configs[6].enabled=true;configs[6].params!.offset=-2;await f.render(view(multiFixture.rows as Candle[]),'BTCUSDT:15m','BTCUSDT',false,configs);assert.equal(f.host.querySelector('[data-output-id="bb-main:basis"] dd')!.textContent,'Kaydırılmış aralıkta değer yok');assert.match(f.host.textContent!,/işlem sinyali değildir/);}finally{await f.close();}});
test('small ATR remains visible even when the instrument tick has coarse display precision',async()=>{
 const f=await fixture();try{
  const rows=(multiFixture.rows as Candle[]).map(r=>({...r,open:r.open*1e-8,high:r.high*1e-8,low:r.low*1e-8,close:r.close*1e-8}));
  const configs=defaultFullIndicators().map(c=>({...c,enabled:c.kind==='ATR'}));
  const config=configs.find(c=>c.kind==='ATR')!,value=indicatorOutputs(rows,config,'15m')[0].points.at(-1)!.value;
  await f.render(view(rows),'BTCUSDT:15m','BTCUSDT',false,configs);
  const shown=f.host.querySelector('[data-output-id="atr-main:value"] dd')!.textContent;
  assert.equal(shown,formatIndicator(value,'ATR',.25));assert.notEqual(shown,formatIndicator(0,'ATR',.25));
 }finally{await f.close();}
});

test('VWAP zero volume and missing anchor display explicit reasons and volume provenance',async()=>{const f=await fixture();try{const c=defaultVwapIndicators();c[7].enabled=true;c[8].enabled=true;await f.render(view(vwapFixture.datasets.zero.slice(0,1) as Candle[]),'BTCUSDT:15m','BTCUSDT',false,c);assert.equal(f.host.querySelector('[data-output-id="session-vwap:value"] dd')!.textContent,'Birikimli hacim sıfır');assert.equal(f.host.querySelector('[data-output-id="anchored-vwap:value"] dd')!.textContent,'Önce bir çapa mumu seç');assert.match(f.host.textContent!,/ham base hacmi/);assert.match(f.host.textContent!,/UTC 00:00/);}finally{await f.close();}});
test('selected base candle is passed to explicit anchored VWAP action',async()=>{const f=await fixture();try{let selected:Candle|undefined;const rows=vwapFixture.datasets.full as Candle[];await f.render(view(rows),'BTCUSDT:15m','BTCUSDT',false,defaultVwapIndicators(),row=>{selected=row;});await f.click('Seçili mumdan Anchored VWAP');assert.equal(selected!.time,rows.at(-1)!.time);}finally{await f.close();}});

for(const transport of ['LIVE','CONNECTING','SYNCING','RECONNECTING','STALE','ERROR','STOPPED','RENDER_ERROR'])for(const integrity of ['GAP','INVALID'] as const)test('readiness preserves '+transport+' independently of '+integrity+' history',()=>{
 const first=row(),rows=integrity==='GAP'?[first,row(first.time+1800)]:[{...first,close_time:first.close_time-1}];
 const ready=marketReadiness(view(rows,transport),'BTCUSDT','15m');
 assert.equal(ready.transportStatus,transport);
 assert.equal(ready.history.state,integrity);
 assert.equal(ready.status,transport==='LIVE'?(integrity==='GAP'?'GAP':'UNVERIFIED'):transport);
 assert.equal(ready.fresh,false);
 assert.equal(ready.renderError,transport==='RENDER_ERROR');
 assert.equal(ready.inspectable,transport!=='RENDER_ERROR');
 if(integrity==='GAP')assert.equal(ready.history.missing_bars,1);
});

test('repairing history never upgrades stale or failed transport to LIVE',()=>{
 for(const transport of ['STALE','RECONNECTING','ERROR','STOPPED']){
  const ready=marketReadiness(view([row()],transport),'BTCUSDT','15m');
  assert.equal(ready.history.state,'OK');assert.equal(ready.status,transport);assert.equal(ready.transportStatus,transport);assert.equal(ready.fresh,false);
 }
 const live=marketReadiness(view(),'BTCUSDT','15m');assert.equal(live.status,'LIVE');assert.equal(live.fresh,true);
});

test('data window displays transport and history integrity as separate readiness fields',async()=>{
 const f=await fixture();try{
  for(const transport of ['LIVE','RECONNECTING','STALE','ERROR','STOPPED'])for(const integrity of ['GAP','INVALID'] as const){
   const first=row(),rows=integrity==='GAP'?[first,row(first.time+1800)]:[{...first,close_time:first.close_time-1}];
   await f.render(view(rows,transport));
   const connection=f.host.querySelector('[data-readiness="market"] dd')!;
   const history=f.host.querySelector('[data-readiness="history"] dd')!;
   assert.equal(connection.getAttribute('data-state'),transport);
   assert.equal(history.getAttribute('data-state'),integrity);
   assert.equal(history.textContent,integrity==='GAP'?'Geçmişte 1 eksik mum':'Geçmiş zaman aralığı geçersiz');
   assert.equal(f.host.querySelector('[data-readiness="history-load"] dd')!.textContent,'Hazır');
  }
 }finally{await f.close();}
});
