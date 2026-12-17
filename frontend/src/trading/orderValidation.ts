import {usesStop, usesTargets, defaultExecution, effectivePlanDraft, priceMatches, type BotDraft, type GridDraft} from './orderDraft';
import {decimalRational, add, rational, subtract, divide, multiply, onTick, type Rational} from '../exactGeometry';
import {orderPriceAllowed,orderPriceFilter,type OrderPriceFilter} from './botReferencePrice';

function positiveDraftDecimal(value: unknown): value is string {
 return typeof value === 'string' && value.length <= 128 && /^\d+(\.\d+)?$/.test(value) && /[1-9]/.test(value);
}

// Mirror plans.positive for decimal text sent directly to the plan schema.
function planDecimalError(value: string | undefined): string {
 if (value && value.length > 40) return 'En fazla 40 karakterlik bir ondalık sayı girin.';
 if (!positiveDraftDecimal(value)) return 'Sıfırdan büyük bir sayı girin. Ondalık ayırıcı olarak nokta kullanın.';
 const [whole, fraction = ''] = value.split('.');
 const adjusted = whole.length - (whole + fraction).search(/[1-9]/) - 1;
 return adjusted < -18 || adjusted > 18 ? 'Sayı desteklenen ondalık aralığın dışında.' : '';
}

function compareDraftDecimal(a: string, b: string): bigint {
 return subtract(decimalRational(a),decimalRational(b)).n;
}

function draftFields(d: BotDraft): Record<string, string> {
 const errors: Record<string, string> = {};
 const positive = (field: string, value: string | undefined) => {
  const error = planDecimalError(value);
  if (error) errors[field] = error;
 };

 positive('entry', d.entry);
 if (usesStop(d)) positive('stop', d.stop);
 if (usesTargets(d)) positive('target', d.target);

 const sign = d.side === 'Long' ? 1n : -1n;
 if (d.kind !== 'NEUTRAL' && usesStop(d) && !errors.entry && !errors.stop && sign * compareDraftDecimal(d.stop, d.entry) >= 0n) {
  const reference = d.kind === 'SINGLE' ? 'girişin' : 'referansın';
  errors.stop = d.side === 'Long' ? `Long stop fiyatı ${reference} altında olmalı.` : `Short stop fiyatı ${reference} üstünde olmalı.`;
 }
 if (d.kind === 'SINGLE') {
  positive('amount', d.amount);
  if (d.sizing==='QUANTITY' && !errors.entry && !errors.amount && planDecimalError(effectivePlanDraft(d).amount))
   errors.amount='Miktar ve sabit limit fiyatından geçerli bir USDT bütçesi hesaplanamadı.';
  for (const [index, target] of (usesTargets(d)?d.targets??[]:[]).entries()) {
   if (index !== 0 || target.price !== d.target) positive(`targets.${index}.price`, target.price);
  }
  if (usesTargets(d) && !errors.entry && !errors.target && sign * compareDraftDecimal(d.target, d.entry) <= 0n)
   errors.target = d.side === 'Long' ? 'Long hedef fiyatı girişin üstünde olmalı.' : 'Short hedef fiyatı girişin altında olmalı.';
 } else {
  const g = d.grid;
  for (const key of ['lower', 'upper', 'budget'] as const) positive('grid.' + key, g?.[key]);
  const maxIntervals = d.kind === 'NEUTRAL' ? 20 : 100;
  const intervals = g?.intervals ?? '';
  if (!/^\d+$/.test(intervals) || Number(intervals) < 2 || Number(intervals) > maxIntervals)
   errors['grid.intervals'] = `2–${maxIntervals} arasında tam sayı girin.`;
  if (g && !errors['grid.lower'] && !errors['grid.upper']) {
   if (compareDraftDecimal(g.lower, g.upper) >= 0n) errors['grid.upper'] = 'Üst bant alt banttan büyük olmalı.';
   else if (!errors.entry) {
    const fromLower = compareDraftDecimal(d.entry, g.lower);
    if (compareDraftDecimal(d.entry, g.upper) >= 0n || (d.kind === 'NEUTRAL' ? fromLower <= 0n : fromLower < 0n))
     errors.entry = d.kind === 'NEUTRAL' ? 'Merkez iki bant sınırının arasında olmalı.' : 'Referans fiyatı grid bandında olmalı; üst sınır dahil değildir.';
   }
  }
  if (d.kind === 'NEUTRAL') {
   positive('grid.upperStop', g?.upperStop);
   if (!positiveDraftDecimal(g?.longPercent)) errors['grid.longPercent'] = 'Pozitif bir LONG bütçe payı girin.';
   if (g && !errors.stop && !errors['grid.lower'] && compareDraftDecimal(d.stop, g.lower) >= 0n)
    errors.stop = 'Alt stop fiyatı alt bandın altında olmalı.';
   if (g && !errors['grid.upperStop'] && !errors['grid.upper'] && compareDraftDecimal(g.upperStop, g.upper) <= 0n)
    errors['grid.upperStop'] = 'Üst stop fiyatı üst bandın üstünde olmalı.';
   if (g && !errors['grid.longPercent'] && compareDraftDecimal(g.longPercent, '100') >= 0n)
    errors['grid.longPercent'] = 'LONG payı 0 ile 100 arasında olmalı; iki yöne de pay ayrılmalı.';
  } else {
   if (g && !errors.target && !errors['grid.lower'] && !errors['grid.upper'] &&
       (d.side === 'Long' ? compareDraftDecimal(d.target, g.upper) < 0n : compareDraftDecimal(d.target, g.lower) > 0n))
    errors.target = d.side === 'Long' ? 'Son hedef üst bantta veya üstünde olmalı.' : 'Short son hedef alt bantta veya altında olmalı.';
   else if (d.side === 'Short' && !errors.target && !errors.entry && compareDraftDecimal(d.target, d.entry) >= 0n)
    errors.target = 'Short son hedef referansın altında olmalı.';
  }
 }

 const e = d.execution ?? defaultExecution;
 if (!/^\d+$/.test(e.leverage) || !Number.isSafeInteger(Number(e.leverage)) || Number(e.leverage) < 1)
  errors['execution.leverage'] = 'Kaldıraç pozitif tam sayı olmalı.';
 if (planDecimalError(e.driftBps) || compareDraftDecimal(e.driftBps, '100') > 0n)
  errors['execution.driftBps'] = 'Sapma toleransı 0’dan büyük, en fazla 100 bps olmalı.';
 if (e.condition !== 'IMMEDIATE') positive('execution.trigger', e.trigger);
 if (d.trailing) positive('trailing.activation', d.trailing.activation);
 return errors;
}

export function validateBotDraft(d: BotDraft) {
 const fields = draftFields(d);
 return {fields, message: Object.values(fields)[0] ?? draftOptionsError(d)};
}

export function draftError(d: BotDraft) {
 return validateBotDraft(d).message;
}

function draftOptionsError(d:BotDraft){
 const executionError=validateExecution(d);if(executionError)return executionError;
 if(d.trailing){const t=d.trailing;
 if(d.kind==='NEUTRAL')return 'NEUTRAL takip stopu desteklenmiyor.';
 if(planDecimalError(t.distance)||planDecimalError(t.step)||compareDraftDecimal(t.distance,'1')<0n||compareDraftDecimal(t.distance,'5000')>0n||compareDraftDecimal(t.step,'1')<0n||compareDraftDecimal(t.step,t.distance)>0n)return 'Takip mesafesi 1–5000 bps, güncelleme 1–mesafe arasında olmalı.';
 const sign=d.side==='Long'?1n:-1n,last=d.kind==='SINGLE'&&d.targets?.length?d.targets.at(-1)!.price:d.target;
 if(sign*compareDraftDecimal(t.activation,d.entry)<0n||(usesTargets(d)&&sign*compareDraftDecimal(last,t.activation)<=0n))return 'Takip aktivasyonu referans ile son hedef arasında olmalı.';
 if(t.nativeStop&&d.kind!=='GRID')return 'Borsada stop yenileme yalnız yönlü GRID içindir.';
 }
 if(d.kind!=='SINGLE'){
  const g=d.grid;
  if(d.kind==='NEUTRAL'&&g?.spacing==='ARITHMETIC'&&!arithmeticCenter(d.entry,g))
   return 'Merkez bir iç grid seviyesine denk gelmeli. Kesin tick uyumu backend tarafından doğrulanacak.';
  return '';
 }
 const o=d.options;
 if(d.orderType==='MARKET'&&o)return 'Market emrinde Limit seçenekleri bulunamaz.';
 if(o?.priceMatch&&!priceMatches.includes(o.priceMatch))return 'priceMatch seçimi desteklenmiyor.';
 if(o?.stp&& !['GTC','IOC','GTD'].includes(o.tif))return 'STP yalnız GTC, IOC ve GTD ile kullanılabilir.';
 if(o?.tif==='GTD'&&(!o.expires||!Number.isFinite(Date.parse(o.expires))||Date.parse(o.expires)<=Date.now()+600000))return 'GTD için en az 10 dakika ileride bir son geçerlilik zamanı seçin.';
 if (!usesTargets(d)) return '';
 const targets=d.targets??[{price:d.target,percent:'100'}];
 if(targets.length<1||targets.length>8)return '1–8 hedef girin.';
 let total=rational(0n),previous=d.entry;
 for(const [i,t] of targets.entries()){
  if(!positiveDraftDecimal(t.percent)||t.percent.length>40)return 'Hedef payları pozitif olmalı.';
  if((i!==0||t.price!==d.target)&&
     (d.side==='Long'?compareDraftDecimal(t.price,previous)<=0n:compareDraftDecimal(t.price,previous)>=0n))
   return 'Hedefler işlem yönünde sıralanmalı.';
  previous=t.price;total=add(total,decimalRational(t.percent));
 }
 if(subtract(total,rational(100n)).n!==0n)return 'Hedef payları toplamı tam %100 olmalı.';
 if(d.breakEven&&(!/^\d+$/.test(d.breakEven)||Number(d.breakEven)<1||Number(d.breakEven)>=targets.length))return 'Girişe stop için son hedeften önce geçerli bir hedef seçin.';
 return '';
}

function validateExecution(d:BotDraft){
 const e=d.execution??defaultExecution;
 if(d.kind==='NEUTRAL'&&e.positionMode!=='hedge')return 'NEUTRAL için hedge modu gerekir; hesap modu otomatik değiştirilmez.';
 if(d.kind==='SINGLE'&&d.orderType!=='MARKET'&&e.condition!=='IMMEDIATE')return 'Koşullu başlatma yalnız Market girişinde desteklenir.';
 if(e.condition!=='IMMEDIATE'){
  const t=e.trigger,stop=d.stop;
  const upper=d.kind==='NEUTRAL'?d.grid?.upperStop:d.kind==='SINGLE'?(d.targets?.[0]?.price??d.target):d.target;
  if(usesTargets(d)&&upper===undefined)return 'Tetik fiyatının sınırlarını doldurun.';
  if(d.kind==='NEUTRAL'){
   if(!(compareDraftDecimal(stop,t)<0n&&upper!==undefined&&compareDraftDecimal(t,upper)<0n))return 'NEUTRAL tetik fiyatı iki global stop arasında olmalı.';
  }else {
   const sign=d.side==='Long'?1n:-1n;
   if ((usesStop(d)&&sign*compareDraftDecimal(t,stop)<=0n)||
       (usesTargets(d)&&upper!==undefined&&sign*compareDraftDecimal(upper,t)<=0n))
    return 'Tetik fiyatı etkin stop ve ilk hedef sınırlarına uymalı.';
  }
 }
 return '';
}

// grid.arithmetic_levels uses Python Decimal's default precision (28) and half-even.
// Round each positive intermediate in the same order as the compiler.
function roundGridDecimal(value: Rational): Rational {
 const digits = value.n.toString().length - value.d.toString().length;
 const atLeastPower = digits < 0
  ? value.n * 10n ** BigInt(-digits) >= value.d
  : value.n >= value.d * 10n ** BigInt(digits);
 const adjusted = atLeastPower ? digits : digits - 1;
 const exponent = 27 - adjusted;
 const scale = exponent >= 0 ? rational(10n ** BigInt(exponent)) : rational(1n, 10n ** BigInt(-exponent));
 const scaled = multiply(value, scale);
 const whole = scaled.n / scaled.d;
 const twiceRemainder = 2n * (scaled.n % scaled.d);
 const roundUp = twiceRemainder > scaled.d || (twiceRemainder === scaled.d && whole % 2n !== 0n);
 return divide(rational(roundUp ? whole + 1n : whole), scale);
}

function arithmeticCenter(entry: string, grid: GridDraft): boolean {
 const lower = decimalRational(grid.lower);
 const width = roundGridDecimal(subtract(decimalRational(grid.upper), lower));
 const count = BigInt(grid.intervals);
 const spacing = roundGridDecimal(divide(width, rational(count)));
 const center = decimalRational(entry);
 let previous = roundGridDecimal(lower);
 let centerFound = false;
 for (let i = 1n; i <= count; i++) {
  const level = roundGridDecimal(add(lower, roundGridDecimal(multiply(spacing, rational(i)))));
  if (subtract(level, previous).n <= 0n) return false;
  if (i < count && level.n === center.n && level.d === center.d) centerFound = true;
  previous = level;
 }
 return centerFound;
}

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
