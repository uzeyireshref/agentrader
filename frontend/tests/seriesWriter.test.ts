import {test} from 'node:test';
import assert from 'node:assert/strict';
import {ChartSeriesWriter,type SeriesSink} from '../src/chart/seriesWriter.ts';
import type {Candle} from '../src/types.ts';
test('corrections outside the last two bars refresh price and volume together',()=>{
 const price=sink<Candle>(),volume=sink<{time:number;value:number;color:string}>();
 const writer=new ChartSeriesWriter(price.api,volume.api),rows=Array.from({length:5},(_,i)=>c(1000+i*900));
 writer.write(rows);const next=rows.map((row,i)=>i===1?{...row,close:106,volume:25}:row);
 assert.equal(writer.write(next).reset,true);assert.equal(price.data()[1].close,106);assert.equal(volume.data()[1].value,25);
 assert.equal(writer.write(next.slice(0,3)).reset,true);assert.equal(price.data().length,3);
});
const c=(time:number):Candle=>({time,open:100,high:110,low:90,close:105,volume:10,quote_volume:1050,close_time:time*1000+899999,closed:false});
test('tail replacement removes obsolete times and shared bars incur no writes', () => {
 const price = sink<Candle>(), volume = sink<{time:number;value:number;color:string}>();
 const writer = new ChartSeriesWriter(price.api, volume.api);
 const rows = [c(1000), c(1900), c(2800)];
 writer.write(rows);
 writer.write([...rows.slice(0, 2), {...rows[2], close:106}]);
 assert.deepEqual(price.calls, [{time:2800, historical:false}]);
 assert.deepEqual(volume.calls, price.calls);
 const replacement = [rows[0], rows[2], c(3700)];
 assert.equal(writer.write(replacement).reset, true);
 for (const series of [price, volume]) assert.deepEqual(series.data().map(c=>c.time), [1000,2800,3700]);
});
function sink<T extends {time:number}>(){let data:T[]=[];const calls:{time:number;historical:boolean}[]=[];const api:SeriesSink<T>={setData:rows=>{data=[...rows];},update:(row,historical=false)=>{const i=data.findIndex(c=>c.time===row.time);if(historical&&i<0)throw Error('Cannot update non-existing data point when historicalUpdate is true');if(!historical&&row.time<(data.at(-1)?.time??0))throw Error('Cannot update oldest data');calls.push({time:row.time,historical});if(i<0)data.push(row);else data[i]=row;}};return {api,calls,data:()=>data};}
test('new candle uses append, preceding final close is retained in both series',()=>{const price=sink<Candle>(),volume=sink<{time:number;value:number;color:string}>();const writer=new ChartSeriesWriter(price.api,volume.api);writer.write([c(1000),c(1900)],true);writer.write([c(1000),{...c(1900),closed:true},c(2800)]);assert.deepEqual(price.calls,[{time:1900,historical:false},{time:2800,historical:false}]);assert.equal(price.data()[1].closed,true);assert.equal(volume.data().at(-1)?.time,2800);});
test('original unconditional historical flag reproduces engine error on new time',()=>{const price=sink<Candle>();price.api.setData([c(1000)]);assert.throws(()=>price.api.update(c(1900),true),/non-existing/);});
test('existing older tail point gets historical flag and current bar gets ordinary update',()=>{const price=sink<Candle>(),volume=sink<{time:number;value:number;color:string}>();const writer=new ChartSeriesWriter(price.api,volume.api);writer.write([c(1000),c(1900)],true);writer.write([c(1000),{...c(1900),close:106}]);assert.deepEqual(price.calls,[{time:1000,historical:true},{time:1900,historical:false}]);assert.equal(price.data().at(-1)?.close,106);});
test('4000-bar rollover trims engine series as well as reducer and shifts range by one',()=>{const price=sink<Candle>(),volume=sink<{time:number;value:number;color:string}>();const writer=new ChartSeriesWriter(price.api,volume.api);const rows=Array.from({length:4000},(_,i)=>c(1000+i*900));writer.write(rows,true);const next=[...rows.slice(1),c(1000+4000*900)];const result=writer.write(next);assert.equal(result.reset,true);assert.equal(result.removedLeading,1);assert.equal(price.data().length,4000);assert.deepEqual(price.data().map(c=>c.time),next.map(c=>c.time));assert.equal(volume.data()[0].time,next[0].time);});
test('partial incremental failure rebuilds both series and subsequent updates work',()=>{const price=sink<Candle>(),volume=sink<{time:number;value:number;color:string}>();const writer=new ChartSeriesWriter(price.api,volume.api);writer.write([c(1000),c(1900)],true);let fail=true;const update=volume.api.update;volume.api.update=(row,historical)=>{if(fail){fail=false;throw Error('transient render failure');}update(row,historical);};assert.equal(writer.write([c(1000),c(1900),c(2800)]).reset,true);writer.write([c(1000),c(1900),{...c(2800),close:106}]);assert.equal(price.data().at(-1)?.close,106);assert.equal(volume.data().at(-1)?.time,2800);});
test('history prepend resets both series without pretending old data was removed',()=>{const price=sink<Candle>(),volume=sink<{time:number;value:number;color:string}>();const writer=new ChartSeriesWriter(price.api,volume.api);writer.write([c(1900),c(2800)],true);assert.deepEqual(writer.write([c(1000),c(1900),c(2800)],true),{reset:true,removedLeading:0});assert.equal(price.data()[0].time,1000);});
