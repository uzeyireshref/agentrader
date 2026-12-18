import {useState} from 'react';
import ProtectionEditor, {policyText, type AnalyzeProtection, type ReviewProtection} from './ProtectionEditor';
import type {BotSnapshot, CommandInput, ExchangePosition, LiveSession} from './botApi';
import {commandSessions, liveCommand} from './BotLiveCommands';
import {snapshotLifetimeMs, positionEvidenceLifetimeMs} from './botSnapshot';
import {decimalRational, exactDecimal, multiply, subtract} from '../exactGeometry';
import type {Market} from '../types';

const positionDecimals = new Intl.NumberFormat('tr-TR',{minimumFractionDigits:2,maximumFractionDigits:2});
const smallDecimals = new Intl.NumberFormat('tr-TR',{maximumSignificantDigits:6});
function PositionValue({value,price=false}:{value?:string|null;price?:boolean}) {
  if (value==null||!Number.isFinite(Number(value))) return <>—</>;
  const number=Number(value);
  const format=number!==0&&Math.abs(number)<(price?100:0.01)?smallDecimals:positionDecimals;
  return <span title={value}>{format.format(number)}</span>;
}

function direction(position: ExchangePosition) {
  const side = position.positionSide;
  const long = decimalRational(position.positionAmt).n > 0n;
  if (side !== 'BOTH' && side !== (long ? 'LONG' : 'SHORT')) return null;
  return long ? 'Long' : 'Short';
}

const labels = ['Sembol', 'Yön', 'Miktar', 'Giriş', 'Mark', 'Açık kâr / zarar', 'ROE · %',
  'Likidasyon · borsa', 'Likidasyon mesafesi · %'];

type Actions = {
  analyzeProtection: AnalyzeProtection;
  reviewProtection?: ReviewProtection;
  disabled: (operation: string) => boolean;
  pending: boolean;
  preview: (command: CommandInput, positionNote: string) => void;
};

type Props = Actions & {
  snapshot: BotSnapshot | null;
  stale: boolean;
  now: number;
  markets?: Market[];
  onChart: (symbol: string) => void;
  refresh: () => void;
  refreshDisabled: boolean;
};

function PositionActions({p, session, snapshot, pending, disabled, preview}: Actions & {
  p: ExchangePosition; session: LiveSession; snapshot: BotSnapshot;
}) {
  const [editing, setEditing] = useState(false);
  const [kind, setKind] = useState('PERCENT');
  const [value, setValue] = useState('');
  const [error, setError] = useState('');
  const multiTarget = p.management!.planned_targets.length > 1 || !!p.management!.completed_targets;
  const unresolved = snapshot.commands.some(c =>
    ['UNKNOWN','SUBMITTING'].includes(c.state) && c.request?.parameters?.session_id === session.session_id);
  if (unresolved) return <p role="status">Önceki komutun sonucu bekleniyor. Kayıtlar bölümünü kontrol edin.</p>;
  const blocked = (op: string) => pending || disabled(op);
  function prepare(op: 'REDUCE_POSITION' | 'CLOSE_POSITION') {
    if (blocked(op)) return;
    const now = Date.now();
    if (now < snapshot.observed_at * 1000 || now - snapshot.observed_at * 1000 > snapshotLifetimeMs ||
        now - p.management!.observed_at * 1000 > positionEvidenceLifetimeMs) {
      setError('Hesabı yenileyin ve miktarı yeniden kontrol edin.');
      return;
    }
    const quantity = value.trim().replace(',', '.');
    if (op === 'REDUCE_POSITION') {
      if (multiTarget) return;
      if (!/^\d+(?:\.\d+)?$/.test(quantity) || quantity.length > 64 || decimalRational(quantity).n <= 0n) {
        setError('Sıfırdan büyük bir azaltma değeri girin.');
        return;
      }
      const q = decimalRational(quantity);
      const max = decimalRational(kind === 'PERCENT' ? '100' : p.positionAmt.replace(/^-/, ''));
      if (q.n * max.d >= max.n * q.d) {
        setError('Kısmi azaltma için daha küçük bir değer girin. Tamamı için Kapat seçeneğini kullanın.');
        return;
      }
    }
    setError('');
    const note = p.symbol+' · '+direction(p)+' · Son gözlenen miktar '+p.positionAmt.replace(/^[-+]/,'')+
      (entry ? ' · Dolmayan giriş '+entry.unfilled+' ('+entry.status+')' : ' · Giriş dolumu doğrulanamadı')+
      '. İşlem sırasında miktar değişebilir.';
    preview(liveCommand(op, p.symbol, {session: session.session_id, reductionKind: kind, quantity}, snapshot, [], []), note);
  }
  const entry = session.entry_observation;
  return <div className="position-actions">
    {entry && (entry.cancel_pending || (Number(entry.unfilled) > 0 && !['CANCELED','EXPIRED','REJECTED'].includes(entry.status))) &&
      <p role="alert">Dolmayan giriş {entry.unfilled}. Yeni dolum pozisyonu değiştirebilir.</p>}
    {multiTarget && <p>Kademeli hedefli pozisyonda kısmi azaltma desteklenmiyor.</p>}
    <div className="bot-actions">
      {!multiTarget && <button type="button" disabled={blocked('REDUCE_POSITION')} aria-expanded={editing}
        onClick={()=>{setEditing(!editing); setError('');}}>{editing ? 'Vazgeç' : 'Azalt'}</button>}
      <button type="button" disabled={blocked('CLOSE_POSITION')} onClick={()=>prepare('CLOSE_POSITION')}>Kapat</button>
      <small>Ön kontrol açılır. Emir için ayrıca onay gerekir.</small>
    </div>
    {editing && !multiTarget && <form onSubmit={e=>{e.preventDefault(); prepare('REDUCE_POSITION');}}>
      <label>Azaltma türü<select value={kind} onChange={e=>{setKind(e.target.value);setValue('');setError('');}}>
        <option value="PERCENT">Yüzde</option><option value="QUANTITY">Miktar</option>
      </select></label>
      <label>{kind === 'PERCENT' ? 'Azaltma yüzdesi' : 'Azaltılacak miktar'}
        <input inputMode="decimal" value={value} onChange={e=>{setValue(e.target.value);setError('');}}/>
      </label>
      <button type="submit" disabled={blocked('REDUCE_POSITION')}>Azaltmayı incele</button>
    </form>}
    {error && <p role="alert">{error}</p>}
  </div>;
}

function PositionRisk({p, snapshot, stale, now, markets, ...actions}: Omit<Props, 'onChart' | 'refresh' | 'refreshDisabled'> & {p: ExchangePosition}) {
  const market = markets?.find(m => m.symbol === p.symbol);
  const side = direction(p);
  const scope = snapshot?.product === 'USD-M' && snapshot.environment === 'demo';
  const settings = scope ? p.settings ?? (snapshot.symbol === p.symbol ? snapshot.settings : null) : null;
  const mark = scope && p.markPrice && Number(p.markPrice) > 0 ? p.markPrice : null;
  const nominal = mark ? exactDecimal(multiply(decimalRational(p.positionAmt.replace(/^-/, '')), decimalRational(mark))) : null;
  const evidence = p.management;
  const sessions = snapshot?.sessions.filter(s => s.symbol === p.symbol) ?? [];
  const session = sessions.length === 1 ? sessions[0] : null;
  const linked = snapshot?.product==='USD-M' && snapshot.environment==='demo' && evidence && side && session && !session.monitor_paused &&
    session.session_id === evidence.session_id && session.runtime_health?.observed_at === evidence.observed_at &&
    evidence.observed_at <= snapshot.observed_at ? evidence : null;
  const managed = !stale && linked && now - linked.observed_at * 1000 <= positionEvidenceLifetimeMs ? linked : null;
  const quote = market?.quote_asset ?? (p.symbol.endsWith('USDT') ? 'USDT' : '');
  const observed = session?.runtime_health?.net_position_amount;
  const single = linked && snapshot && session && session.plan.symbol === p.symbol &&
    !!observed && subtract(decimalRational(observed), decimalRational(p.positionAmt)).n === 0n &&
    session.plan.direction === side?.toUpperCase() && session.runtime_health?.state === 'MANAGING' &&
    session.plan_ref?.plan_id === session.plan.plan_id && session.plan_ref?.version === session.plan.version &&
    !!session.plan_ref?.digest && snapshot.positions.filter(row=>row.symbol===p.symbol && row.positionSide===p.positionSide).length===1 &&
    snapshot.sessions.filter(s=>s.session_id===session.session_id).length===1 &&
    commandSessions('CLOSE_POSITION', snapshot)?.includes(session);
  const eligible = single && managed;
  const orders = (type: 'STOP_MARKET'|'TAKE_PROFIT_MARKET') => {
    const matches = managed?.protections.filter(order => order.type === type);
    if (!matches?.length) return 'Doğrulanamadı';
    return matches.map((order, i) => <span key={i}>
      {i > 0 && ' · '}<PositionValue price value={order.trigger}/>{order.source === 'PAIRED' ? ' (doğrulandı)' : ' (açık listede)'}
    </span>);
  };
  return <div className="position-risk">
    <div className="position-owner">
      <strong>{stale ? 'Son kayıt' : managed ? 'Bot izliyor' : sessions.length ? 'Oturum doğrulanamadı' : 'Eşleşen bot oturumu yok'}</strong>
      {managed && <span>{session?.plan.execution?.strategy} · {new Date(managed.observed_at * 1000).toLocaleTimeString('tr-TR')}</span>}
    </div>
    <dl>
      <div><dt>Nominal {quote}</dt><dd><PositionValue value={nominal}/></dd></div>
      <div><dt>Başlangıç teminatı {quote}</dt><dd><PositionValue value={scope ? p.positionInitialMargin : null}/></dd></div>
      <div><dt>Kaldıraç · Marjin</dt><dd>{settings ? settings.leverage+'× · '+(settings.margin==='ISOLATED'?'İzole':'Çapraz') : '—'}</dd></div>
      <div><dt>Borsa · Stop Loss</dt><dd>{stale ? '—' : orders('STOP_MARKET')}</dd></div>
      <div><dt>Borsa · Take Profit</dt><dd>{stale ? '—' : orders('TAKE_PROFIT_MARKET')}</dd></div>
    </dl>
    {managed?.exit_pending && <p>Çıkışın tam hedef dolumu olduğu doğrulanamadı. Koruma düzenlemesi kapalı.</p>}
    {managed?.completed_targets && <p>{managed.completed_targets} hedef tamamlandı · Kapanan {managed.closed_quantity?.replace('.',',')}
      {' · Kalan '+p.positionAmt.replace(/^[-+]/,'').replace('.',',')}</p>}
    {managed && !managed.exit_pending && <div className="position-plan">
      Plan · Stop {managed.planned_stop === null ? 'kapalı' : <PositionValue price value={managed.planned_stop}/>}
      {managed.completed_targets ? ' · Kalan hedefler ' : managed.target_revision ? ' · Güncel hedefler (sürüm '+managed.target_revision+') ' : ' · Hedef '}{managed.planned_targets.length ? managed.planned_targets.map((value,i) =>
        <span key={i}>{i > 0 && ' / '}<PositionValue price value={value}/>
          {managed.active_targets?.[i] && <> (%{exactDecimal(multiply(decimalRational(managed.active_targets[i].fraction),decimalRational('100')))?.replace('.',',')})</>}
        </span>) : 'kapalı'}
    </div>}
    {managed?.stop_policy && !managed.exit_pending && <small>{policyText(managed.stop_policy)}</small>}
    {single && linked.protection_basis && linked.protections.length===2 &&
      linked.protections.every(o=>o.source==='PAIRED') && session.state==='PROTECTED' &&
      <ProtectionEditor key={linked.protection_basis} basis={linked.protection_basis}
        completed={linked.completed_targets} closed={linked.closed_quantity} quantity={p.positionAmt.replace(/^[-+]/,'')}
        session={{...session,plan:{...session.plan,targets:linked.active_targets??session.plan.targets,
          management:linked.stop_policy??session.plan.management}}}
        reviewProtection={actions.reviewProtection}
        stale={!managed} expiresAt={Math.min(snapshot.observed_at*1000+snapshotLifetimeMs,linked.observed_at*1000+positionEvidenceLifetimeMs)}
        initialStop={linked.protections.find(o=>o.type==='STOP_MARKET')?.trigger ?? ''}
        now={now} pending={actions.pending} analyze={actions.analyzeProtection}/>}
    {eligible && <PositionActions key={JSON.stringify([snapshot.account_ref,session.session_id,session.plan_ref.digest,p.positionAmt])}
      p={p} snapshot={snapshot} session={session} {...actions}/>}
  </div>;
}

function isOpenPosition(p: ExchangePosition) {
  return decimalRational(p.positionAmt).n !== 0n;
}

export default function AccountPositions({snapshot, stale, now, markets, onChart, refresh, refreshDisabled, ...actions}: Props) {
  const positions = snapshot?.positions.filter(isOpenPosition);
  return <>
    <h2>Açık pozisyonlar <small>{positions?.length ?? '—'}</small></h2>
    <button disabled={refreshDisabled} onClick={refresh}>Pozisyonları yenile</button>
    {!snapshot ? <p>Hesap verisi yok. Hesabı yenile düğmesiyle güncel verileri alabilirsiniz.</p> :
      <p className="bot-account-caption">
        {snapshot.entry_halted ? 'Yeni girişler durdurulmuş' : 'USD-M vadeli işlemler hesabı'}
         · {stale ? 'Son kayıt · canlı değil' : 'Veri zamanı'} · {new Date(snapshot.observed_at * 1000).toLocaleString('tr-TR')}
      </p>}
    {positions?.length === 0 && <div className="bot-empty-state">
      <strong>{stale ? 'Son kayıtta açık pozisyon yok' : 'Açık pozisyon yok'}</strong>
      <p>Hesabınızdaki pozisyonlar burada listelenir. Yeni bir plan oluşturmak için işlem panelini kullanın.</p>
    </div>}
    {positions && positions.length > 0 && <div className="bot-table-scroll account-positions">
      <table aria-label="Açık pozisyonlar">
        <thead><tr>{labels.map(label => <th scope="col" key={label}>{label}</th>)}</tr></thead>
        {positions.map((p, i) => {
          const side = direction(p);

          const cells = [
            <button type="button" onClick={() => onChart(p.symbol)} title="Grafikte göster">{p.symbol}</button>,
            <span data-side={side}>{side ?? 'Doğrulanamadı'}</span>,
            side ? p.positionAmt.replace(/^[-+]/, '') : p.positionAmt,
            <PositionValue price value={p.entryPrice}/>,
            <PositionValue price value={p.markPrice}/>,
            <PositionValue value={p.unRealizedProfit ?? p.unrealizedProfit}/>,
            <PositionValue value={p.analytics?.roe_percent}/>,
            <PositionValue price value={Number(p.liquidationPrice) > 0 ? p.liquidationPrice : null}/>,
            <PositionValue value={p.analytics?.liquidation_distance_percent}/>,
          ];
          const unit = markets?.find(m => m.symbol === p.symbol)?.base_asset ??
            (snapshot?.product === 'USD-M' ? /^([A-Z0-9]{2,20})USDT$/.exec(p.symbol)?.[1] : undefined);
          return <tbody key={i}><tr>{cells.map((cell, index) =>
            <td key={labels[index]} data-label={labels[index]}>{cell}{index === 2 && unit && ' '+unit}</td>)}</tr>
            <tr className="position-info"><td colSpan={labels.length}>
              <PositionRisk p={p} snapshot={snapshot} stale={stale} now={now} markets={markets} {...actions}/>
            </td></tr>
          </tbody>;
        })}
      </table>
    </div>}
  </>;
}
