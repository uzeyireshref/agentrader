import {defaultExecution, usesStop, usesTargets, type BotDraft} from './botPrototype';

const prices = new Intl.NumberFormat('tr-TR', {maximumSignificantDigits: 9});
const percent = new Intl.NumberFormat('tr-TR', {maximumFractionDigits: 2});
const money = new Intl.NumberFormat('tr-TR', {minimumFractionDigits: 2, maximumFractionDigits: 2});

function positive(text: string) {
 const value = Number(text);
 return /^\d+(\.\d+)?$/.test(text) && text.length <= 40 && Number.isFinite(value) && value > 0 ? value : null;
}

export default function TicketEstimate({draft,mark}:{draft:BotDraft;mark?:string}) {
 if (draft.kind !== 'SINGLE') return null;
 const budget = positive(draft.amount);
 const inputLeverage = positive((draft.execution ?? defaultExecution).leverage);
 const leverage = Number.isSafeInteger(inputLeverage) ? inputLeverage : null;
 const entry = draft.options?.priceMatch ? null : positive(draft.orderType === 'MARKET' ? mark ?? '' : draft.entry);
 const sign = draft.side === 'Long' ? 1 : -1;
 const move = (price:string) => {
  const value = positive(price);
  return entry && value ? sign * (value - entry) / entry : null;
 };
 const stop = usesStop(draft) ? move(draft.stop) : null;
 const target = usesTargets(draft) ? move(draft.target) : null;
 let nominal = budget;
 if (draft.sizing === 'MARGIN') nominal = budget && leverage ? budget * leverage : null;
 if (draft.sizing === 'MAX_LOSS') nominal = budget && stop !== null && stop < 0 ? budget / -stop : null;
 const headline = nominal ?? budget;
 const quantity = nominal && entry ? nominal / entry : null;
 const singleTarget = (draft.targets?.length ?? 1) === 1;
 return <section className="ticket-estimate" aria-label="Formdan teorik hesap">
  <small>{nominal ? 'Teorik nominal büyüklük' : 'Seçilen bütçe'}</small>
  <strong>{headline ? money.format(headline)+' USDT' : 'Bütçe bekleniyor'}</strong>
  <dl>
   {draft.sizing === 'MAX_LOSS' && budget && !nominal && <div><dt>Nominal büyüklük</dt><dd>Geçerli giriş ve stop gerekli</dd></div>}
   {draft.sizing && draft.sizing !== 'NOTIONAL' && nominal && budget && <div><dt>{draft.sizing === 'MARGIN' ? 'Teminat bütçesi' : 'Brüt stop kaybı bütçesi'}</dt><dd>{money.format(budget)} USDT</dd></div>}
   {leverage && <div><dt>Kaldıraç</dt><dd>{leverage}×</dd></div>}
   {nominal && leverage && <div><dt>Teorik başlangıç teminatı</dt><dd>{money.format(nominal/leverage)} USDT</dd></div>}
   <div><dt>Referans fiyatı</dt><dd>{entry ? prices.format(entry)+' USDT' : draft.options?.priceMatch ? 'Emir defterinde belirlenir' : 'Fiyat bekleniyor'}</dd></div>
   {quantity && <div><dt>Lot yuvarlaması öncesi miktar</dt><dd>{prices.format(quantity)} {draft.symbol.replace(/USDT$/,'')}</dd></div>}
   {stop !== null && stop < 0 && <div><dt>Stop mesafesi</dt><dd>%{percent.format(-100*stop)}</dd></div>}
   {target !== null && target > 0 && <div><dt>İlk hedef mesafesi</dt><dd>%{percent.format(100*target)}</dd></div>}
   {nominal && stop !== null && stop < 0 && <div><dt>Stopta teorik brüt zarar</dt><dd className="ticket-loss">{money.format(nominal*stop)} USDT</dd></div>}
   {nominal && singleTarget && target !== null && target > 0 && <div><dt>Hedefte teorik brüt kâr</dt><dd className="ticket-profit">+{money.format(nominal*target)} USDT</dd></div>}
   {singleTarget && stop !== null && stop < 0 && target !== null && target > 0 && <div><dt>Brüt getiri / risk</dt><dd>{percent.format(target/-stop)}</dd></div>}
  </dl>
  <small>Masraf ve lot adımı hariç. Teminat, likidasyon ve işlem uygunluğu hesap verisiyle denetlenir.</small>
 </section>;
}
