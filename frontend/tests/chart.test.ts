import {test} from 'node:test';
import assert from 'node:assert/strict';
import {initialState,applyPacket,mergeHistory,type Candle,type Packet} from '../src/types.ts';
import {timeToLogical,roundPrice,pricePrecision} from '../src/drawings/model.ts';
const c=(time:number,closed=false):Candle=>({time,open:100,high:110,low:90,close:105,volume:10,quote_volume:1050,close_time:time*1000+899999,closed});
const packet=(overrides:Partial<Packet>={}):Packet=>({type:'snapshot',symbol:'BTCUSDT',interval:'15m',status:'LIVE',sequence:1,generation:1,received_at:1,candles:[c(1800000000)],...overrides});
test('interleaved corrections retain untouched bars and enforce the rolling limit', () => {
  const rows = Array.from({length: 4000}, (_, i) => c(1800000000 + i * 900));
  const state = applyPacket(initialState('BTCUSDT', '15m'), packet({candles: rows}));
  const tail = [c(rows[1].time, true), c(rows[2].time + 60), c(rows[3999].time + 900)];
  const next = applyPacket(state, packet({type: 'update', sequence: 2, tail}));
  assert.deepEqual(next.candles, [rows[2], tail[1], ...rows.slice(3), tail[2]]);
  assert.equal(state.candles[1].closed, false);
});
test('old symbol and timeframe responses never enter current chart',()=>{
 const source = packet();
 for (const target of [initialState('ETHUSDT','4h'),initialState('ETHUSDT','15m'),initialState('BTCUSDT','4h')]) {
   assert.equal(applyPacket(target, source), target);
 }
 assert.deepEqual(applyPacket(initialState('BTCUSDT','15m'), source).candles, source.candles);
});
test('stale generations and out-of-order packets cannot overwrite data',()=>{const s=applyPacket(initialState('BTCUSDT','15m'),packet({sequence:10}));assert.equal(applyPacket(s,packet({sequence:9})),s);assert.equal(applyPacket(s,packet({generation:0,sequence:100})),s);});
test('two-bar tail retains final close when next bar arrives in the same UI update',()=>{const s=applyPacket(initialState('BTCUSDT','15m'),packet());const next=applyPacket(s,packet({type:'update',sequence:2,tail:[c(1800000000,true),c(1800000900)]}));assert.deepEqual(next.candles,[c(1800000000,true),c(1800000900)]);});
test('closed bar cannot be reopened by delayed update',()=>{const s=applyPacket(initialState('BTCUSDT','15m'),packet({candles:[c(1800000000,true)]}));assert.equal(applyPacket(s,packet({type:'update',sequence:2,candle:c(1800000000)})),s);});
test('reconnect snapshot replaces tail but keeps explicitly loaded older history',()=>{let s=applyPacket(initialState('BTCUSDT','15m'),packet());s={...s,candles:[c(1799999100,true),...s.candles]};const next=applyPacket(s,packet({generation:2,candles:[{...c(1800000000),close:106}]}));assert.deepEqual(next.candles,[c(1799999100,true),{...c(1800000000),close:106}]);});
test('history does not replace a newer live candle at same timestamp',()=>{const merged=mergeHistory([{...c(1800000000),close:108}],[c(1799999100,true),c(1800000000)]);assert.deepEqual(merged,[c(1799999100,true),{...c(1800000000),close:108}]);});
test('invalid numeric candles are rejected',()=>{
 const state = initialState('BTCUSDT','15m');
 for (const invalid of [{high:NaN},{close:Infinity},{volume:-1},{low:106},{close_time:1}]) {
   assert.equal(applyPacket(state,packet({candles:[{...c(1800000000),...invalid}]})),state);
 }
});
test('absolute zone times project correctly after timeframe changes',()=>{const time=1800000450;assert.equal(timeToLogical([c(1800000000),c(1800000900)],time),.5);assert.equal(timeToLogical([c(1800000000),c(1800014400)],time),.03125);});
test('non-power-of-ten tick sizes preserve executable decimal precision',()=>{assert.equal(pricePrecision(.25),2);assert.equal(roundPrice(100.26,.25),'100.25');assert.equal(roundPrice(.0000123,.0000001),'0.0000123');});

import {ema,rsi,magnetPrice} from '../src/indicators/series.ts';
import {createCoalescedTask} from '../src/vendor/lwc-toolkit/coalesced-task.ts';
import {ProjectionPrimitive} from '../src/drawings/ProjectionPrimitive.ts';
import type {SeriesAttachedParameter,Time} from 'lightweight-charts';
test('EMA seeds with SMA and recalculates changed live close without duplicate times',()=>{const rows=[1,2,3,4,5].map((close,i)=>({...c(1000+i*900),close}));assert.deepEqual(ema(rows,3).map(p=>p.value),[2,3,4]);rows[4].close=7;assert.deepEqual(ema(rows,3).map(p=>p.value),[2,3,5]);assert.deepEqual(ema(rows.slice(0,2),3),[]);});
test('Wilder RSI has warmup, flat, all-gain and all-loss behavior',()=>{const rows=Array.from({length:16},(_,i)=>({...c(1000+i*900),close:i+1}));assert.deepEqual(rsi(rows.slice(0,14)),[]);assert.equal(rsi(rows)[0].value,100);assert.equal(rsi(rows.map(r=>({...r,close:20-r.close})))[0].value,0);assert.equal(rsi(rows.map(r=>({...r,close:10})))[0].value,50);const mixed=[44.34,44.09,44.15,43.61,44.33,44.83,45.1,45.42,45.84,46.08,45.89,46.03,45.61,46.28,46.28,46].map((close,i)=>({...c(1000+i),close}));assert.ok(Math.abs(rsi(mixed)[0].value-70.464135)<.00001);assert.ok(Math.abs(rsi(mixed)[1].value-66.249619)<.00001);});
test('magnet chooses closest OHLC only within screen tolerance',()=>{assert.equal(magnetPrice(c(1000),107,p=>p,109),110);assert.equal(magnetPrice(c(1000),150,p=>p,150),150);assert.equal(magnetPrice(undefined,150,p=>p,150),150);});
test('binary projection matches original interpolation across gaps and outside history',()=>{const rows=[c(1000),c(1900),c(3700),c(4600)];assert.equal(timeToLogical([],1000),null);assert.equal(timeToLogical([rows[0]],1900),1);for(const time of [100,1000,1450,1900,2800,3700,4600,5500]){let i=0;while(i<rows.length-2&&rows[i+1].time<time)i++;assert.equal(timeToLogical(rows,time),i+(time-rows[i].time)/(rows[i+1].time-rows[i].time));}});
test('official scheduler coalesces bursts and cancels disposed owner',()=>{let count=0;const callbacks:(()=>void)[]=[];const task=createCoalescedTask(()=>count++,f=>callbacks.push(f));for(let i=0;i<200;i++)task.schedule();assert.equal(callbacks.length,1);callbacks.shift()!();assert.equal(count,1);task.schedule();task.cancel();callbacks.shift()!();assert.equal(count,1);assert.equal(task.pending(),false);});
test('native primitive projects once per burst and never repeats while idle or after detach',async()=>{let projected=0,invalidated=0;const primitive=new ProjectionPrimitive(()=>projected++);primitive.attached({requestUpdate:()=>invalidated++} as unknown as SeriesAttachedParameter<Time>);assert.equal(invalidated,1);for(let i=0;i<200;i++)primitive.updateAllViews();await Promise.resolve();assert.equal(projected,1);await Promise.resolve();assert.equal(projected,1);primitive.updateAllViews();primitive.detached();await Promise.resolve();assert.equal(projected,1);primitive.invalidate();assert.equal(invalidated,1);});

import {lockChartInteraction} from '../src/interaction.ts';
import type {IChartApi} from 'lightweight-charts';
test('drag lock restores custom gestures exactly once, even if chart mutates original options',()=>{const options={handleScroll:{mouseWheel:false,pressedMouseMove:true,horzTouchDrag:false,vertTouchDrag:true},handleScale:{axisPressedMouseMove:{time:false,price:true},axisDoubleClickReset:{time:false,price:true},mouseWheel:false,pinch:true}};const original=structuredClone(options);const calls:unknown[]=[];const fake={options:()=>options,applyOptions:(patch:unknown)=>calls.push(patch)} as unknown as Pick<IChartApi,'options'|'applyOptions'>;const release=lockChartInteraction(fake);options.handleScroll.mouseWheel=true;release();release();assert.equal(calls.length,2);assert.deepEqual(calls[1],original);});
