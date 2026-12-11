import {useEffect,useRef,useState} from 'react';
import {formatContractPrice} from './botReferencePrice';
import {useVisiblePolling} from './useVisiblePolling';
import {runBotJob,draftForServer,preflightDiagnosticMessage,type BotAnalytics,type BotAccountSettings} from './botApi';
import TicketEstimate from './TicketEstimate';
import {draftError,usesStop,usesTargets,type BotDraft} from './botPrototype';

function constraintLabel(code:string):string{
 const labels:Record<string,string>={
  ACCOUNT_SETTINGS_MISMATCH:'Seçilen kaldıraç veya teminat modu borsa hesabından farklı. Senaryo seçtiğiniz ayarlarla hesaplandı; hesap ayarı değiştirilmedi.',
  ACCOUNT_MODE_MISMATCH:'Seçilen pozisyon modu borsa hesabından farklı. Bu yalnız bir taslak senaryosudur; hesap modu değiştirilmedi.',
  CROSS_PORTFOLIO_REQUIRED:'Çapraz portföy etkisi tam doğrulanmadığı için likidasyon tahmini gösterilmiyor.',
  LIQUIDATION_UNAVAILABLE:'Likidasyon için gerekli basamak veya teminat bilgisi doğrulanamadı; tahmini değer üretilmedi.',
  ENTRY_CONDITION_WAITING:'Başlatma koşulu henüz sağlanmadı. Gösterilen piyasa senaryosu güncel Mark fiyatını kullanır.',
 };
 return Object.hasOwn(labels,code)?labels[code]:preflightDiagnosticMessage({category:'PREFLIGHT',reason:code})??'Bu senaryo işleme uygunluk onayı değildir. Borsa filtreleri ve risk koşulları ayrı ön kontrolde denetlenecek.';
}

export default function BotPlanAnalytics({draft,marketPrice,priceTick,active,enabled,owner,signal,readGate,onPending,onApplyAccountSettings}:{draft:BotDraft;marketPrice?:string;priceTick?:string;active:boolean;enabled:boolean;owner:string;signal:AbortSignal;readGate?:{current:boolean};onPending?:(pending:boolean)=>void;onApplyAccountSettings?:(settings:BotAccountSettings)=>void}){
 const effectiveDraft=draft.orderType==='MARKET'&&!draft.entry&&marketPrice?{...draft,entry:marketPrice}:draft;
 const key=JSON.stringify(draftForServer(draft)),validation=draftError(effectiveDraft),valid=!validation;
 const latest=useRef(key),inFlight=useRef(false),next=useRef(0),mounted=useRef(true);
 latest.current=key;
 const [result,setResult]=useState<{key:string;data:BotAnalytics}|null>(null),[error,setError]=useState<{key:string;text:string}|null>(null),[pending,setPending]=useState(false),[now,setNow]=useState(Date.now());
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
 useEffect(()=>{next.current=Date.now()+1200;},[key,active,enabled]);
 useVisiblePolling(async()=>{
  setNow(Date.now());
  if(signal.aborted||inFlight.current||readGate?.current||Date.now()<next.current)return;
  onPending?.(true);
  const requested=key;inFlight.current=true;setPending(true);next.current=Date.now()+5000;
  try{
   const job=await runBotJob<BotAnalytics>('ANALYZE_PLAN',{draft:draftForServer(effectiveDraft)},undefined,signal,owner);
   if(mounted.current&&!signal.aborted&&latest.current===requested){
    if(job.state!=='SUCCEEDED'||!job.result)throw Error('Hesaplama tamamlanmadı; kayıtlı talebi inceleyin.');
    setResult({key:requested,data:job.result});setError(null);setNow(Date.now());
    next.current=Date.now()+5000;
   }
  }catch(e){if(mounted.current&&!signal.aborted&&latest.current===requested){setError({key:requested,text:e instanceof Error?e.message:'Hesaplama doğrulanamadı.'});}next.current=Date.now()+30000;}
  finally{if(latest.current!==requested)next.current=Date.now()+1200;inFlight.current=false;onPending?.(false);if(mounted.current)setPending(false);}
 },()=>{},1000,active&&enabled&&valid);
 const data=result?.key===key?result.data:null;
 const age=data?Math.max(now,Date.now())/1000-Math.min(data.observed_at,(data.mark_local_time??data.mark_time)/1000):Infinity;
 const fresh=Boolean(data&&age>=0&&age<=15);
 const available=Boolean(data&&age>=0&&age<=60);
 const accountSettings:BotAccountSettings|null=available&&data&&Number.isSafeInteger(data.account_leverage)&&Number(data.account_leverage)>0&&['ISOLATED','CROSSED'].includes(data.account_margin??'')&&['one-way','hedge'].includes(data.account_position_mode??'')
  ?{leverage:data.account_leverage!,margin:data.account_margin as BotAccountSettings['margin'],positionMode:data.account_position_mode as BotAccountSettings['positionMode']}:null;
 const format=(v:string|undefined|null)=>v==null||!Number.isFinite(Number(v))?'—':new Intl.NumberFormat('tr-TR',{maximumFractionDigits:8,...(Number(v)!==0&&Math.abs(Number(v))<1e-8?{notation:'scientific' as const}:{})}).format(Number(v));
 const show=(v:string|undefined|null)=>available&&enabled?format(v):'—';
 const showPrice=(v:string|undefined|null)=>priceTick&&v&&available&&enabled?formatContractPrice(v,priceTick):show(v);
 const facts:[string,string|null|undefined][]=[[fresh?'Mark fiyatı · USDT':'Son hesaptaki Mark · USDT',data?.mark_price],['Seçilen bütçe · USDT',data?.requested_budget],['Planın hesaplanan nominali · USDT',data?.notional_ceiling],['Sunucunun nominal risk tavanı · USDT',data?.risk_notional_limit],['Başlangıç teminatı · USDT',data?.initial_margin],['İki yön masraf rezervi · USDT',data?.fee_reserve],usesStop(draft)?['Stop risk rezervi · USDT',data?.stop_risk]:['İzole teminat ve masraf riski · USDT',data?.isolated_risk]];
 if(draft.kind==='SINGLE') facts.unshift(['Giriş fiyatı · USDT',data?.entry_price]);
 if(data?.theoretical&&!data.estimate_unavailable)facts.push(['Teorik miktar · baz varlık',data.theoretical_quantity],['Lot adımına göre miktar',data.rounded_quantity]);
 if(draft.kind==='SINGLE'){
  facts.push(['Plan miktarı · baz varlık',data?.quantity]);
  if(usesTargets(draft)) facts.push(['Hedeflerde brüt kâr · USDT',data?.target_gross],['Hedef kârı − rezerv · USDT',data?.target_after_fee_reserve],['Brüt fiyat getirisi · %',data?.target_return_percent],['Rezerv sonrası ROE · %',data?.target_roe_percent]);
  if(usesStop(draft)) facts.push(['Stop sonucu − rezerv · USDT',data?.stop_after_fee_reserve]);
  if(usesStop(draft)&&usesTargets(draft)) facts.push(['Getiri / risk',data?.reward_risk]);
 }
 return <section className="bot-plan-analytics" data-fresh={fresh&&enabled} aria-label="Canlı plan hesaplaması"><header><h3>Canlı hesaplama</h3><small>{pending?'Güncelleniyor…':data?.estimate_unavailable&&enabled?'Sayısal tahmin üretilemedi':fresh&&enabled?'Taslak senaryosu hesaplandı':available&&enabled?'Son hesap · güncel değil':'Güncel hesaplama bekleniyor'}</small></header>
 <TicketEstimate draft={draft} mark={marketPrice??(fresh&&enabled?data?.mark_price:undefined)}/>
 {!available&&<p className="bot-note">Masraf rezervi ve likidasyon için güncel hesap verisi ve sözleşme kuralları bekleniyor.</p>}
 {!valid?<p>{draft.orderType==='MARKET'&&!effectiveDraft.entry?'Market hesabı güncel Mark fiyatını bekliyor.':validation}</p>:!enabled?<p>Hesap bağlantısı hazır olduğunda hesaplama güncellenecek.</p>:data?.state==='WAITING_CONDITION'?<p>Başlatma koşulu henüz sağlanmadı; miktar ve risk sonucu hazır değil.</p>:<>
 {error?.key===key&&<p role="status" className="bot-field-error">{error.text}</p>}
 {available&&!fresh&&enabled&&<p role="status" className="bot-warning">Son hesap {Math.floor(age)} saniye önce. Aşağıdaki değerler güncel piyasa fiyatı değildir; yeni veri bekleniyor.</p>}
 {accountSettings&&onApplyAccountSettings&&<div className="bot-note"><p>Hesaptaki ayarlar: {accountSettings.leverage}x · {accountSettings.margin} · {accountSettings.positionMode}. Hesap ayarı değiştirilmez.</p>{onApplyAccountSettings&&<button type="button" disabled={!fresh||!enabled||(draft.kind==='NEUTRAL'&&accountSettings.positionMode!=='hedge')} onClick={()=>onApplyAccountSettings(accountSettings)}>Hesaptaki ayarları taslağa aktar</button>}</div>}
 {data?.state==='SCENARIO'&&<p className="bot-note">Taslak senaryosudur; işlem uygunluğu ayrı ön kontrolde belirlenir.</p>}
 {available&&data?.constraints?.map(code=><p className="bot-warning" key={code}>{constraintLabel(code)}</p>)}
 {data?.estimate_unavailable&&<p role="status">Bu senaryo için lot ve risk doğrulanamadı. Giriş fiyatı ve sözleşme koşullarını inceleyin.</p>}
 {data?.theoretical&&!data.estimate_unavailable&&<p className="bot-warning">Bu değerler teoriktir. Lot/minimum tutar veya risk koşulları geçilmeden emir miktarı olarak kullanılamaz.</p>}
 {available&&enabled&&<dl aria-label="Hesap verisiyle tahmin">{data?.fee_reserve!=null&&<div><dt>Tahmini iki yön masrafı</dt><dd>{show(data.fee_reserve)} USDT</dd></div>}
 {data?.liquidation?.map(p=><div key={p.direction}><dt>{p.direction} tahmini likidasyon · USDT</dt><dd>{Number(p.estimated_liquidation)>0?showPrice(p.estimated_liquidation):'Pozitif eşik hesaplanmadı'}</dd></div>)}</dl>}
 {data&&<details><summary>Hesap verisiyle plan ayrıntıları</summary><dl>{facts.filter(([,value])=>value!=null).map(([label,value])=><div key={label}><dt>{label}</dt><dd>{label.includes('Mark')||label.startsWith('Giriş fiyatı')?showPrice(value):show(value)}</dd></div>)}</dl></details>}
 {data?.pnl_unavailable&&<p>Risk ve getiri hesabı için açık limit fiyatı seçin.</p>}{data&&data.strategy!=='SINGLE'&&<p>Grid için teminat ve likidasyon tam envanter senaryosudur. Kâr ve miktar, hücrelerin dolum yoluna bağlıdır; tek bir hedef kârı gösterilmez.</p>}
 </>}
 {data&&<p className="bot-note">Hesap verisi: {new Date(data.observed_at*1000).toLocaleTimeString('tr-TR')} · Hesaplama: {new Date((data.calculated_at??data.observed_at)*1000).toLocaleTimeString('tr-TR')}</p>}
 <details><summary>Hesaplama varsayımları</summary><p className="bot-note">Yeni sonuçtan 5 saniye sonra tekrar hesaplanır. 15 saniyeyi aşan sonuç “güncel değil” olarak işaretlenir; 60 saniyeden eski sonuç kaldırılır. Bu hesap emir veya işlem onayı değildir. Likidasyon model tahminidir{data?.margin_mode==='CROSSED'?'; çapraz modda kullanılabilir teminatın tamamı hesaba katılır':''}. Masraf rezervi motorun %0,1 × iki yön varsayımıdır; gerçek komisyon ve funding sonucu değiştirebilir.</p></details></section>;
}
