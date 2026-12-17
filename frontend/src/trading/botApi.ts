import {canKeepRemainder, effectivePlanDraft, type BotDraft} from './orderDraft';
export type BotJob<T = unknown> = {
  duplicate?: boolean;
  job_id: string;
  action: string;
  state: string;
  created_at: number;
  updated_at: number;
  error_code: string | null;
  result: T | null;
  automatic_resend: false;
  result_loaded?: boolean;
  result_state?: string | null;
  close_phase?: 'FULL_FILL';
  receipt_session_id?: string;
  preflight_reason?: string;
  delivery_status?: string | null;
  timing?:null|{started_at:number;finished_at:number|null;queue_seconds:number;run_seconds:number};
};
export type BotStatus = {
  settled_reductions?: string[];
  recorded_closes?: Record<string, string>;
  progress?:{phase:string;updated_at:number}|null;
  enabled: boolean;
  worker: string;
  execution_enabled: boolean;
  protection_enabled?: boolean;
  monitors?: {session_id:string;symbol:string;monitor_paused:boolean;terminal_entry?:string;monitor:{started_ms?:number;health:'FRESH'|'STALE'|'STOPPED'|'NOT_OBSERVED';state?:string;last_success_at?:number|null;last_position?:{amount:string;observed_at:number}}}[] | null;
  readiness?: {state:string;reasons:string[];progressing:boolean;live:boolean};
  error_code: string | null;
  environment: string;
  product: string;
  queue?: {pending:number;running:number;oldest_pending_age_seconds:number|null};
};
export type CommandInput = {
  operation: string;
  scope: Record<string, unknown>;
  parameters: Record<string, unknown>;
};
export type PlanRow = {
  confirmation_id?: string;
  canceled_entry?: {quantity:string; filled:string; observed_ms:number; reason:string|null};
  released_session_id?: string;
  stop_triggered?: boolean;
  stop_without_fill?: boolean;
  stop_with_fill?: boolean;
  state: string;
  approval_until?: number | null;
  digest: string;
  plan: {
    plan_id: string;
    version: number;
    symbol: string;
    direction: string;
    targets?: {price:string; fraction:string}[];
    management?: Partial<StopPolicy>;
    expires_at?: string;
    execution?: { strategy: string };
  };
};
type CloseLot = {min_qty:string; max_qty:string; step_size:string};
export type CloseStatus = {
  position_side:string;
  direction:string|null;
  broker_verified:{
    position_amount:string;
    market_lot:CloseLot|null;
    protections:{client_algo_id:string;type:string;state:string;broker_algo_id?:number}[];
  }|null;
  local_protections?:{client_algo_id:string;type:string;intent_state:string;delivery_status?:string|null;response_code?:number|null;
    last_broker_record?:{algo_id:number;state:string|null}|null;
    observed_broker_record?:{algo_id:number;state:string|null};
    evidence_source?:'DETAIL'|'OPEN_LIST'|'DETAIL_AND_OPEN_LIST';
    evidence_reason?:string;
    evidence_observed_at?:number;
    broker_observations?:{source:string;algo_id:number;state:string|null;broker_update_time_ms:number|null}[];
    evidence_status?:'VERIFIED'|'UNVERIFIED'|'MISSING'|'NOT_SENT'}[];
  effective_lot:CloseLot|null;
  next_quantity:string;
  blocker:string|null;
  lot_blocker:string|null;
  pending_orders:{client_order_id:string;intent_state:string|null;broker_status:string|null}[];
  pending_plan_exit?:{remaining:string;outside_order:string};
  reservation_state:string|null;
};
export type GridLayout = {
  lower:string;upper:string;notional_ceiling:string;fee_reserve:string|null;
  legs:{side:'LONG'|'SHORT';cells:number;quantity:string}[];
};
export type GridPerformance = GridLayout & {
  pending:number;filled_exits:number;gross:string|null;commission:string|null;net:string|null;
};
export type LiveSession = {
  confirmation_id?: string;
  entry_observation?: {status:string; quantity:string; filled:string; unfilled:string; observed_ms:number; cancel_reason?:string|null; cancel_pending?:boolean};
  session_id: string;
  symbol: string;
  engine: string;
  state: string;
  monitor_paused?: boolean;
  runtime_health?: {
    state:string;observed_at:number;last_success_at?:number|null;
    diagnostic?:{code?:number|null;category?:string};read_attempt?:number;
    close_status?:CloseStatus[];net_position_amount?:string;
    session_id?:string;grid?:GridPerformance;grid_position?:string;grid_positions?:Record<string,string>;
  } | null;
  monitor_pause?:{reason?:string;observed_at?:number;diagnostic?:{code?:number|null}}|null;
  plan_ref: { plan_id: string; version: number; digest: string };
  plan: PlanRow["plan"];
};
export type ExchangePosition = {
  settings?: BotAccountSettings;
  management?: {
    session_id: string;
    observed_at: number;
    protections: {type:'STOP_MARKET'|'TAKE_PROFIT_MARKET'; trigger:string; source:'PAIRED'|'OPEN_LIST'}[];
    planned_stop: string | null;
    protection_basis?: string;
    active_targets?: {price:string;fraction:string}[];
    completed_targets?:number;
    closed_quantity?:string;
    exit_pending?:boolean;
    stop_policy?:StopPolicy;
    policy_revision?:number;
    target_revision?:number;
    planned_targets: string[];
  };
  symbol: string;
  positionAmt: string;
  positionSide: string;
  entryPrice?: string;
  markPrice?: string;
  liquidationPrice?: string;
  initialMargin?: string;
  positionInitialMargin?: string;
  analytics?:{roe_percent:string|null;liquidation_distance_percent:string|null};
  maintMargin?: string;
  unRealizedProfit?: string;
  unrealizedProfit?: string;
};
export type ExchangeOrder = {
  symbol: string;
  positionSide?: string;
  status?: string;
  algoStatus?: string;
  time?: number;
  createTime?: number;
  updateTime?: number;
  executedQty?: string;
  closePosition?: boolean | string;
  reduceOnly?: boolean | string;
  timeInForce?: string;
  management?: {
    session_id: string;
    role: string;
    amend: 'PRICE_QUANTITY'|'QUANTITY'|null;
    cancel: boolean;
  };
  clientOrderId?: string;
  clientAlgoId?: string;
  orderId?: number;
  algoId?: number;
  type?: string;
  orderType?: string;
  side: string;
  origQty?: string;
  quantity?: string;
  triggerPrice?: string;
  price?: string;
};
export type CommandResult = {
  confirmation_id?: string;
  close_phase?: string | null;
  source_plan_state?: string | null;
  result_loaded?: boolean;
  command_id: string;
  state: string;
  operation?: string;
  request: CommandInput;
  parameters?: Record<string, unknown>;
  prepared_details?: Record<string, unknown>;
  result?: unknown;
};
export type BotSnapshot = {
  product?: string;
  environment?: string;
  finished_at?:number;
  symbol?:string;
  settings?: BotAccountSettings|null;
  mark?: {symbol:string;price:string;time:number;observed_at:number}|null;
  account_ref: string;
  observed_at: number;
  account: {
    totalWalletBalance?: string;
    availableBalance?: string;
    totalUnrealizedProfit?: string;
  };
  positions: ExchangePosition[];
  orders: ExchangeOrder[];
  algo_orders: ExchangeOrder[];
  sessions: LiveSession[];
  plans: PlanRow[];
  commands: CommandResult[];
  risk_limits: Record<string, string | number | null>;
  entry_halted: boolean;
};
export type BotAccountSettings={leverage:number;margin:'ISOLATED'|'CROSSED';positionMode:'one-way'|'hedge'};
export type BotAnalytics={grid?:GridLayout;account_leverage?:number;account_margin?:string;account_position_mode?:string;estimate_unavailable?:boolean;constraints?:string[];theoretical?:boolean;requested_budget?:string;theoretical_quantity?:string;rounded_quantity?:string;state:string;symbol:string;observed_at:number;calculated_at?:number;mark_price:string;mark_time:number;mark_local_time?:number;strategy?:string;margin_mode?:string;collateral?:string;initial_margin?:string;fee_reserve?:string;stop_risk?:string|null;isolated_risk?:string|null;notional_ceiling?:string;risk_notional_limit?:string|null;quantity?:string;entry_price?:string;pnl_at_mark?:string;target_gross?:string;target_after_fee_reserve?:string;stop_after_fee_reserve?:string;target_roe_percent?:string|null;target_return_percent?:string|null;pnl_unavailable?:string;reward_risk?:string|null;liquidation?:{direction:string;estimated_liquidation:string}[];execution_authorized:false;order_sent:false};
type ReviewBase = {
  account_ref: string;
  expires_at: number;
  review_digest: string;
  risk_limits: Record<string, string | number | null>;
};
export type BotReviewResult = ReviewBase &
  (
    | {
        kind: "PLAN";
        payload: { draft: BotDraft; authorize_only?: boolean };
        data: {
          plan?:{expires_at?:string};
          grid?:GridLayout;
          preflight: {
            state: string;
            quantity?: string;
            seed_quantity?: string;
          };
        };
      }
    | {
        kind: "COMMAND";
        payload: { authorize_only?: false; kind?: never };
        data: CommandResult;
      }
    | {
        kind: "CONTROL";
        payload: { kind: string; close_position?:boolean; authorize_only?: false; basis?:string;stop?:string;session_id?:string;
          targets?:{price:string;fraction:string}[] } & Partial<StopPolicy>;
        data: {
          request?: never;
          old_stop?:string;old_pnl?:string;new_pnl?:string;target?:string;quantity?:string;
          old_targets?:{price:string;fraction:string}[];
          stages?:{price:string;quantity:string;pnl:string}[];
          completed_targets?:number;closed_quantity?:string;
          new_stop?:string;entry_stop?:string;old_policy?:StopPolicy;
          levels?:{price:string;fraction:string}[];
          plan_ref?:LiveSession['plan_ref'];
          session_id: string;
          symbol: string;
          engine: string;
          state: string;
        };
      }
  );
export type StopPolicy = {
  break_even_after_target:number|null;
  trailing:{activation_price:string;distance_bps:string;min_step_bps:string}|null;
};
const messages: Record<string, string> = {
  UNAUTHORIZED: "Yerel web erişim anahtarıyla oturum açın.",
  PRIVATE_API_DISABLED: "Web erişim anahtarı yapılandırılmamış.",
  BOT_DISABLED: "Bot bağlantısını sunucu ayarlarında etkinleştirin.",
  BOT_WORKER_READ_ONLY:
    "Worker salt okunur modda; Demo yürütmesi için açıkça --execute-demo ile başlatılmalı.",
  EXECUTION_CONTEXT_UNVERIFIED:
    "İşlem günlüğünün ortamı doğrulanmamış. Ayrılmış bir Demo veritabanı kullanın.",
  DEMO_CREDENTIALS_REQUIRED:
    "Demo borsa anahtarı ve secret worker ortamında birlikte tanımlanmalı.",
  BOT_VALIDATION_OR_PREFLIGHT_REJECTED:
    "Plan, hesap, risk, filtre veya sahiplik ön kontrolü reddetti. Alanları ve hesap durumunu yeniden inceleyin.",
  BOT_EXCHANGE_UNAVAILABLE:
    "Borsa yanıtı doğrulanamadı. Sonucu mevcut kimlikle kontrol edin; yeni emir göndermeyin.",
  BOT_TIMER_PRIORITY_REQUIRED:
    "Timer kontrolü öncelikli; yeni iş gönderilmedi. Timer durumunu inceleyin veya mevcut onay akışıyla kapatın. İş otomatik tekrarlanmaz.",
  BOT_TIMER_CONTEXT_CHANGED:
    "Timer bağlamı doğrulanamadı; yeni iş gönderilmedi. Kayıtlı timer ve hesap bağlamını inceleyin.",
  CHART_SOURCE_CHANGED: "Grafik çizimi değişti. Planı yeniden aktarın.",
  REVIEW_EXPIRED_OR_RISK_CHANGED:
    "Önizlemenin süresi doldu veya risk profili değişti. Yeniden önizleyin.",
  PLAN_PREFLIGHT_CHANGED:
    "Ön kontrol sonucu değişti. Güncel planı yeniden önizleyin.",
  WORKER_INTERRUPTED: "İşlem sırasında bot durdu. Talep yeniden gönderilmedi. Yeni onay vermeden önce Hesap bölümünü kontrol edin.",
  BOT_STORAGE_UNAVAILABLE: "Bot işlem kayıtlarına erişemedi. Yeni emir vermeden önce Hesap bölümünde emirleri ve pozisyonları kontrol edin.",
  BOT_RESULT_UNAVAILABLE: "İlk işlem sonucu kaydedilemedi. Yeniden onaylamadan önce Hesap bölümünde emirleri ve pozisyonları kontrol edin.",
};
export class BotApiError extends Error {
  constructor(public code: string,diagnostic?:unknown) {
    super((code==='BOT_VALIDATION_OR_PREFLIGHT_REJECTED'?preflightDiagnosticMessage(diagnostic):null) ?? exchangeDiagnosticMessage(diagnostic) ?? exchangeDeliveryMessage(diagnostic) ?? messages[code] ?? "İşlem tamamlanamadı: " + code);
  }
}
export function jobProblem(job:BotJob):string|null {
 const result=job.result as {diagnostic?:unknown;state?:string;reason?:string;delivery_status?:string}|null;
 const reason=job.preflight_reason;
 if(job.action==='CONFIRM' && job.state==='SUCCEEDED' && (result?.state??job.result_state)==='NOT_SENT')
  return preflightDiagnosticMessage({category:'PREFLIGHT',reason:result?.delivery_status==='NOT_SENT'?result.reason:reason}) ?? 'Emir gönderilmedi. İşlem kaydını ve açık pozisyonu kontrol edin.';
 if(!job.error_code && job.state!=='FAILED')return null;
 const diagnostic=result?.diagnostic??(reason?{category:'PREFLIGHT',reason}:{category:'EXCHANGE',delivery_status:job.delivery_status});
 return new BotApiError(job.error_code??'BOT_JOB_FAILED',diagnostic).message;
}
export function preflightDiagnosticMessage(value:unknown):string|null{
 if(!value||typeof value!=='object')return null;
 const d=value as Record<string,unknown>;
 if(d.category!=='PREFLIGHT'||typeof d.reason!=='string')return null;
 const reasons:Record<string,string>={
  ENTRY_PRICE_DEFERRED:'Son kontrolde fiyat veya bütçe koşulu değişti. Güncel fiyatla önizlemeyi yenileyin.',
  REQUEST_BUDGET_PRE_DISPATCH:'Gönderim öncesi kontroller için ayrılan süre doldu. İşlem kayıtlarını ve hesap durumunu kontrol edin.',
  LOCAL_RATE_LIMIT:'Ortak sorgu sınırına ulaşıldı. Emir gönderilmedi. Açık pozisyonu kontrol edin.',
  ENTRY_PREFLIGHT_READ_FAILED:'Gönderim öncesi borsa verileri okunamadı. Hesap görünümünü yenileyin.',
  SETTING_LEVERAGE_LIMIT:'Seçilen kaldıraç sözleşmenin bu hesap için izin verdiği en yüksek kaldıracı aşıyor. Daha düşük kaldıraç seçin.',
  SETTING_ACTIVE_SESSION:'Bot açık bir oturumu yönetiyor. Hesap ayarını değiştirmeden önce oturumun durumunu inceleyin.',
  SETTING_SCOPE_UNVERIFIED:'Ayarın etkilediği pozisyonlar okunamadı. Hesabı yenileyip tekrar inceleyin.',
  SETTING_OPEN_POSITION:'Ayarın etkilediği kapsamda açık pozisyon var. Sembol ayarları için sözleşmeyi, pozisyon modu için USD-M ve COIN-M hesaplarını inceleyin.',
  SETTING_OPEN_ORDER:'Ayarın etkilediği kapsamda açık emir var. Normal ve koşullu emirleri inceleyin. Pozisyon modu iki vadeli ürün hesabını etkiler.',
  ACCOUNT_MODE_UNVERIFIED:'Borsadan Tek yön / Hedge bilgisi alınamadı. Hesabı yenileyip pozisyon modunu kontrol edin.',
  ACCOUNT_NOT_ELIGIBLE:'Hesabın işlem yetkisi doğrulanamadı. Demo hesap ve API işlem izinlerini kontrol edin.',
  ACCOUNT_MODE_MISMATCH:'Planın Tek yön / Hedge seçimi hesapla uyuşmuyor. Hesap modunu kontrol edip plan ayarını düzeltin; hesap modu otomatik değiştirilmez.',
  ACCOUNT_SETTINGS_MISMATCH:'Planın kaldıraç veya teminat modu hesap ayarıyla uyuşmuyor. İşlem özetindeki ayar farkını inceleyip onaylayın veya hesaptaki ayarları taslağa aktarın.',
  ACCOUNT_NOT_FLAT:'Bu giriş için hesapta açık pozisyon veya emir bulunmamalı. Hesap ve Emirler sekmelerini inceleyin; mevcut işlemler otomatik kapatılmaz.',
  POSITION_QUANTITY_MISMATCH:'Borsadaki pozisyon miktarı botun gerçekleşme kayıtlarıyla uyuşmuyor. Hesabı yenileyin ve açık pozisyonları işlem geçmişiyle karşılaştırın.',
  POSITION_OWNERSHIP_UNVERIFIED:'Hesaptaki açık bir pozisyon bot oturumuyla eşleştirilemedi. Hesap bölümünde diğer semboller dahil açık pozisyonları ve etkin oturumları karşılaştırın.',
  ORDER_OWNERSHIP_UNVERIFIED:'Açık bir normal emir bot oturumuyla eşleştirilemedi. Emirler bölümünde diğer semboller dahil açık emirleri kontrol edin.',
  ALGO_OWNERSHIP_UNVERIFIED:'Açık bir koşullu emir bot oturumuyla eşleştirilemedi. Emirler bölümünde diğer semboller dahil stop ve hedef emirlerini kontrol edin.',
  SYMBOL_PLAN_ACTIVE:'Bu sembolde başka bir plan zaten onaylanmış veya etkin. Yeni girişten önce mevcut planın durumunu kontrol edin.',
  TARGET_SYMBOL_OCCUPIED:'Bu sembolde mevcut pozisyon, açık emir veya bot oturumu var. Yeni bağımsız giriş açılamaz. Hesap ve Emirler sekmelerinde mevcut işlemi inceleyin.',
  SESSION_STOP_DISABLED:'Açık pozisyonun planında Stop Loss kapalı. Bot başka bir sembolde giriş için riski doğrulayamadı. Giriş emrinin bittiğini, otomatik teminat eklemenin kapalı olduğunu ve açık kâr veya zarar dahil izole bakiyenin bakım teminatını aştığını kontrol edin.',
  SESSION_PROTECTION_UNVERIFIED:'Mevcut bir oturumun koruma emirleri doğrulanamadı. Hesap bölümünde stop ve hedef emirlerini kontrol edin.',
  SESSION_ENTRY_CONFLICT:'Botta kapanmış görünen bir giriş emri borsada hâlâ açık. Yeni emir vermeden önce Hesap bölümünde açık emirleri ve gerçekleşen miktarı kontrol edin.',
  ISOLATED_AUTO_MARGIN_UNVERIFIED:'Stop Loss kapalıysa izole marjinde otomatik teminat eklemenin kapalı olduğu doğrulanmalı.',
  SNAPSHOT_STALE:'Güncel hesap veya fiyat verisi doğrulanamadı. Hesabı yenileyip yeniden önizleyin.',
  PLAN_TIME_INVALID:'Planın başlangıç zamanı ileride veya giriş süresi dolmuş. Sunucu saatini kontrol edip yeni bir önizleme oluşturun.',
  SYMBOL_FILTERS_UNVERIFIED:'Borsanın sözleşme kuralları doğrulanamadı. Sembolü kontrol edip önizlemeyi yenileyin.',
  SYMBOL_NOT_TRADING:'Sözleşme işleme açık görünmüyor. Borsadaki işlem durumunu kontrol edin.',
  CONTRACT_UNSUPPORTED:'USDT sürekli vadeli sözleşmesi doğrulanamadı. Sözleşme türünü ve fiyat para birimini kontrol edin.',
  ORDER_TYPE_UNSUPPORTED:'Sözleşme, giriş veya koruma için gereken emir türünü desteklemiyor. Emir türlerini kontrol edin.',
  BRACKETS_UNVERIFIED:'Hesabın kaldıraç ve bakım teminatı basamakları doğrulanamadı. Hesabı yenileyin.',
  BRACKET_LIMIT:'Toplam pozisyon büyüklüğü veya kaldıraç, izin verilen basamağı aşıyor. Açık pozisyonları ve planı kontrol edin.',
  MULTI_ASSETS_UNVERIFIED:'Hesabın çoklu varlık modu doğrulanamadı. Hesap ayarlarını yenileyin.',
  COLLATERAL_UNVERIFIED:'Kullanılabilir USDT teminatı hesaplanamadı. Bakiye ve teminat uygunluğunu kontrol edip hesabı yenileyin.',
  PEER_SETTINGS_UNVERIFIED:'Açık oturumun ayarları doğrulanamadı. Pozisyon modunu, kaldıracı ve teminat türünü kontrol edin.',
  SYMBOL_SETTINGS_UNVERIFIED:'İşlem açılacak sembolün hesap ayarları doğrulanamadı. Hesabı yenileyip kaldıracı ve teminat türünü kontrol edin.',
  SYMBOL_RISK_RESTRICTED:'Borsanın bu sözleşmedeki risk kısıtlaması nedeniyle yeni pozisyon açılamıyor.',
  SYMBOL_ORDER_LIMIT:'Bu sözleşmenin açık emir sınırı aşılacak. Normal ve koşullu emirleri kontrol edin.',
  ORDER_COUNT_UNVERIFIED:'Borsadan gelen açık emir listesi doğrulanamadı. Normal ve koşullu emirleri yenileyip tekrar önizleyin.',
  COLLATERAL_INSUFFICIENT:'Doğrulanmış kullanılabilir USDT teminatı, işlem ve masraf rezervini karşılamıyor. Bütçeyi ve açık işlemlerin teminatını inceleyin.',
  BUDGET_TOO_SMALL:'Bütçe, sözleşmenin miktar adımına uygun pozitif miktar üretmiyor. Bütçeyi ve sözleşme limitlerini inceleyin.',
  GRID_BUDGET_TOO_SMALL:'Toplam grid bütçesi, her hücrenin asgari emir tutarı veya miktar adımını karşılamıyor. Grid bütçesini, aralık sayısını ve sözleşme limitlerini kontrol edin; bütçe otomatik artırılmaz.',
  GRID_PRICE_OUTSIDE_BAND:'Güncel Mark fiyatı grid bandının dışında. Alt/üst bandı ve referans fiyatını kontrol edin.',
  TRIGGER_WOULD_FIRE:'Koşullu emir güncel fiyatta hemen tetiklenir. Tetik fiyatını ve fiyat kaynağını kontrol edin.',
  PRICE_OUTSIDE_PROTECTION:'Güncel fiyat stop ve hedef aralığında değil. Giriş referansını, stopu ve hedefleri inceleyin.',
  PRICE_DRIFT_EXCEEDED:'Güncel fiyat, onaylanan referansa göre sapma toleransını aşıyor. Referans fiyatını ve toleransı inceleyip yeniden önizleyin.',
  PRICE_FILTER_REJECTED:'Giriş, stop veya hedef fiyatı sözleşmenin fiyat adımına ya da fiyat sınırına uymuyor. Referans fiyatını yeniden aktarın ve diğer fiyatların adımlarını kontrol edin.',
  PRICE_MATCH_UNBOUNDED:'Yeni giriş için açık limit fiyatı seçin. priceMatch onaylanan fiyat sınırını taşıyamaz.',
  LIQUIDATION_UNAVAILABLE:'İzole likidasyon eşiği mevcut bakım teminatı basamaklarıyla doğrulanamadı.',
  LOT_SIZE_REJECTED:'Hesaplanan miktar sözleşmenin lot adımına veya miktar sınırına uymuyor. Bütçeyi, hedef dağılımını ve sözleşme filtrelerini kontrol edin.',
  REVERSE_SOURCE_LOT_UNSUPPORTED:'Kaynak pozisyon güncel lot sınırlarıyla tek bir MARKET emrinde kapatılamıyor.',
  MIN_NOTIONAL_REJECTED:'Hesaplanan emir tutarı borsanın minimum emir tutarının altında. Miktar adımı ve masraf/sapma rezervleri bütçeyi küçültebilir; bütçe ile sunucu risk sınırlarını birlikte kontrol edin.',
  NOTIONAL_LIMIT:'Plan sunucunun nominal risk tavanını aşıyor. Bütçeyi ve mevcut maruziyeti inceleyin.',
  POSITION_COUNT_LIMIT:'İzin verilen pozisyon sayısı sınırı aşılıyor. Mevcut oturumları inceleyin.',
  TRADE_RISK_LIMIT:'İşlem başına stop kaybı ve masraf toplamı risk sınırını aşıyor. Bütçeyi ve stop mesafesini inceleyin.',
  TOTAL_RISK_LIMIT:'Toplam açık risk ve masraf rezervi sınırı aşılıyor. Mevcut pozisyonlarla birlikte plan bütçesini inceleyin.',
  DAILY_LOSS_LIMIT:'Günlük kayıp ve planlanan risk toplamı günlük sınırı aşıyor. Günlük sonuçları ve açık riski inceleyin.',
  LIQUIDATION_BUFFER:'Stop tetiklenmeden likidasyon gerçekleşebilir. Stop ile tahmini likidasyon arasında gerekli güvenlik mesafesi yok. Kaldıraç, teminat ve stop ayarlarını inceleyin.',
 };
 return Object.hasOwn(reasons,d.reason)?reasons[d.reason]:null;
}
export function exchangeDiagnosticMessage(value:unknown):string|null{
 if(!value||typeof value!=='object')return null;
 const d=value as Record<string,unknown>;
 if(d.category!=='EXCHANGE'||d.delivery_status!=='REJECTED')return null;
 const explanations:Record<number,string>={
  [-4047]:'Bu sözleşmede açık emir varken teminat modu değiştirilemez.',
  [-4048]:'Bu sözleşmede açık pozisyon varken teminat modu değiştirilemez.',
  [-4067]:'Açık emir bulunduğu için hesap pozisyon modu değiştirilemez. USD-M ve COIN-M emirlerini inceleyin.',
  [-4068]:'Açık pozisyon bulunduğu için hesap pozisyon modu değiştirilemez. USD-M ve COIN-M pozisyonlarını inceleyin.',
  [-2019]:'Kullanılabilir teminat yetersiz. Bütçeyi ve açık emirlerin ayırdığı teminatı kontrol edip yeniden önizleyin.',
  [-2027]:'Seçilen kaldıraç için pozisyon sınırı aşılıyor. Pozisyon büyüklüğünü ve hesap kaldıraç basamağını inceleyin.',
  [-4061]:'Emrin pozisyon yönü hesap moduyla uyuşmuyor. Tek yön / Hedge modunu kontrol edip yeniden önizleyin.',
  [-1111]:'Fiyat veya miktar hassasiyeti borsa kuralına uymuyor. Sözleşmenin fiyat adımı ve miktar adımını kontrol edin.',
  [-4164]:'Emir tutarı sözleşmenin asgari nominal tutarını karşılamıyor. Bütçeyi ve sözleşme limitlerini kontrol edip yeniden önizleyin.',
 };
 return typeof d.code==='number'?explanations[d.code]??null:null;
}

function exchangeDeliveryMessage(value: unknown): string | null {
 const diagnostic = value as {category?: string; delivery_status?: string; reason?:string} | null;
 if (diagnostic?.category !== 'EXCHANGE') return null;
 switch (diagnostic.delivery_status) {
  case 'NOT_SENT': return diagnostic.reason==='LOCAL_RATE_LIMIT'
    ? 'Botun istek sınırına ulaşıldı. Bu istek Binance’e gönderilmedi. Lütfen bir süre bekleyin.'
    : 'Borsaya gönderilmedi. Kayıtlı talebin ayrıntılarını inceleyin.';
  case 'UNKNOWN': return messages.BOT_EXCHANGE_UNAVAILABLE;
  case 'READ_FAILED': return diagnostic.reason==='READ_BUDGET_EXPIRED'
    ? 'Binance Demo verileri ayrılan sürede okunamadı. Hesap ve açık oturumların durumunu kontrol edin.'
    : 'Binance Demo verisi okunamadı. Hesap verileri güncellendiğinde tekrar kontrol edin.';
  case 'REJECTED': return 'Borsa talebi reddetti. Kayıtlı ayrıntıları inceleyin.';
  default: return null;
 }
}
export async function botRequest<T>(path: string, body?: unknown,timeoutMs=15000, signal?:AbortSignal, owner?:string,
  diagnostic?: {background?: boolean; resultAttempt?: string}): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);
  const requestSignal = signal ? AbortSignal.any([controller.signal, signal]) : controller.signal;
  try {
  const response = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    credentials: "same-origin",
    headers: {
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
      ...(owner === undefined ? {} : { "X-Agentrader-Session-Owner": owner }),
      ...(diagnostic?.background ? { "X-Agentrader-Background": "1" } : {}),
      ...(diagnostic?.resultAttempt ? { "X-Agentrader-User-Attempt": diagnostic.resultAttempt } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
    signal: requestSignal,
  });
  const data = await response.json();
  if (!response.ok)
    throw new BotApiError(data?.error?.code ?? "HTTP_" + response.status);
  return data;
  } finally { clearTimeout(timeout); }
}
export class BotJobTrackingError extends Error {
  constructor(public requestId:string,public jobId:string|null,cause:unknown){
    super((jobId?`Talebin sonucu henüz doğrulanamadı. İş kimliği: ${jobId}.`:
      `Gönderim sonucu doğrulanamadı. Talep kimliği: ${requestId}.`)+
      ' Talep otomatik yeniden gönderilmedi; Kayıtlar bölümünden sonucu kontrol edin.'+
      (cause instanceof Error?` (${cause.message})`:''), { cause });
  }
}
export function verifyJob(job: BotJob, action: string, id?: string) {
  if (!validJobSummaryRow(job) || job.action !== action || (id !== undefined && job.job_id !== id))
    throw new Error("İş kimliği veya işlem türü doğrulanamadı.");
}
export async function runBotJob<T = unknown>(
  action: string,
  payload: Record<string, unknown>,
  onQueued?: (job: BotJob<T>) => void,
  signal?: AbortSignal,
  owner?: string,
  manualSnapshot = false,
): Promise<BotJob<T>> {
  const requestId=crypto.randomUUID();
  let job:BotJob<T>;
  try { job = await botRequest<BotJob<T>>("/api/bot/jobs", {
    request_id: requestId,
    action,
    payload,
  }, undefined, signal, owner, {background: action === 'ANALYZE_PLAN' || (action === 'SNAPSHOT' && !manualSnapshot)});
    verifyJob(job, action);
  } catch(error) {
    if(error instanceof BotApiError)throw error;
    throw new BotJobTrackingError(requestId,null,error);
  }
  onQueued?.(job);
  const resultAttempt = manualSnapshot || (action !== 'SNAPSHOT' && action !== 'ANALYZE_PLAN' && job.duplicate)
    ? requestId : undefined;
  const deadline=performance.now()+90000;
  for (let i = 0; i < 90 && performance.now()<deadline && ["PENDING", "RUNNING"].includes(job.state); i++) {
    await new Promise((resolve) => setTimeout(resolve, 1000));
    signal?.throwIfAborted();
    try {
      const detail = await botRequest<BotJob<T>>(
        "/api/bot/jobs/" + encodeURIComponent(job.job_id), undefined, undefined, signal, owner, {resultAttempt},
      );
      verifyJob(detail, action, job.job_id);
      job = detail;
    } catch(error) { throw new BotJobTrackingError(requestId,job.job_id,error); }
    onQueued?.(job);
  }
  if (job.state === "FAILED")
    throw new BotApiError(job.error_code ?? "BOT_JOB_FAILED",(job.result as {diagnostic?:unknown}|null)?.diagnostic);
  return job;
}
export function draftForServer(draft: BotDraft) {
  const copy = structuredClone(effectivePlanDraft(draft));
  if (canKeepRemainder(copy)) copy.keepRemainder = copy.keepRemainder ?? true;
  else delete copy.keepRemainder;
  if (copy.options?.tif === "GTD")
    return {
      ...copy,
      options: {
        ...copy.options,
        expires_ms: Date.parse(copy.options.expires),
      },
    };
  return copy;
}


export function parseJobSummary(value: unknown): BotJob[] {
 const jobs = (value as {jobs?:unknown} | null)?.jobs;
 if (!Array.isArray(jobs) || !jobs.every(validJobSummaryRow))
  throw new Error('İş kayıtları doğrulanamadı.');
 return jobs;
}

function validJobSummaryRow(value: unknown): value is BotJob {
 if (!value || typeof value !== 'object') return false;
 const row = value as Partial<BotJob>;
 const timing = row.timing;
 return typeof row.job_id === 'string' && row.job_id.length > 0 &&
  typeof row.action === 'string' && typeof row.state === 'string' &&
  Number.isFinite(row.created_at) && Number.isFinite(row.updated_at) &&
  (row.error_code === null || typeof row.error_code === 'string') &&
  (row.result_loaded === undefined || typeof row.result_loaded === 'boolean') &&
  (row.result_state == null || typeof row.result_state === 'string') &&
  (row.preflight_reason == null || typeof row.preflight_reason === 'string') &&
  (row.delivery_status == null || typeof row.delivery_status === 'string') &&
  (timing == null || (Number.isFinite(timing.started_at) && Number.isFinite(timing.queue_seconds) &&
   Number.isFinite(timing.run_seconds) && (timing.finished_at === null || Number.isFinite(timing.finished_at))));
}
