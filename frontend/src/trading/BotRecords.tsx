import {jobProblem, type BotJob, type BotSnapshot} from './botApi';
import {entryReceipt, cancellationText, commandOutcome, jobOutcome, closePhase, jobNames, type jobReceipts} from './botOutcome';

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

export function CommandRecords({commands, disabled, onReconcile, onDetail}: CommandsProps) {
  return (
    <>
      {commands.map((c) => (
        <article className="bot-live-session" key={c.command_id}>
          <strong>
            {c.operation ?? c.request?.operation} · {commandOutcome(c.state,c.close_phase)}
          </strong>
          <small>{c.command_id}</small>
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
