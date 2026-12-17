import {useState} from 'react';
import {jobProblem, type BotJob, type BotSnapshot, type CommandInput, type CommandResult} from './botApi';
import {add, decimalRational, exactDecimal, rational} from '../exactGeometry';
import {entryReceipt, cancellationText, commandOutcome, jobOutcome, closePhase, jobNames, type jobReceipts} from './botOutcome';

const labels = {REALIZED_PNL:'Gerçekleşmiş kâr/zarar', COMMISSION:'Komisyon', FUNDING_FEE:'Fonlama'};
type IncomeType = keyof typeof labels;
type IncomeRow = {time:number; symbol:string; asset:string; kind:IncomeType; amount:string};
const zero = () => ({REALIZED_PNL:rational(0n), COMMISSION:rational(0n), FUNDING_FEE:rational(0n)});

function incomeReport(command: CommandResult, account: string, start: number, end: number) {
  const {request, result} = command;
  if (command.state !== 'APPLIED' || request?.operation !== 'QUERY_HISTORY' ||
      !('account_ref' in request) || request.account_ref !== account ||
      !('environment' in request) || request.environment !== 'demo' ||
      !('product' in request) || request.product !== 'USD-M' ||
      request.scope?.account_wide !== true || Object.keys(request.scope).length !== 1 || request.parameters?.kind !== 'INCOME' ||
      request.parameters.start_ms !== start || request.parameters.end_ms !== end ||
      !result || typeof result !== 'object') return null;
  const report = result as Record<string, unknown>;
  if (report.kind !== 'INCOME' || report.namespace !== 'INCOME' || report.complete !== true ||
      report.pagination_complete !== true || report.stable_reads !== true ||
      report.requested_start_ms !== start || report.requested_end_ms !== end ||
      !Array.isArray(report.records) || report.records.length !== report.record_count) return null;

  const totals = new Map<string, ReturnType<typeof zero>>();
  const rows: IncomeRow[] = [];
  for (const row of report.records) {
    if (!row || typeof row.incomeType !== 'string' || !row.incomeType) return null;
    if (!Object.hasOwn(labels, row.incomeType)) continue;
    const kind = row.incomeType as IncomeType;
    const {asset, symbol = '', time, income} = row;
    if (typeof asset !== 'string' || !/^[A-Z0-9]{1,20}$/.test(asset) ||
        typeof symbol !== 'string' || !Number.isSafeInteger(time) || time < start || time > end) return null;
    let value;
    try { value = decimalRational(income); } catch { return null; }
    const sum = totals.get(asset) ?? zero();
    sum[kind] = add(sum[kind], value);
    totals.set(asset, sum);
    rows.push({asset, symbol, time, kind, amount:exactDecimal(value)!});
  }
  return {start, end, totals, rows:rows.sort((a,b) => b.time - a.time)};
}

const localTime = (ms:number) => new Date(ms).toLocaleString('tr-TR');

export function IncomeHistory({account, disabled, read}: {
  account?: string;
  disabled: boolean;
  read: (command: CommandInput, done: (result: CommandResult) => void) => void;
}) {
  const [days, setDays] = useState(7);
  const [report, setReport] = useState<ReturnType<typeof incomeReport>>();
  const [limit, setLimit] = useState(25);
  function load() {
    if (!account || disabled) return;
    const end = Date.now() - 1000, start = end + 1 - days * 86400000;
    setReport(undefined);
    setLimit(25);
    read({operation:'QUERY_HISTORY', scope:{account_wide:true},
      parameters:{kind:'INCOME', start_ms:start, end_ms:end, page_size:1000, max_requests:20}},
      command => setReport(incomeReport(command, account, start, end)));
  }
  return <>
    <h2>Hesap geçmişi</h2>
    <p>Demo USD-M hesabındaki bot dışı işlemler de dahildir. Net sonuç, gerçekleşmiş kâr/zarar ile
      komisyon ve fonlama hareketlerini içerir. Açık pozisyon sonucu ve transferler hariçtir.</p>
    <div className="bot-actions">
      <select aria-label="Geçmiş aralığı" disabled={disabled} value={days}
        onChange={e => {setDays(Number(e.target.value)); setReport(undefined);}}>
        <option value={1}>Son 24 saat</option><option value={7}>Son 7 gün</option><option value={30}>Son 30 gün</option>
      </select>
      <button disabled={!account || disabled} onClick={load}>Geçmişi getir</button>
    </div>
    {report === null && <p role="alert">Geçmiş doğrulanamadı. Daha kısa bir aralık deneyin veya Kayıtlar bölümünü inceleyin.</p>}
    {report && <>
      <p role="status">{localTime(report.start)} – {localTime(report.end)} (yerel saat) · {report.rows.length
        ? report.rows.length + ' hareket' : 'Bu aralıkta kâr/zarar, komisyon veya fonlama hareketi yok.'}</p>
      {[...report.totals].map(([asset, sum]) => (
        <article className="bot-live-session" key={asset}>
          <strong>Net sonuç · {exactDecimal(add(add(sum.REALIZED_PNL, sum.COMMISSION), sum.FUNDING_FEE))} {asset}</strong>
          <p>Gerçekleşmiş kâr/zarar {exactDecimal(sum.REALIZED_PNL)} · Komisyon {exactDecimal(sum.COMMISSION)} · Fonlama {exactDecimal(sum.FUNDING_FEE)}</p>
        </article>
      ))}
      {report.rows.slice(0, limit).map((row, i) => (
        <article className="bot-live-session" key={i}>
          <strong>{row.symbol || 'Hesap'} · {labels[row.kind]} · {row.amount} {row.asset}</strong>
          <small>{localTime(row.time)}</small>
        </article>
      ))}
      {limit < report.rows.length && <button onClick={() => setLimit(limit + 25)}>Daha fazla göster</button>}
    </>}
  </>;
}

type JobsProps = {
  receipts: ReturnType<typeof jobReceipts>['receipts'];
  onDetail: (job: BotJob) => void;
};

export function JobRecords({receipts, onDetail}: JobsProps) {
  return (
    <>
      {receipts.map(({j, close, live, closed, submitted, resolved, recorded}) => {
        const cancellation = closed && cancellationText(closed);
        const observation = live && live.entry_observation?.status !== 'UNKNOWN' && entryReceipt(live);
        const problem = !resolved && jobProblem(j);
        return (
        <article className="bot-live-session" key={j.job_id}>
          <strong>{jobNames[j.action] ?? j.action}{j.action === 'CONFIRM' && j.state === 'SUCCEEDED' && !close && !recorded && !cancellation && !observation && ' · İlk yanıt'}</strong>
          {observation ? <p role="status"><strong>{live?.symbol}</strong> · {observation}</p> :
          cancellation ? <p role="status"><strong>{closed?.plan.symbol}</strong> · {cancellation}</p> :
          (close || recorded) && j.state === 'SUCCEEDED' ? null : <span className="bot-job-state" data-state={submitted ? "RECEIPT" : j.state}>
            {j.state === 'NEEDS_REVIEW' && resolved ? 'İlk yanıt alınamadı. Kapanış doğrulandı.' : submitted ? 'Giriş emri gönderildi. Gerçekleşme bu yanıtla doğrulanmadı.' : jobOutcome(j)}
          </span>}
          {recorded && <p>Güncel kapanış sonucu · Son doğrulanmış kayıt. Emir tamamen gerçekleşti. Risk rezervi bırakıldı.
            <small>{recorded}</small>
          </p>}
          {close && <p>
            {(close.operation ?? close.request?.operation) === 'REDUCE_POSITION' ? 'Güncel azaltma sonucu' : 'Güncel kapanış sonucu'} · {commandOutcome(close.state,close.close_phase)} {closePhase(close)}
            <small>{close.command_id}</small>
          </p>}
          <time>
            {new Date(j.updated_at * 1000).toLocaleString("tr-TR")}
          </time>
          {problem && <p>{problem}</p>}
          {j.timing&&<small>Kuyruk: {j.timing.queue_seconds.toFixed(1)} sn · Yürütme: {j.timing.run_seconds.toFixed(1)} sn</small>}
          <details>
            <summary onClick={() => onDetail(j)}>
              Sonuç ve işlem kimliği
            </summary>
            <small>{j.job_id}</small>
            <pre>{JSON.stringify(j.result, null, 2)}</pre>
          </details>
        </article>
      );})}
    </>
  );
}

type CommandsProps = {
  commands: BotSnapshot['commands'];
  disabled: boolean;
  onReconcile: (id: string) => void;
  onDetail: (id: string) => void;
};

function PositionReceipt({command}: {command: BotSnapshot['commands'][number]}) {
  const op = command.operation ?? command.request?.operation;
  if (op !== 'CLOSE_POSITION' && op !== 'REDUCE_POSITION') return null;
  const result = command.result;
  if (!result || typeof result !== 'object' || command.result_loaded === false) return null;
  const quantity = (key: string) => {
    const value = (result as Record<string,unknown>)[key];
    if (typeof value === 'string') {
      try { if (decimalRational(value).n >= 0n) return value; }
      catch { return '—'; }
    }
    return '—';
  };
  return <p>Son kayıtta gerçekleşen miktar {quantity('filled_quantity')} / {quantity('requested_quantity')}
    {' · Kalan pozisyon '}{quantity('remaining_quantity')}</p>;
}

export function CommandRecords({commands, disabled, onReconcile, onDetail}: CommandsProps) {
  return (
    <>
      {commands.map((c) => (
        <article className="bot-live-session" key={c.command_id}>
          <strong>
            {c.operation ?? c.request?.operation} · {commandOutcome(c.state,c.close_phase)}
          </strong>
          <small>{c.command_id}</small>
          <PositionReceipt command={c}/>
          {(c.operation ?? c.request?.operation) === 'CLOSE_POSITION' && (
            <p>{typeof c.request?.parameters?.session_id === 'string' && <small>{c.request.parameters.session_id}</small>}
              {c.state === 'APPLIED' && c.source_plan_state === 'CLOSED'
              ? 'Oturum kapandı.'
              : c.state === 'UNKNOWN' || c.state === 'SUBMITTING'
                ? c.close_phase === 'FULL_FILL' ? null : 'Kapanışın borsa teyidi bekleniyor.'
                : 'Kapanış sonucu'} {closePhase(c)}</p>
          )}
          <button
            disabled={disabled}
            onClick={() => onReconcile(c.command_id)}
          >
            Kimliğiyle sonucu sorgula
          </button>
          <details>
            <summary>Komut ayrıntısı</summary>
            {c.result_loaded===false&&<button disabled={disabled} onClick={() => onDetail(c.command_id)}>Kayıtlı ayrıntıyı yükle</button>}
            <pre>{JSON.stringify(c, null, 2)}</pre>
          </details>
        </article>
      ))}
    </>
  );
}
