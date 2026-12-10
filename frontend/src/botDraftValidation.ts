import {usesStop,usesTargets,validateBotDraft,type BotDraft} from './botPrototype';
import {onTick} from './exactGeometry';
import {orderPriceAllowed,orderPriceFilter,type OrderPriceFilter} from './botReferencePrice';

export function draftValidation(d: BotDraft, priceRule?: string | OrderPriceFilter) {
 const {fields, message} = validateBotDraft(d);
 const filter = typeof priceRule === 'object' ? orderPriceFilter(priceRule) : null;
 if (d.kind === 'SINGLE' && (filter || typeof priceRule === 'string')) {
  const prices: [string, string][] = [];
  if (usesStop(d)) prices.push(['stop',d.stop]);
  if (usesTargets(d)) prices.push(['target',d.target]);
  for (const [i, target] of (usesTargets(d)?d.targets??[]:[]).entries()) {
   if (i !== 0 || target.price !== d.target) prices.push([`targets.${i}.price`, target.price]);
  }
  if (d.orderType !== 'MARKET' && !d.options?.priceMatch) prices.push(['entry', d.entry]);
  for (const [field, value] of prices) {
   if (fields[field] || !value) continue;
   try {
    const allowed = filter ? orderPriceAllowed(value, filter) : typeof priceRule === 'string' && onTick(value, priceRule);
    if (!allowed)
     fields[field] = filter ? 'Fiyat sözleşmenin izin verdiği aralık ve fiyat adımına uymalı.' : `Fiyat sözleşmenin ${priceRule} adımına uymalı.`;
   } catch {
    fields[field] = 'Geçerli bir fiyat girin.';
   }
  }
 }
 return {fields, message: Object.keys(fields).length ? 'İşaretli alanları düzeltin.' : message};
}
