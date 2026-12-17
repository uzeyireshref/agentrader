import {useState} from 'react';
import {decimalRational, exactDecimal, subtract} from '../exactGeometry';
import type {BotSnapshot, CommandInput, CommandResult, ExchangeOrder} from './botApi';
import {snapshotLifetimeMs} from './botSnapshot';
import {commandSessions, liveCommand} from './BotLiveCommands';

export type OrderCheck = (result: CommandResult) => boolean;
type Props = {
  snapshot: BotSnapshot | null;
  stale: boolean;
  pending: boolean;
  disabled: (operation: string) => boolean;
  preview: (command: CommandInput, note: string, check: OrderCheck) => void;
  onChart: (symbol: string) => void;
};
type Namespace = 'NORMAL' | 'ALGO';
const cancel = 'CANCEL_SELECTED_ORDERS';
const amend = 'BATCH_AMEND_ORDERS';
const statuses: Record<string,string> = {NEW:'Açık', PARTIALLY_FILLED:'Kısmen doldu', PENDING_CANCEL:'İptal bekliyor',
  TRIGGERING:'Tetikleniyor', TRIGGERED:'Tetiklendi'};
const roles: Record<string,string> = {ENTRY:'Giriş', EXIT:'Çıkış', OPEN:'Grid girişi', REDUCE:'Grid çıkışı',
  CLOSE:'Kapanış', OPTIONAL_TRAILING:'Takip stopu', CORE_PROTECTION:'Koruma'};
const decimal = decimalRational;
const display = (value?: string | null) => value == null ? '—' : value.replace('.', ',');
const positive = (text: string) => text.length <= 64 && /^(?:\d+\.?\d*|\.\d+)$/.test(text) && decimal(text).n > 0n;
function same(a: unknown, b?: string) {
  if (typeof a !== 'string' || !b) return false;
  try { return subtract(decimal(a),decimal(b)).n === 0n; }
  catch { return false; }
}
const only = (value: unknown): Record<string,unknown> | undefined =>
  Array.isArray(value) && value.length === 1 && value[0] && typeof value[0] === 'object' ? value[0] : undefined;

function fill(order: ExchangeOrder) {
  if (!order.origQty || !order.executedQty) return null;
  const total = decimal(order.origQty), filled = decimal(order.executedQty);
  const left = subtract(total, filled);
  if (total.n <= 0n || filled.n < 0n || left.n < 0n || (order.status === 'NEW' && filled.n !== 0n) ||
      (order.status === 'PARTIALLY_FILLED' && (!filled.n || !left.n))) return null;
  const percent = Number(filled.n * total.d * 10000n / (filled.d * total.n)) / 100;
  return {remaining:exactDecimal(left), percent};
}

function orderTime(o: ExchangeOrder, normal: boolean) {
  const created = normal ? o.time : o.createTime;
  const ms = created ?? o.updateTime;
  if (!ms || !Number.isSafeInteger(ms) || ms < 1 || ms > 8640000000000000) return 'Zaman bilinmiyor';
  return (created ? 'Oluşturuldu ' : 'Güncellendi ') + new Date(ms).toLocaleString('tr-TR');
}

function OrderRow({o, ns, snapshot, stale, pending, disabled, preview, onChart}: Props & {
  o: ExchangeOrder; ns: Namespace; snapshot: BotSnapshot;
}) {
  const normal = ns === 'NORMAL';
  const cid = normal ? o.clientOrderId : o.clientAlgoId;
  const id = normal ? o.orderId : o.algoId;
  const status = normal ? o.status : o.algoStatus;
  const type = normal ? o.type : o.orderType ?? o.type;
  const info = o.management;
  const progress = normal ? fill(o) : null;
  const rows = normal ? snapshot.orders : snapshot.algo_orders;
  const sessions = snapshot.sessions.filter(s=>s.session_id===info?.session_id);
  const session = sessions.length===1 && sessions[0].symbol===o.symbol ? sessions[0] : null;
  const unique = cid && id && rows.filter(r=>r.symbol===o.symbol &&
    (normal ? r.clientOrderId===cid || r.orderId===id : r.clientAlgoId===cid || r.algoId===id)).length===1;
  const bound = !stale && snapshot.product==='USD-M' && snapshot.environment==='demo' && unique && session ? info : null;
  const active = bound && session && !session.monitor_paused && !['CLOSED','REJECTED','FAILED'].includes(session.state) &&
    (normal ? progress && (status==='NEW' || status==='PARTIALLY_FILLED') && progress.remaining!=='0' : status==='NEW');
  const canEdit = active && normal && type==='LIMIT' && info?.amend && session &&
    commandSessions(amend,snapshot)?.includes(session) &&
    (session.engine==='v2' ? info.role==='ENTRY' && info.amend==='PRICE_QUANTITY' :
      info.amend==='QUANTITY' && ['OPEN','REDUCE'].includes(info.role));
  const canCancel = active && info?.cancel && info.role!=='CORE_PROTECTION';
  const [editing,setEditing] = useState(false);
  const [quantity,setQuantity] = useState(o.origQty ?? '');
  const [price,setPrice] = useState(o.price ?? '');
  const [error,setError] = useState('');
  const target = {namespace:ns,client_id:cid};
  const note = o.symbol+' · '+(type ?? 'Emir')+' · '+o.side+
    (normal ? ' · Gerçekleşen '+display(o.executedQty)+' / '+display(o.origQty)+' · Kalan '+display(progress?.remaining) : '')+
    '. İptal veya değişiklik öncesinde yeni dolum olabilir.';

  function prepare(operation: typeof cancel | typeof amend) {
    if (!cid || !session || pending || disabled(operation)) return;
    const age = Date.now() - snapshot.observed_at*1000;
    if (age<0 || age>snapshotLifetimeMs) return setError('Hesabı yenileyin.');
    setError('');
    if (operation===cancel && canCancel) {
      const effect = normal ? ' İptal yalnız kalan miktarı etkiler.' : ' Seçilen koşullu emir iptal edilir.';
      preview({operation,scope:{symbol:o.symbol},parameters:{targets:[target],include_foreign:false}}, note+effect, result=>{
        const requested = only(result.request.parameters.targets);
        const cancellation = result.prepared_details?.cancellation as {targets?:unknown} | undefined;
        const frozen = only(cancellation?.targets);
        return result.request.parameters.include_foreign===false && requested?.namespace===ns && requested.client_id===cid &&
          frozen?.owned===true && frozen.session_id===session.session_id && frozen.symbol===o.symbol &&
          frozen.namespace===ns && frozen.client_id===cid && frozen.broker_id===id;
      });
    }
    if (operation!==amend || !canEdit || !o.origQty || !o.executedQty || !o.price) return;
    const q=quantity.trim().replace(',','.'), p=price.trim().replace(',','.');
    if (!positive(q) || !positive(p)) return setError('Pozitif miktar ve fiyat girin.');
    const change = subtract(decimal(q),decimal(o.origQty)).n;
    const movement = subtract(decimal(p),decimal(o.price)).n;
    if (change>0n || subtract(decimal(q),decimal(o.executedQty)).n<=0n)
      return setError('Toplam miktar dolandan büyük olmalı ve ilk miktarı aşmamalı.');
    if (!change && !movement) return setError('Miktar veya fiyatı değiştirin.');
    if (info?.amend==='QUANTITY' ? movement!==0n : o.side==='BUY' ? movement>0n : movement<0n)
      return setError('Bu fiyat değişikliğine izin verilmiyor.');
    const command=liveCommand(amend,o.symbol,{session:session.session_id},snapshot,[],[{client_id:cid,quantity:q,price:p}]);
    command.parameters.row_observation={order_id:id,filled:o.executedQty};
    const remaining = exactDecimal(subtract(decimal(q),decimal(o.executedQty)));
    const effect = ' Limit fiyatı '+display(o.price)+' → '+display(p)+' · Yeni toplam '+display(q)+' · Yeni kalan '+display(remaining);
    preview(command,note+effect,result=>{
      const observed=result.request.parameters.row_observation as Record<string,unknown> | undefined;
      if (!observed || observed.order_id!==id || !same(observed.filled,o.executedQty)) return false;
      const requested=only(result.request.parameters.changes);
      const batch=result.prepared_details?.batch as {commands?:unknown;session_id?:string} | undefined;
      const member=only(batch?.commands);
      return requested?.client_id===cid && requested.quantity===q && requested.price===p &&
        batch?.session_id===session.session_id && member?.client_id===cid && member.order_id===id &&
        member.session_id===session.session_id && member.symbol===o.symbol && member.side===o.side &&
        member.position_side===o.positionSide && same(member.quantity,q) && same(member.price,p) && same(member.before_filled,o.executedQty) &&
        same(member.before_quantity,o.origQty) && same(member.before_price,o.price);
    });
  }
  const closeAll = !normal && (o.closePosition===true || o.closePosition==='true');
  const purpose = type==='STOP_MARKET' ? (bound?.role==='CORE_PROTECTION' ? 'Stop Loss' : 'Stop') : type==='TAKE_PROFIT_MARKET' ? 'Take Profit' :
    type==='TRAILING_STOP_MARKET' ? 'Takip stopu' : bound ? roles[bound.role] : undefined;
  return <article className="open-order">
    <div>
      <button type="button" onClick={()=>onChart(o.symbol)} title="Grafikte göster">{o.symbol}</button>
      <strong> {o.side==='BUY'?'Alış':o.side==='SELL'?'Satış':o.side} · {type ?? '—'}</strong>
      <small>{[purpose, o.positionSide==='BOTH'?null:o.positionSide, bound ? session?.plan.execution?.strategy : null].filter(Boolean).join(' · ')}</small>
      <small>{bound ? 'Bot oturumu' : stale ? 'Son kayıt' : 'Sahiplik doğrulanamadı'}</small>
    </div>
    <div><small>{normal?'Limit fiyatı':'Tetik fiyatı'}</small>
      <strong>{display(normal && type==='MARKET' ? null : normal ? o.price : o.triggerPrice)}</strong>
      <small>{o.timeInForce} {status ? statuses[status] ?? status : 'Durum bilinmiyor'}</small>
    </div>
    <div><small>{normal?'Gerçekleşen / Toplam':'Miktar'}</small>
      <strong>{normal ? display(progress ? o.executedQty : null)+' / '+display(o.origQty) : closeAll?'Pozisyonun tamamı':display(o.quantity)}</strong>
      {normal && <small>Kalan {display(progress?.remaining)}{progress && (progress.percent===0 && status==='PARTIALLY_FILLED'
        ? ' · <%0,01' : ' · %'+progress.percent.toLocaleString('tr-TR'))}</small>}
    </div>
    <div><small>{orderTime(o,normal)}</small>
      <details><summary>Kimlikler</summary>
        <small>İstemci · {cid ?? '—'}</small><small>Borsa · {id ?? '—'}</small>
        {bound && <small>Oturum · {bound.session_id}</small>}
      </details>
    </div>
    <div className="order-tools">
      {canEdit && <button disabled={pending||disabled(amend)} aria-expanded={editing}
        onClick={()=>{setEditing(!editing);setError('');}}>{editing?'Vazgeç':'Düzenle'}</button>}
      {canCancel && !editing && <button disabled={pending||disabled(cancel)} onClick={()=>prepare(cancel)}>İptali incele</button>}
      {bound && bound.role==='CORE_PROTECTION' && <small>Plan koruması · İptal kapalı</small>}
    </div>
    {editing && canEdit && <form onSubmit={e=>{e.preventDefault();prepare(amend);}}>
      <label>Yeni toplam miktar<input inputMode="decimal" value={quantity} onChange={e=>setQuantity(e.target.value)}/></label>
      <label>Limit fiyatı<input inputMode="decimal" value={price} disabled={info?.amend==='QUANTITY'} onChange={e=>setPrice(e.target.value)}/></label>
      <button disabled={pending||disabled(amend)}>Değişikliği incele</button>
      <small>{info?.amend==='QUANTITY'?'Grid fiyatı sabittir.':o.side==='BUY'?'Alış fiyatı yükseltilemez.':'Satış fiyatı düşürülemez.'} Toplam miktara gerçekleşen kısım dahildir.</small>
    </form>}
    {error && <p role="alert">{error}</p>}
  </article>;
}

export default function OpenOrders(props: Props) {
  const {snapshot}=props;
  return <section className="open-orders">
    <h2>Açık emirler</h2>
    <p>{!snapshot ? 'Hesap verisi yok. Hesabı yenileyin.' : props.stale ? 'Son kayıt. İşlem için hesabı yenileyin.' :
      'Düzenleme ve iptal önce incelenir. Gönderim için ayrıca onay gerekir.'}</p>
    {(['NORMAL','ALGO'] as const).map(ns=>{
      const rows=ns==='NORMAL'?snapshot?.orders:snapshot?.algo_orders;
      return <section key={ns}>
        <h3>{ns==='NORMAL'?'Normal emirler':'Koşullu emirler · Algo'} <small>{rows?.length ?? '—'}</small></h3>
        {rows?.length===0 && <p>Bu grupta açık emir yok.</p>}
        {snapshot && rows?.map((o,i)=><OrderRow {...props} snapshot={snapshot} o={o} ns={ns}
          key={JSON.stringify([snapshot.account_ref,o.symbol,o.management?.session_id,o.orderId,o.clientOrderId,o.algoId,o.clientAlgoId,o.price,o.origQty,o.executedQty,i])}/>)}
      </section>;
    })}
  </section>;
}
