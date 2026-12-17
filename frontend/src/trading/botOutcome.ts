import type { BotSnapshot, CommandResult, BotJob, BotStatus, LiveSession, PlanRow } from "./botApi";
const states: Record<string, string> = {
  SUCCEEDED: "Talep işlendi",
  PENDING: "Sırada",
  RUNNING: "İşleniyor",
  FAILED: "Başarısız",
  NEEDS_REVIEW: "İnceleme gerekiyor",
};
const outcomes: Record<string, string> = {
  APPLIED: "Uygulandı",
  REJECTED: "Borsa veya işlem kontrolü reddetti",
  UNKNOWN: "Sonuç belirsiz · inceleme gerekiyor",
  READ_FAILED: "Sorgu doğrulanamadı",
  FINAL_WITH_ERRORS: "Kısmi sonuç · hata var",
  NOT_SENT: "Gönderilmedi",
  EXPIRED: "Süresi doldu",
  CANCELED: "İptal edildi",
  MANAGING: "Pozisyon yönetiliyor",
  STOP_MOVED: "Yeni stop doğrulandı ve önceki stop kaldırıldı",
  TARGETS_UPDATED: "Hedefler güncellendi",
  STOP_POLICY_UPDATED: "Stop ayarları güncellendi",
  STOP_MOVE_REQUIRED: "Stop değişmedi · güncel korumayı kontrol edin",
  PROTECTION_REQUIRED: "Koruma eksik · pozisyonu kontrol edin",
  ENTRY_SUBMITTED: "Giriş gönderildi · koruma doğrulanıyor",
  CLOSED: "Kapandı",
  AUTHORIZED: "Plan yetkilendirildi",
  PENDING_APPROVAL: "Plan onay bekliyor",
  MONITOR_RESUMED: "Otomatik izleme sürüyor",
  MONITOR_BUDGET_DEFERRED: "Emir ve koruma doğrulaması sürüyor",
  PREPARED: "Ön kontrol hazır",
  SUBMITTING: "Teslimat bekleniyor",
};
export function commandOutcome(state: string, phase?: unknown): string {
  if (state === 'UNKNOWN' && phase === 'FULL_FILL') return 'Emir tamamen gerçekleşti. Oturum ve rezerv durumu henüz doğrulanmadı. Tekrar emir göndermeyin.';
  if (state === 'FINAL_WITH_ERRORS' && phase === 'NO_FILL') return 'Gerçekleşme yok';
  return Object.hasOwn(outcomes,state) ? outcomes[state] : 'Sonuç doğrulanamadı · ' + state;
}

export function jobOutcome(job: BotJob): string {
  if (job.state === "FAILED") {
    const diagnostic = (job.result as {diagnostic?: {category?: string; delivery_status?: string}} | null)?.diagnostic;
    const delivery = diagnostic?.category === 'EXCHANGE' ? diagnostic.delivery_status : job.delivery_status;
    if (delivery === 'REJECTED') return 'Borsa reddetti';
    if (delivery && ['UNKNOWN', 'NOT_SENT', 'READ_FAILED'].includes(delivery)) return outcomes[delivery];
    if (delivery || job.error_code === 'BOT_EXCHANGE_UNAVAILABLE') return 'Borsa teslimatı doğrulanamadı';
  }
  if (job.state !== "SUCCEEDED") return Object.hasOwn(states,job.state) ? states[job.state] : "İş durumu doğrulanamadı · " + job.state;
  const value: unknown = job.result;
  if (
    value &&
    typeof value === "object" &&
    "state" in value &&
    typeof value.state === "string"
  )
    return commandOutcome(value.state, 'close_phase' in value ? value.close_phase : undefined);
  return job.result_state
    ? commandOutcome(job.result_state, job.close_phase)
    : states.SUCCEEDED;
}

export function cancellationText(plan: PlanRow): string | undefined {
  const entry = plan.canceled_entry;
  if (!entry || plan.state !== 'CLOSED' || !plan.released_session_id) return;
  const reasons = new Map([
    ['OPERATOR', 'Seçili giriş emri için kullanıcı iptal talebi onaylandı.'],
    ['DEADLINE', 'Planın giriş süresi dolduğu veya süre doğrulanamadığı için bot iptal istedi.'],
    ['OUT_OF_RANGE', 'Fiyat veya emir süresi plan koşullarının dışına çıktığı için bot iptal istedi.'],
    ['REVOKED', 'Giriş yetkisi geçerliliğini kaybettiği için bot iptal istedi.'],
    ['SAFETY', 'Bot, girişin güvenli şekilde devam ettiğini doğrulayamadığı için iptal istedi.'],
    ['PARTIAL', 'Kısmi gerçekleşme sonrası bot kalan miktarın iptalini istedi.'],
  ]);
  const deadline = plan.approval_until;
  const reason = reasons.get(entry.reason ?? '') ?? ('Kesin iptal nedeni kaydedilmemiş.' +
    (deadline && deadline * 1000 < entry.observed_ms
      ? ' İptal gözlendiğinde giriş onayının süresi dolmuştu.' : ''));
  const summary = /^0+(?:\.0+)?$/.test(entry.filled)
    ? 'Giriş iptal edildi. Pozisyon açılmadı.'
    : 'Kısmi gerçekleşme sonrası kalan giriş iptal edildi.';
  return summary + ' Gerçekleşen miktar ' + entry.filled + ' / ' + entry.quantity +
    '. ' + reason + ' Son gözlem ' + new Date(entry.observed_ms).toLocaleString('tr-TR');
}

export const gradualLimitPolicy = 'Kısmi dolumda kalan miktar aynı emirde bekler. Plan süresi dolunca, çıkış başladığında veya güvenli takip sağlanamadığında bot kalanı iptal etmeye çalışır.';
export const partialLimitPolicy = 'Limit emri kısmen gerçekleşirse bot kalan miktarı iptal etmeye çalışır. İptal kesinleşene kadar ek dolum olabilir. Bot gerçekleşen miktarı yönetir.';

export function entryReceipt(session: LiveSession): string | undefined {
  const e = session.entry_observation;
  if (session.engine !== 'v2' || !e) return;
  const amount = 'Gerçekleşen miktar ' + e.filled + ' / ' + e.quantity;
  const time = ' · Son gözlem ' + new Date(e.observed_ms).toLocaleString('tr-TR');
  if (e.status === 'CANCELED') {
    const cause = e.cancel_reason === 'PARTIAL'
      ? 'Bot, kısmi gerçekleşme üzerine kalan miktarın iptalini istedi.'
      : e.cancel_reason === 'DEADLINE' ? 'Giriş süresi doldu veya doğrulanamadı.'
      : e.cancel_reason === 'OUT_OF_RANGE' ? 'Fiyat veya emir süresi plan sınırına ulaştı.'
      : e.cancel_reason === 'SAFETY' ? 'Girişin güvenli şekilde devam ettiği doğrulanamadı.'
      : 'Girişin kalan kısmı iptal edildi.';
    return amount + ' · İptal edilen miktar ' + e.unfilled + '. ' + cause + time;
  }
  if (e.status === 'FILLED') return 'Giriş tamamen gerçekleşti. ' + amount + time;
  if (e.cancel_pending) return amount + ' · Kalan miktarın iptali henüz doğrulanmadı.' + time;
  if (e.status === 'NEW' || e.status === 'PARTIALLY_FILLED')
    return amount + ' · Bekleyen miktar ' + e.unfilled + time;
  return amount + ' · Emir durumu ' + e.status + time;
}

type MonitorRow = NonNullable<BotStatus['monitors']>[number];
export function firstMonitorPending(row: MonitorRow, now: number, status?: BotStatus | null) {
  const started = row.monitor.started_ms;
  return row.monitor.health === 'NOT_OBSERVED' && !row.monitor_paused &&
    status?.worker === 'FRESH' && status.readiness?.progressing === true &&
    typeof started === 'number' && started <= now && now - started < 30000;
}

export const jobNames: Record<string, string> = {
  SNAPSHOT: "Hesap yenileme",
  ANALYZE_PROTECTION: "Koruma karşılaştırması",
  CONTEXT: "Bağlantı kontrolü",
  PREVIEW_PLAN: "Plan ön kontrolü",
  PREVIEW_COMMAND: "İşlem ön kontrolü",
  PREVIEW_CONTROL: "Bot yönetimi ön kontrolü",
  CONFIRM: "Kullanıcı onayı",
  RECONCILE: "Sonuç teyidi",
  SAVE_PLAN: "Plan taslağı",
  PREVIEW_PLAN_AUTHORIZATION: "Toplu giriş yetkisi",
  READ_COMMAND: "Hesap sorgusu",
};

export function closePhase({state, close_phase:phase}: CommandResult) {
  if (state === 'UNKNOWN' && phase === 'FULL_FILL') return null;
  if (phase === 'NO_FILL') return 'Emir dolmadan sona erdi.';
  if (phase === 'PARTIAL_FILL') return 'Emir kısmen gerçekleşti.';
  if (phase === 'FULL_FILL') return 'Emir tamamen gerçekleşti.';
  if (phase === 'POSITION_REMAINS' || phase === 'CLOSE_PARTITION_INCOMPLETE')
    return 'Kapanış tamamlanmadı. Son kontrolde pozisyon açıktı. Güncel miktarı Hesap bölümünde kontrol edin.';
  if (phase === 'CHILD_PENDING') return 'Azaltma emrinin sonucu bekleniyor.';
  if (phase === 'REDUCED_ENTRY_PENDING') return 'Pozisyon azaldı, giriş sonucu bekleniyor';
  if (phase === 'OTHER_REDUCTION_PENDING') return 'Kalan pozisyon için önceki azaltma emrinin sonucu bekleniyor';
  return phase;
}

export function jobReceipts(jobs: BotJob[], snapshot: BotSnapshot | null, status: BotStatus | null) {
  const reductionsByJob = new Map(snapshot?.commands.filter(c => c.confirmation_id).map(c => [c.confirmation_id, c]));
  const receipts = jobs.map(j => {
    const confirm = j.action === 'CONFIRM';
    const current = confirm && snapshot && snapshot.observed_at >= j.updated_at ? reductionsByJob.get(j.job_id) : undefined;
    const result = j.result as {state?:string;session_id?:string}|null;
    const submitted = confirm && j.state === 'SUCCEEDED' && (j.result_state ?? result?.state) === 'ENTRY_SUBMITTED';
    const interrupted = confirm && j.state === 'NEEDS_REVIEW' &&
      (j.error_code === 'WORKER_INTERRUPTED' || j.error_code === 'BOT_STORAGE_UNAVAILABLE' || j.error_code === 'BOT_RESULT_UNAVAILABLE');
    const sid = submitted ? j.receipt_session_id ?? result?.session_id : undefined;
    const live = sid || interrupted ? snapshot?.sessions.find(s => interrupted ? s.confirmation_id === j.job_id : s.session_id === sid) : undefined;
    const closed = sid || interrupted ? snapshot?.plans.find(p => p.state === 'CLOSED' && p.released_session_id &&
      (interrupted ? p.confirmation_id === j.job_id : p.released_session_id === sid)) : undefined;
    const archived = confirm && (interrupted || j.state === 'SUCCEEDED') && status?.worker === 'NOT_READY'
      ? status.recorded_closes?.[j.job_id] : undefined;
    const recorded = archived && /^cmd-[a-f0-9]{40}$/.test(archived) && (!current ||
      (current.command_id === archived && ['UNKNOWN','SUBMITTING'].includes(current.state))) ? archived : undefined;
    const close = recorded ? undefined : current;
    const confirmedClose = close?.request?.operation === 'CLOSE_POSITION' && close.state === 'APPLIED' && close.source_plan_state === 'CLOSED'
      && snapshot?.plans.some(p => p.state === 'CLOSED' && p.released_session_id && p.released_session_id === close.request.parameters?.session_id);
    const protectedFill = interrupted && live?.entry_observation?.status === 'FILLED' &&
      live.state === 'PROTECTED' && !live.monitor_paused && live.runtime_health?.state === 'MANAGING' &&
      status?.monitors?.some(m => m.session_id === live.session_id && !m.monitor_paused && m.monitor.health === 'FRESH');
    const resolved = confirmedClose || protectedFill || (interrupted && !!closed) || !!recorded;
    return {j, close, live, closed, submitted, resolved, recorded};
  });
  const reviewJobs = receipts.filter(({j,resolved}) => j.state === 'NEEDS_REVIEW' && !resolved).map(({j}) => j);
  const latestReview = reviewJobs.reduce<BotJob | undefined>((last, job) =>
    !last || job.updated_at > last.updated_at ? job : last, undefined);
  return {receipts, reviewJobs, latestReview};
}
