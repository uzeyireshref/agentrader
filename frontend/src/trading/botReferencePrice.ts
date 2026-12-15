import {add, decimalRational, divide, exactDecimal, multiply, rational, snapPrice, subtract} from '../exactGeometry';

/** Only the explicit copy action changes the editor. Never change a reviewed plan. */
export function botReferencePrice(mark:string,tick:string|undefined):string|null{
 try{return tick?snapPrice(mark,tick):null;}catch{return null;}
}

import type {OrderPriceFilter} from '../types';
export type {OrderPriceFilter} from '../types';

export function orderPriceFilter(value: OrderPriceFilter | undefined) {
 if (!value) return null;
 try {
  const min = decimalRational(value.minPrice), max = decimalRational(value.maxPrice);
  const tick = decimalRational(value.tickSize);
  if (min.n < 0n || max.n < 0n || tick.n < 0n || (max.n && subtract(max,min).n < 0n)) return null;
  return {min, max, tick};
 } catch { return null; }
}

export function orderPriceAllowed(price: string, filter: NonNullable<ReturnType<typeof orderPriceFilter>>) {
 const {min, max, tick} = filter;
 const value = decimalRational(price), offset = subtract(value,min);
 return value.n > 0n && offset.n >= 0n && (!max.n || subtract(max,value).n >= 0n)
  && (!tick.n || divide(offset,tick).d === 1n);
}

/** Explicit mark copy for a known broker filter. Out-of-range values are left to the operator. */
export function orderReferencePrice(mark: string, value: OrderPriceFilter | undefined): string | null {
 const filter = orderPriceFilter(value);
 if (!filter) return null;
 try {
  const {min,tick} = filter;
  if (!tick.n) return orderPriceAllowed(mark,filter) ? mark : null;
  const offset = subtract(decimalRational(mark),min);
  if (offset.n < 0n) return null;
  const units = divide(offset,tick);
  const rounded = (2n * units.n + units.d) / (2n * units.d);
  const result = exactDecimal(add(min,multiply(rational(rounded),tick)));
  return result && orderPriceAllowed(result,filter) ? result : null;
 } catch { return null; }
}

/** Precision applies to the display only. Preserve the source when the tick is unknown. */
export function formatContractPrice(price:string,tick?:string):string {
 const fraction=tick?.replace(/0+$/, '').split('.')[1];
 if (!tick || !Number.isFinite(Number(price)) || !(Number(tick)>0)) return price;
 const digits=fraction?.length??0;
 return new Intl.NumberFormat('tr-TR',{useGrouping:false,maximumFractionDigits:Math.min(digits,20)}).format(Number(price));
}
