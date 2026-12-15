import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {defaultVwapIndicators} from '../../frontend/src/indicators/indicatorConfig.ts';
import {defaultChartView} from '../../frontend/src/chart/chartProfiles.ts';
/** Synthetic UI fixtures only: preserve missing precision and no order authority. */
import {canonical,canonicalRow,sha256,steps} from '../../frontend/src/evidence.ts';
import {marketSource,marketEnvironment} from '../../frontend/src/marketEnvironment.ts';
export const fixtureIdentity={source:marketSource,environment:marketEnvironment,product:'USD-M',price_type:'LAST_PRICE'};
export function fixtureResponse(url:string,value:any){
 const u=new URL(url);
 if(u.pathname==='/api/markets')return {...fixtureIdentity,...value};
 if(u.pathname==='/api/candles')return {...fixtureIdentity,symbol:u.searchParams.get('symbol')??'BTCUSDT',interval:u.searchParams.get('interval')??'15m',...value};
 return value;
}
export function fixturePacket(input:any){
 const p={...fixtureIdentity,...input},rows=(p.candles??[]).slice(-499),step=steps[p.interval as keyof typeof steps],anchor=p.interval==='1w'?345600:0;
 p.stream_epoch??=sha256('fixture:'+p.symbol+':'+p.interval+':'+p.generation).slice(0,32);
 p.quality??={state:'OK',missing_bars:0};
 if(p.data_proof)return p;
 const valid=rows.length>0&&rows.every((r:any,i:number)=>(i===rows.length-1||r.closed)&&((r.time-anchor)%step+step)%step===0&&r.close_time===r.time*1000+step*1000-1&&(!i||r.time>rows[i-1].time));
 let missing=0,warmup=0,end=rows.length-1;
 for(let i=1;i<rows.length;i++)missing+=Math.max(0,Math.floor((rows[i].time-rows[i-1].time)/step)-1);
 if(end>=0&&!rows[end].closed)end--;
 for(;end>=0&&rows[end].closed;end--){if(warmup&&rows[end+1].time-rows[end].time!==step)break;warmup++;}
 const reasons=[];
 if(!rows.length)reasons.push('EMPTY_SNAPSHOT');if(!valid)reasons.push('INVALID_GRID');if(missing)reasons.push('GRID_GAP');
 if(p.quality.state!=='OK'||p.quality.missing_bars!==0)reasons.push('QUALITY_UNPROVEN');
 if(!rows.every((r:any)=>r.exact?.schema==='chart-exact-decimal/1'&&r.exact?.state==='VERIFIED')||p.market?.exact?.schema!=='chart-exact-decimal/1'||p.market?.exact?.state!=='VERIFIED')reasons.push('PRICE_PRECISION_UNPROVEN');
 if(p.market?.symbol!==p.symbol)reasons.push('MARKET_IDENTITY_UNPROVEN');
 const revision=Math.max(1,p.sequence),payload={schema:'chart-data-snapshot/1',...fixtureIdentity,symbol:p.symbol,interval:p.interval,stream_epoch:p.stream_epoch,generation:p.generation,data_revision:revision,market:p.market,quality:p.quality,rows:rows.map(canonicalRow)};
 p.data_proof={schema:'chart-data-proof/1',stream_epoch:p.stream_epoch,generation:p.generation,data_revision:revision,state:reasons.length?'BLOCKED':'VERIFIED',blocked_reasons:reasons,snapshot_hash:sha256(canonical(payload)),grid_hash:sha256(canonical({interval:p.interval,times:rows.map((r:any)=>r.time)})),first_time:rows[0]?.time??null,last_time:rows.at(-1)?.time??null,valid,missing_bars:missing,bar_count:rows.length,closed_count:rows.filter((r:any)=>r.closed).length,warmup_available_closed_bars:warmup,live_eligible:false,order_authority:false};
 return p;
}

export function launchChrome() {
  const {chromium} = createRequire(import.meta.url)('../../tools/rea/runtime/node_modules/playwright-core');
  return chromium.launch({channel:'chrome', headless:true});
}

export async function drawingBrowser({exactPrices = false} = {}) {
  const browser = await launchChrome();
  const page=await browser.newPage({viewport:{width:1440,height:1000},deviceScaleFactor:process.argv.includes('--dpr2')?2:1}),errors:string[]=[],writes:any[]=[],items:any[]=[];
  const logMode=process.argv.includes('--log');
  if(logMode)await page.addInitScript(()=>localStorage.setItem('agentrader.chartView',JSON.stringify({schema:'chart-view/1',price_scale:'LOG'})));
  // Synthetic decimal strings are the source of chart values in the live-readiness case.
  const precision = {schema:'chart-exact-decimal/1', state:'VERIFIED', provenance:'UPSTREAM_DECIMAL_TEXT'};
  const market = {symbol:'BTCUSDT', base_asset:'BTC', quote_asset:'USDT', tick_size:'0.1',
    contract_type:'PERPETUAL', ...(exactPrices ? {exact:{...precision, tick_size:'0.1'}} : {})};
  const rows = Array.from({length:300}, (_, i) => {
    const time = 1800000000 + i * 900;
    const base = {time, close_time:(time + 900)*1000 - 1, closed:i < 299};
    if (!exactPrices) return {...base, open:100+i*.1, high:110+i*.1, low:90+i*.1, close:105+i*.1,
      volume:10+i, quote_volume:1000};
    const decimal = (tenths:number) => (tenths/10).toFixed(1);
    const values = {open:decimal(1000+i), high:decimal(1100+i), low:decimal(900+i), close:decimal(1050+i),
      volume:String(10+i), quote_volume:decimal((1050+i)*(10+i))};
    const numbers = Object.fromEntries(Object.entries(values).map(([key,text]) => [key,Number(text)]));
    return {...base, ...numbers, exact:{...precision, ...values}};
  });
  let socket:any;
  const packet=()=>fixturePacket({type:'snapshot',symbol:'BTCUSDT',interval:'15m',generation:1,sequence:1,status:'LIVE',received_at:Date.now(),candles:rows,market});
  page.on('pageerror',(e:Error)=>errors.push(e.message));
  await page.routeWebSocket('**/api/market-stream*',(ws:any)=>{socket=ws;ws.send(JSON.stringify(packet()));});
  await page.route('**/api/**',async(route:any)=>{
   const path=new URL(route.request().url()).pathname,method=route.request().method(),body=method==='GET'?null:route.request().postDataJSON();
   let response:any;
   if(path==='/api/alerts'&&method==='GET')response={schema:'price-alerts/1',alerts:[],events:[],order_authority:false};
   else if(path==='/api/markets')response={markets:[market]};
   else if(path==='/api/workspaces/main/profile')response={workspace_id:'main',revision:0,body:{schema:'chart-profile/1',view:defaultChartView(),drawing_defaults:{}}};
   else if(path==='/api/workspaces/main/indicators')response={schema:'chart-indicators/4',workspace_id:'main',revision:0,indicators:defaultVwapIndicators()};
   else if(path==='/api/workspaces/main')response={revision:0,preferences:{symbol:'BTCUSDT',interval:'15m'}};
   else if(path==='/api/candles')response={candles:[],has_more:false};
   else if(path==='/api/workspaces/main/drawings'){
    if(method==='GET')response={drawings:items.filter(d=>!d.deleted)};
    else{const d={drawing_id:'test-'+(items.length+1),workspace_id:'main',revision:1,deleted:false,updated_at:0,geometry:body.geometry};items.push(d);writes.push(body);response=d;}
   }else if(path.startsWith('/api/drawings/')){
    const d=items.find(d=>d.drawing_id===path.split('/').at(-1));assert(d);Object.assign(d,{revision:d.revision+1,...(method==='DELETE'?{deleted:true}:{geometry:body.geometry,deleted:false})});writes.push(body);response={...d};
   }else if(path==='/api/workspaces/main/drawing-operations'){
    const drawings=body.operations.map((o:any)=>{let d=items.find(d=>d.drawing_id===o.drawing_id);if(!d){d={drawing_id:'test-'+(items.length+1),workspace_id:'main',revision:0,updated_at:0};items.push(d);}Object.assign(d,{revision:d.revision+1,geometry:o.geometry,management:o.management,deleted:o.deleted});return {...d};});writes.push(body);response={drawings};
   }else throw Error('Unexpected API '+path);
   await route.fulfill({json:fixtureResponse(route.request().url(),response)});
  });
  const frame=()=>page.waitForTimeout(100);
  const choose=async(name:string,group?:string)=>{if(group)await page.getByLabel(group,{exact:true}).click();await page.locator('.drawing-tools').getByRole('button',{name,exact:true}).click();await page.waitForTimeout(550);};
  const point=async(x=.35,y=.42)=>{const host=await page.locator('.chart-host').boundingBox(),overlay=await page.locator('svg.drawings-overlay').first().boundingBox();return {x:host!.x+overlay!.width*x,y:host!.y+overlay!.height*y};};
  const pulse = () => socket?.send(JSON.stringify(packet()));
  return {browser,page,errors,writes,items,frame,choose,point,pulse,logMode};
}
