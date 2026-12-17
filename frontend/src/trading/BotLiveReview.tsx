import {useEffect,useRef,useState,type RefObject} from 'react';
import {decimalRational,exactDecimal,multiply,subtract} from '../exactGeometry';
import {useModalDialog} from '../useModalDialog';
import {GridSummary} from './GridTicket';
import BotReview from './BotReview';
import {policyText,sameProtection} from './ProtectionEditor';
import BotCommandSummary from './BotCommandSummary';
import {jobProblem,type BotJob,type BotReviewResult} from './botApi';
import {canKeepRemainder} from './orderDraft';
import {jobOutcome, gradualLimitPolicy, partialLimitPolicy} from './botOutcome';
function StopReview({review}:{review:Extract<BotReviewResult,{kind:'CONTROL'}>}) {
 const {old_stop,new_stop,quantity,old_policy,old_pnl,new_pnl,entry_stop}=review.data;
 return <>
   <p>Miktar {quantity} · Stop {old_stop} → {new_stop}</p>
   <p>Stopta tahmini brüt sonuç {old_pnl} → {new_pnl} USDT</p>
   {review.payload.kind==='MOVE_TO_ENTRY' ? <p>Stop, giriş ortalamasından fiyat adımına yuvarlanır. Hedefler ve takip ayarları korunur.</p> :
    <>
     <p>Mevcut · {policyText(old_policy??{})}</p>
     <p>Yeni · {policyText(review.payload)}</p>
     <p>Mevcut stop korunur. Bot çalışırken stopu yalnızca sıkılaştırır.</p>
     {!sameProtection(old_policy?.trailing,review.payload.trailing) && review.payload.trailing &&
       <p>Takip yeni ayarlarla başlar. Önceki en iyi fiyat sıfırlanır.</p>}
     {review.payload.break_even_after_target && <p>Seçilen hedef dolunca kalan miktar için giriş stopu {entry_stop}. Fiyat bu seviyeyi geçmişse bot piyasa emriyle kapatabilir.</p>}
    </>}
   <small>Ücret, fonlama ve kayma nedeniyle net zarar oluşabilir.</small>
 </>;
}
function targetPercent(fraction:string) {
 return exactDecimal(multiply(decimalRational(fraction),decimalRational('100')))?.replace('.',',');
}

function TargetReview({review}:{review:Extract<BotReviewResult,{kind:'CONTROL'}>}) {
 const {target,old_stop,quantity,old_targets,stages}=review.data;
 const rows=review.payload.targets;
 const last=rows?.at(-1);
 const unchanged=target && last && subtract(decimalRational(target),decimalRational(last.price)).n===0n;
 return <>
  <p>Stop {old_stop} korunur. Pozisyon miktarı {quantity}.</p>
  <h4>Mevcut hedefler</h4>
  {old_targets?.map((t,i)=><p key={i}>{i+1}. hedef · {t.price} · %{targetPercent(t.fraction)}</p>)}
  <h4>Yeni hedefler</h4>
  {rows?.map((t,i)=><p key={i}>{i+1}. hedef · {t.price} · %{targetPercent(t.fraction)} · Miktar {stages?.[i]?.quantity} · Tahmini brüt {stages?.[i]?.pnl} USDT</p>)}
  <p>{unchanged?'Borsadaki son hedef değişmez.':'Yeni TP doğrulandıktan sonra eski TP iptal edilir.'}
   {rows && rows.length>1 && ' Ara hedeflerde bot piyasa emriyle pozisyonu azaltır.'} Güncelleme sonrası pozisyon artırılamaz.</p>
 </>;
}

export default function BotLiveReview({review,positionNote,onClose,onConfirm,pending,canExecute,error,onRepreview,confirmationAttempted=false,confirmation,onCheckConfirmation,onShowRecords,returnFocus,fallbackFocus}:{review:BotReviewResult;positionNote?:string;onClose:()=>void;onConfirm:()=>void;pending:boolean;canExecute:boolean;error?:string;onRepreview?:()=>void;confirmationAttempted?:boolean;confirmation?:BotJob;onCheckConfirmation?:()=>void;onShowRecords?:()=>void;returnFocus?:HTMLElement|null;fallbackFocus?:RefObject<HTMLElement|null>}){
 const ref=useRef<HTMLDialogElement>(null);useModalDialog(ref,{opener:returnFocus,fallback:fallbackFocus});const [ack,setAck]=useState(false),[now,setNow]=useState(Date.now());
 useEffect(()=>{const timer=setInterval(()=>setNow(Date.now()),500);return()=>clearInterval(timer);},[]);
 useEffect(()=>{setAck(false);},[review.review_digest]);
 const attempted=confirmationAttempted||Boolean(confirmation);
 const canRenew=!attempted||(confirmation?.state==='FAILED'&&['PLAN_PREFLIGHT_CHANGED','REVIEW_EXPIRED_OR_RISK_CHANGED','BOT_WORKER_READ_ONLY'].includes(confirmation.error_code??''));
 const confirmationError=confirmation && jobProblem(confirmation);
 const remaining=Math.max(0,Math.floor(review.expires_at-now/1000));const ready=review.kind!=='PLAN'||review.data.preflight.state==='READY';
 return <dialog ref={ref} className="bot-position-dialog" aria-labelledby="live-review-title" onCancel={e=>{e.preventDefault();if(!pending)onClose();}}><header><h2 id="live-review-title">Binance Demo · işlem onayı</h2><button disabled={pending} onClick={onClose}>{attempted?'Pencereyi kapat':'Vazgeç'}</button></header><p>Bu onay gerçek Demo hesabında işlem yapabilir. Gerçek para hesabı değildir.</p><p>Kalan süre: {remaining} sn · Hesap: {review.account_ref.slice(0,12)}…</p>
 {review.kind==='PLAN'&&review.data.plan?.expires_at&&<p>Planın yeni giriş yetkisi en geç {new Date(review.data.plan.expires_at).toLocaleString('tr-TR')} tarihinde sona erer. Onay penceresi ayrı sürelidir; açık pozisyonun koruma yönetimi bu giriş süresinden ayrıdır.</p>}
 {!remaining&&!attempted&&<p role="alert" className="bot-warning">Bu önizlemenin süresi doldu. Bu pencereden onay gönderilmedi. Güncel ön kontrol oluşturup yeni sonucu ayrıca onaylayın.</p>}
 {attempted&&<section aria-label="Onay talebinin sonucu" aria-live="polite"><p role="status">{confirmation?jobOutcome(confirmation):'Gönderilen onayın sonucu doğrulanıyor.'}</p>{confirmation&&<small>İş kimliği: {confirmation.job_id}</small>}{confirmationError&&<p role="alert" className="bot-warning">{confirmationError}</p>}{(!confirmation||['PENDING','RUNNING','NEEDS_REVIEW'].includes(confirmation.state))&&<p>Yeni emir göndermeyin. Sürenin dolması, gönderilen talebi iptal etmez. Sonuç mevcut iş kimliğiyle izlenir.</p>}</section>}
 {positionNote && <p>{positionNote}</p>}
 {review.kind==='PLAN' && canKeepRemainder(review.payload.draft) &&
   <p className="bot-warning">{review.payload.draft.keepRemainder ? gradualLimitPolicy : partialLimitPolicy}</p>}
 {review.payload.authorize_only&&<p role="alert">Yalnız süreli plan yetkisi verilir; bu adım emir göndermez. Yetkili planın toplu gönderimi ayrıca önizleme ve onay gerektirir.</p>}{review.kind==='PLAN'?<><BotReview draft={review.payload.draft}/>{review.payload.draft.kind!=='SINGLE'&&<p className="bot-warning">Stop pozisyonu kapatır. Bekleyen grid emirlerini worker iptal eder. Bağlantı kesilirse bu emirler yeniden pozisyon açabilir.</p>}<h3>Hesap ön kontrolü</h3><p>Durum: {review.data.preflight.state}</p>
 {review.data.grid&&<GridSummary layout={review.data.grid} symbol={review.payload.draft.symbol}/>}
 {review.data.preflight.seed_quantity!=null?<p>Başlangıç miktarı {review.data.preflight.seed_quantity}</p>:
 review.data.preflight.quantity!=null&&<p>Hesaplanan miktar: {review.data.preflight.quantity}</p>}</>:<>{review.kind==='COMMAND'?<BotCommandSummary command={review.data}/>:<><h3>{{MOVE_TO_ENTRY:'Stopu maliyete çek',CHANGE_STOP_POLICY:'Stop ayarları',CHANGE_TARGETS:'Take Profit ve hedef payları',TIGHTEN_STOP:'Stop Loss sıkılaştır',REVIEW_ENTRY_HALT:'Kapanmış GRID için hesap giriş kilidini kaldır',HALT_ENTRY:'Yeni girişleri durdur',STOP_GRID:'Gridi durdur',RESUME_MONITOR:'Otomatik izlemeyi devam ettir'}[review.payload.kind]??review.payload.kind}</h3><p>Sözleşme: {review.data.symbol}</p>
 {review.data.completed_targets && <p>{review.data.completed_targets} hedef tamamlandı · Kapanan {review.data.closed_quantity?.replace('.',',')} · Kalan {review.data.quantity?.replace('.',',')}. Değişiklik yalnız kalan miktara uygulanır.</p>}
 {review.payload.kind==='CHANGE_STOP_POLICY'||review.payload.kind==='MOVE_TO_ENTRY'?<StopReview review={review}/>:
 review.payload.kind==='CHANGE_TARGETS'?<TargetReview review={review}/>
 :review.payload.kind==='TIGHTEN_STOP'?<>
 <p>Stop {review.data.old_stop} → {review.payload.stop} · Miktar {review.data.quantity}</p>
 <p>Stopta tahmini brüt sonuç {review.data.old_pnl} → {review.data.new_pnl} USDT</p>
 <p>Yeni stop mevcut miktarı korur. Doğrulandıktan sonra önceki stop kaldırılır. Hedef {review.data.target} değişmez. Stop tetiklenirse pozisyon kapanabilir.</p>
 <p>Bu değişiklikten sonra bot üzerinden pozisyon artırılamaz.</p>
 </>:<p>{review.payload.kind==='REVIEW_ENTRY_HALT'?'Boş hesap ve terminal teslimler tekrar doğrulanınca incelenen HALT kaydı kaldırılır. Yeni plan için ayrı onay gerekir.':review.payload.kind==='STOP_GRID'?(review.payload.close_position?'Grid durdurulacak ve pozisyonun kapanışı denetlenecek.':'Yeni grid girişleri durdurulacak; mevcut pozisyonun koruması bırakılacak.'):review.payload.kind==='RESUME_MONITOR'?'Önce salt okunur uzlaştırma yapılır. Uygun durum doğrulanırsa mevcut oturumun otomatik yönetimi yeniden başlar.':'Yeni giriş yetkisi kaldırılır; pozisyon kendiliğinden kapanmaz.'}</p>}</>}<details><summary>Teknik parametreler ve ön kontrol ayrıntıları</summary><pre>{JSON.stringify(review.kind==='COMMAND'?{parameters:review.data.request.parameters,details:review.data.prepared_details}:review.payload.kind==='REVIEW_ENTRY_HALT'?review.data:review.payload,null,2)}</pre></details></>}
 {error&&error!==confirmationError&&<p role="alert" className="bot-warning">{error}</p>}<details><summary>Risk sınırları ve ön kontrol ayrıntıları</summary><pre>{JSON.stringify(review.kind==='PLAN'?review.data.preflight:review.risk_limits,null,2)}</pre></details><label className="bot-check"><input type="checkbox" checked={ack} disabled={pending||attempted||!remaining} onChange={e=>setAck(e.target.checked)}/>Bu kapsamı Binance Demo hesabında uygulamayı onaylıyorum.</label>{!attempted&&!canExecute&&<p role="alert">Worker şu anda yeni işlem onayı kabul etmiyor.</p>}{!ready&&<p role="alert">Giriş koşulu henüz hazır değil; yeniden önizleyin.</p>}<button className="bot-primary" disabled={!ack||pending||attempted||!remaining||!canExecute||!ready} onClick={onConfirm}>{pending?'Sonuç teyidi bekleniyor…':attempted?'Onay talebi gönderildi':!remaining?'Önizlemenin süresi doldu':'Demo hesabında uygula'}</button>{onRepreview&&canRenew&&(!remaining||Boolean(error)||Boolean(confirmationError))&&<button type="button" disabled={pending} onClick={()=>{setAck(false);onRepreview();}}>Güncel ön kontrol oluştur</button>}{attempted&&onCheckConfirmation&&<button type="button" disabled={pending} onClick={onCheckConfirmation}>Kayıtlı onayı sorgula</button>}{attempted&&onShowRecords&&<button type="button" disabled={pending} onClick={onShowRecords}>Talebi Kayıtlar bölümünde incele</button>}</dialog>;
}
