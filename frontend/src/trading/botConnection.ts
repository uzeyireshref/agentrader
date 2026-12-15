import type {BotStatus,LiveSession} from './botApi';
export function monitorIsStale(health:LiveSession['runtime_health'],nowMs:number):boolean{
 if(!health)return true;
 const legacyHealthy=['MANAGING','GRID_RUNNING','NEUTRAL_RUNNING','ENTRY_PENDING','GRID_DRAINING','NEUTRAL_DRAINING'].includes(health.state);
 const stamp=typeof health.last_success_at==='number'?health.last_success_at:legacyHealthy?health.observed_at:0;
 const age=nowMs/1000-stamp;
 return !Number.isFinite(stamp)||stamp<=0||age<0||age>30;
}
export function workerCanRead(status:BotStatus|null|undefined):boolean{
 return status?.enabled === true && status.worker === 'FRESH' &&
  (status.error_code == null || status.error_code === 'WORKER_READINESS_STORAGE_UNAVAILABLE');
}
export function workerIssue(status:BotStatus|null|undefined):string|null{
 if(!status?.enabled)return 'Bot bağlantısı kapalı.';
 if(status.worker!=='FRESH')return 'Hesap bağlantısı kapalı. Bağlantı kurulduğunda hesabı yenileyebilirsiniz.';
 const issues:Record<string,string>={WORKER_READINESS_STORAGE_UNAVAILABLE:'Yeni risk doğrulanamıyor. Hesap ve izinli koruma işlemleri ayrı kontrollerle kullanılabilir.',EXECUTION_BUSY:'İşlem motoru başka bir süreçte kullanılıyor. Yeni talep göndermeden bağlantının hazır olmasını bekleyin.',BOT_MONITOR_UNAVAILABLE:'Oturum takibi doğrulanamadı. Kayıtlı oturumları inceleyin.',BOT_STORAGE_UNAVAILABLE:'İşlem kayıtlarına erişilemiyor. Bağlantı düzelene kadar yeni talep gönderilmez.',DEMO_CREDENTIALS_REQUIRED:'Demo hesap bağlantısı yapılandırılmamış.'};
 return status.error_code?(issues[status.error_code]??'Hesap bağlantısında hata var. Ayrıntı kodu: '+status.error_code):null;
}

const protectiveOperations = new Set([
 'REDUCE_POSITION', 'CLOSE_POSITION', 'CREATE_NATIVE_TRAILING', 'DISABLE_CANCEL_TIMER',
 'REFRESH_CANCEL_TIMER', 'CANCEL_SELECTED_ORDERS', 'BATCH_CANCEL_ORDERS',
]);

export function isProtectiveOperation(operation: string): boolean {
 return protectiveOperations.has(operation);
}

export function workerCanExecute(status: BotStatus | null, protective = false): boolean {
 if (!workerCanRead(status) || !status) return false;
 if (protective && status.protection_enabled === true) return true;
 return status.error_code == null && status.execution_enabled === true &&
  (status.readiness === undefined || (status.readiness?.state === 'READY' &&
   status.readiness.live === true && status.readiness.progressing === true &&
   Array.isArray(status.readiness.reasons) && status.readiness.reasons.length === 0));
}

export function workerCanPreviewNewRisk(status: BotStatus | null): boolean {
 if (!status || !workerCanRead(status)) return false;
 if (workerCanExecute(status)) return true;
 // A genuinely read-only worker can still provide a draft preflight.
 const reasons = status.readiness?.reasons;
 return status.error_code == null && status.execution_enabled === false &&
  (status.readiness === undefined || (Array.isArray(reasons) && reasons.includes('READ_ONLY') &&
   !reasons.some(reason => ['ENTRY_HALTED', 'FINANCIAL_DELIVERY_UNCERTAIN', 'RESTORE_RECONCILIATION_REQUIRED'].includes(reason))));
}

export function pairIntentHeaders() {
  const intent = crypto.randomUUID().replaceAll('-', '');
  document.cookie = 'agentrader_pair_intent=' + intent + '; Path=/; SameSite=Strict; Max-Age=43260' + (location.protocol === 'https:' ? '; Secure' : '');
  return {'X-Agentrader-Pair-Intent': intent};
}
