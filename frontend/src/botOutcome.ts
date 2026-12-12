import type { BotJob, PlanRow } from "./botApi";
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
  ENTRY_SUBMITTED: "Giriş gönderildi · koruma doğrulanıyor",
  CLOSED: "Kapandı",
  AUTHORIZED: "Plan yetkilendirildi",
  PENDING_APPROVAL: "Plan onay bekliyor",
  MONITOR_RESUMED: "Otomatik izleme sürüyor",
  MONITOR_BUDGET_DEFERRED: "Emir ve koruma doğrulaması sürüyor",
  PREPARED: "Ön kontrol hazır",
  SUBMITTING: "Teslimat bekleniyor",
};
export function commandOutcome(state: string): string {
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
    return commandOutcome(value.state);
  return job.result_state
    ? commandOutcome(job.result_state)
    : states.SUCCEEDED;
}

export function cancellationText(plan: PlanRow): string | undefined {
  const entry = plan.canceled_entry;
  if (!entry || plan.state !== 'CLOSED' || !plan.released_session_id) return;
  const reasons = new Map([
    ['DEADLINE', 'Planın giriş süresi dolduğu veya süre doğrulanamadığı için bot iptal istedi.'],
    ['OUT_OF_RANGE', 'Fiyat veya emir süresi plan koşullarının dışına çıktığı için bot iptal istedi.'],
    ['REVOKED', 'Giriş yetkisi geçerliliğini kaybettiği için bot iptal istedi.'],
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
