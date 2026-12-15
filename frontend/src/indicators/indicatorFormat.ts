import type {IndicatorConfig} from './indicatorConfig';
import {pricePrecision} from '../drawings/model';
import {displayValue} from '../chart/chartReadiness';

/** Indicators are calculated values, not executable prices snapped to a tick. */
export function formatIndicator(value:number|undefined,kind:IndicatorConfig['kind'],tick:number):string{
 if(value===undefined||!Number.isFinite(value))return '—';
 const minimum=kind==='RSI'?2:Math.min(12,Math.max(kind==='ATR'||kind==='MACD'?4:2,pricePrecision(tick>0?tick:.01)));
 const digits=kind==='RSI'?2:Math.min(12,Math.max(minimum,value===0?minimum:5-Math.floor(Math.log10(Math.abs(value)))));
 if(value!==0&&Math.abs(value)<1e-12)return value.toExponential(5);
 return displayValue(Object.is(value,-0)?0:value,digits);
}
