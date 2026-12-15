import {useEffect,useState} from 'react';
import type {BotSnapshot} from './botApi';

type Mark = NonNullable<BotSnapshot['mark']>;

export function readMark(raw:string,symbol:string,now:number,requestedAt?:number):Mark|null {
  let value;
  try { value=JSON.parse(raw); } catch { return null; }
  if (value?.type!=='MARK_PRICE'||value.symbol!==symbol||!Number.isSafeInteger(value.time)||
      typeof value.price!=='string'||value.price.length>40||
      !/^\d+(?:\.\d+)?$/.test(value.price)||!(Number(value.price)>0)) return null;
  // The server accepts after we connect. Counting the entire handshake as
  // latency gives an upper bound on event age, independent of clock offset.
  let observed=value.time;
  if(requestedAt!==undefined && value.stream_started_at!==undefined) {
    if(!Number.isSafeInteger(value.stream_started_at)||requestedAt>now)return null;
    observed=requestedAt+(value.time-value.stream_started_at);
  }
  if(observed>now||now-observed>15000)return null;
  return {symbol,price:value.price,time:value.time,observed_at:observed/1000};
}

export function useMarkStream(symbol:string,enabled:boolean) {
  const [quote,setQuote]=useState<Mark|null>(null);
  useEffect(()=>{
    setQuote(null);
    if (!enabled||typeof WebSocket==='undefined'||!/^([A-Z0-9]{2,20})USDT$/.test(symbol)) return;
    let socket:WebSocket|undefined, delay=2000, last=0;
    let retry:ReturnType<typeof setTimeout>, expiry:ReturnType<typeof setTimeout>;
    function stop() {
      clearTimeout(retry);clearTimeout(expiry);
      const old=socket; socket=undefined;
      old?.close();
    }
    function reconnect() {
      stop();
      retry=setTimeout(connect,delay);
      delay=Math.min(delay*2,30000);
    }
    function connect() {
      if (document.visibilityState==='hidden') return;
      const url=new URL('/api/market-stream',window.location.href);
      url.protocol=url.protocol==='https:'?'wss:':'ws:';
      url.search=new URLSearchParams({symbol,price_type:'MARK_PRICE'}).toString();
      const requestedAt=Date.now();
      try { socket=new WebSocket(url.toString()); } catch { reconnect(); return; }
      const current=socket;
      expiry=setTimeout(reconnect,16000);
      current.onmessage=event=>{
        if (current!==socket) return;
        const mark=readMark(event.data,symbol,Date.now(),requestedAt);
        if (!mark||mark.time<=last) return;
        last=mark.time;delay=2000;setQuote(mark);
        clearTimeout(expiry);
        expiry=setTimeout(()=>{setQuote(null);reconnect();},Math.max(1,mark.observed_at*1000+15001-Date.now()));
      };
      current.onclose=event=>{
        if(current!==socket)return;
        setQuote(null);
        if(event.code===1008)stop();else reconnect();
      };
    }
    function visibility(){stop();setQuote(null);connect();}
    connect();
    document.addEventListener('visibilitychange',visibility);
    return ()=>{document.removeEventListener('visibilitychange',visibility);stop();};
  },[symbol,enabled]);
  return enabled&&quote?.symbol===symbol?quote:null;
}

export function ChartMark({symbol}:{symbol:string}) {
  const mark=useMarkStream(symbol,true);
  return <small>Mark {mark?Number(mark.price).toLocaleString('tr-TR',{maximumFractionDigits:12}):'—'}</small>;
}
