import type {Candle} from '../types.ts';
export type SeriesSink<T>={setData:(rows:T[])=>void;update:(row:T,historical?:boolean)=>void};
export type VolumePoint={time:number;value:number;color:string};
const volume=(c:Candle):VolumePoint=>({time:c.time,value:c.volume,color:c.close>=c.open?'#285a49':'#603e3b'});
/** Keep both engine series on the same bounded time window as chart state. */
export class ChartSeriesWriter {
 private rows:Candle[]=[];
 private candles:SeriesSink<Candle>;
 private volumes:SeriesSink<VolumePoint>;
 constructor(candles:SeriesSink<Candle>,volumes:SeriesSink<VolumePoint>){this.candles=candles;this.volumes=volumes;}
 write(rows:Candle[],full=false):{reset:boolean;removedLeading:number}{
  const previous = this.rows;
  const last = previous.at(-1)?.time;
  const removedLeading = previous.length && rows.length && rows[0].time > previous[0].time
    ? previous.findIndex(c => c.time === rows[0].time) : 0;
  const tailStart = Math.max(0, rows.length - 2);
  let reset = full || last === undefined || !rows.length || rows.length < previous.length
    || rows[0].time !== previous[0]?.time || rows.length - previous.length > 2;
  for (let i = 0; !reset && i < previous.length; i++) {
    const old = previous[i], next = rows[i];
    if (old === next) continue;
    // Incremental updates can overwrite a time, but cannot remove an old one.
    reset = old.time !== next.time || (i < tailStart &&
      (old.open !== next.open || old.high !== next.high || old.low !== next.low ||
       old.close !== next.close || old.volume !== next.volume));
  }
  const replace=()=>{this.candles.setData(rows);this.volumes.setData(rows.map(volume));};
  let recovered=false;
  if(reset)replace();else{
   let latest=last!;
   try {
    for (let i = tailStart; i < rows.length; i++) {
     const candle = rows[i];
     if (candle === previous[i]) continue;
     const historical = candle.time < latest;
     this.candles.update(candle, historical);
     this.volumes.update(volume(candle), historical);
     latest = Math.max(latest, candle.time);
    }
   }
   catch{replace();recovered=true;}
  }
  this.rows=rows;
  return {reset:reset||recovered,removedLeading:Math.max(0,removedLeading)};
 }
}
