import {mkdir} from 'node:fs/promises';
import {fixturePacket, fixtureResponse, launchChrome} from './demo_browser_fixture.mts';
import {defaultVwapIndicators} from '../../frontend/src/indicators/indicatorConfig.ts';
import {defaultChartView} from '../../frontend/src/chart/chartProfiles.ts';

export async function alertBrowser(report: string, multiplePages = false) {
  const dpr = process.argv.includes('--dpr2');
  const logMode = process.argv.includes('--log');
  const suffix = (dpr ? '-dpr2' : '') + (logMode ? '-log' : '');
  const reportDir = new URL(`../../reports/${report}${suffix}/`, import.meta.url);
  await mkdir(reportDir, {recursive:true});
  const browser = await launchChrome();
  const context = await browser.newContext({viewport:{width:1440,height:1000},deviceScaleFactor:dpr ? 2 : 1});
  const page = await context.newPage();
  const target = multiplePages ? context : page;
  const errors:string[] = [], alertItems:any[] = [];
  const alertEvents:any[] = multiplePages
    ? [{id:'old',name:'Old history',symbol:'BTCUSDT',close:'99',message:'',candle_time:1800057600,created_at:1}]
    : [];
  let socket:any;
  if(logMode)await page.addInitScript(()=>localStorage.setItem('agentrader.chartView',JSON.stringify({schema:'chart-view/1',price_scale:'LOG'})));
  const market={symbol:'BTCUSDT',base_asset:'BTC',quote_asset:'USDT',tick_size:'0.1',contract_type:'PERPETUAL'};
  const rows=Array.from({length:300},(_,i)=>({time:1800000000+i*900,open:100+i*.1,high:110+i*.1,low:90+i*.1,close:105+i*.1,volume:10+i,quote_volume:1000,close_time:(1800000000+(i+1)*900)*1000-1,closed:i<299}));
  const packet=()=>fixturePacket({type:'snapshot',symbol:'BTCUSDT',interval:'15m',generation:1,sequence:1,status:'LIVE',received_at:Date.now(),candles:rows,market});
  page.on('pageerror',(e:Error)=>errors.push(e.message));
  await target.routeWebSocket('**/api/market-stream*',(ws:any)=>{socket=ws;ws.send(JSON.stringify(packet()));});
  await target.route('**/api/**',async(route:any)=>{
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    const body = method === 'GET' ? null : request.postDataJSON();
    if (path === '/api/diagnostics/client-errors' && method === 'POST' &&
        body?.action === 'PRICE_ALERT' && body.reason === 'INPUT_INVALID') {
      return route.fulfill({status:204});
    }

    let response:any;
    if (path === '/api/alerts' && method === 'GET') {
      response = {schema:'price-alerts/1', alerts:alertItems, events:alertEvents, order_authority:false};
    } else if (path === '/api/alerts' && method === 'POST') {
      response = {id:'test-alert', revision:1, definition:body.definition, state:'ACTIVE', readiness:'WAITING_DATA'};
      alertItems.push(response);
    } else if (path.startsWith('/api/alerts/')) {
      const alert = alertItems.find(a => a.id === path.split('/')[3]);
      if (!alert) throw Error('Unknown alert');
      if (method === 'PUT') {
        alert.definition = body.definition;
        alert.revision++;
        response = alert;
      } else {
        if (body.action === 'delete') alertItems.splice(alertItems.indexOf(alert), 1);
        else {
          alert.state = body.action === 'pause' ? 'PAUSED' : 'ACTIVE';
          alert.revision++;
        }
        response = {ok:true};
      }
    } else if (path === '/api/workspaces/main' && (method === 'GET' ||
               (method === 'PUT' && body.preferences?.symbol === 'BTCUSDT' && body.preferences.interval === '15m'))) {
      response = {revision:0, preferences:{symbol:'BTCUSDT', interval:'15m'}};
    } else if (method !== 'GET') throw Error('Unexpected write ' + path);
    else if(path==='/api/markets')response={markets:[market]};
    else if(path==='/api/workspaces/main/profile')response={workspace_id:'main',revision:0,body:{schema:'chart-profile/1',view:defaultChartView(),drawing_defaults:{}}};
    else if(path==='/api/workspaces/main/indicators')response={schema:'chart-indicators/4',workspace_id:'main',revision:0,indicators:defaultVwapIndicators()};
    else if(path==='/api/candles')response={candles:[],has_more:false};
    else if (path === '/api/workspaces/main/drawings') response = {drawings:[]};
    else throw Error('Unexpected API ' + path);
    await route.fulfill({json:fixtureResponse(request.url(), response)});
  });
  const heartbeat = () => socket?.send(JSON.stringify(packet()));
  return {browser,context,page,reportDir,errors,alertItems,alertEvents,heartbeat};
}
