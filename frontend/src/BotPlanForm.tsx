import {useRef,useState,useId,type ReactNode} from 'react';
import {draftValidation} from './botDraftValidation';
import GridTicket from './GridTicket';
import ExecutionTicket from './ExecutionTicket';
import SingleManagement from './SingleManagement';
import PlanTrailing from './PlanTrailing';
import LimitTicketOptions from './LimitTicketOptions';
import {canKeepRemainder,defaultExecution,defaultGrid,draftError,effectiveProtectionDraft,requiresInitialStop,usesStop,usesTargets,updateBotDraft,type BotDraft} from './botPrototype';
import {formatContractPrice,botReferencePrice, orderReferencePrice, type OrderPriceFilter} from './botReferencePrice';

import type {BotAccountSettings,CommandInput} from './botApi';
import {reportFormFailure} from './clientDiagnostics';

import { gradualLimitPolicy, partialLimitPolicy } from './botOutcome';
export default function BotPlanForm({draft,onDraft,onPreview,symbols=[],pending=false,canPreview=true,canSave=true,children,marketPrice,markExpiresAt,priceTick,priceFilter,marketPending,accountSettings,settingsStale,onSettingPreview,commandDisabled}:{draft:BotDraft;onDraft:(d:BotDraft)=>void;onPreview:(mode:'SAVE_PLAN'|'PREVIEW_PLAN_AUTHORIZATION'|undefined, draft:BotDraft)=>void;symbols?:string[];pending?:boolean;canPreview?:boolean;canSave?:boolean;children?:ReactNode;marketPrice?:string;markExpiresAt?:number;priceTick?:string;priceFilter?:OrderPriceFilter;marketPending?:boolean;accountSettings?:BotAccountSettings|null;settingsStale?:boolean;onSettingPreview?:(command:CommandInput)=>void;commandDisabled?:(op:string)=>boolean}){
 const [submitted,setSubmitted]=useState(false);
 const formRef=useRef<HTMLFormElement>(null),errorId=useId();
 const single=draft.kind==='SINGLE', market=single&&draft.orderType==='MARKET';
 const automaticMark=market&&!draft.entry;
 const missingMark=()=>automaticMark&&(!marketPrice||(markExpiresAt!==undefined&&Date.now()>markExpiresAt));
 const waitingForMark=missingMark();
 const effectiveDraft=market&&!draft.entry&&marketPrice?{...draft,entry:marketPrice}:draft;
 const validation=draftValidation(effectiveDraft,priceFilter??priceTick),errors=submitted&&!waitingForMark?validation.fields:{};
 const submit=(mode?:'SAVE_PLAN'|'PREVIEW_PLAN_AUTHORIZATION')=>{
  if (missingMark() || pending || (mode==='SAVE_PLAN' ? !canSave : !canPreview)) return;
  setSubmitted(true);
  if(validation.message){
   const action=mode==='SAVE_PLAN'?'PLAN_SAVE':mode==='PREVIEW_PLAN_AUTHORIZATION'?'PLAN_AUTHORIZATION':'PLAN_PREVIEW';
   reportFormFailure(action,'FORM_INVALID',draft);
   requestAnimationFrame(()=>{
    const form=formRef.current;
    const invalid=form?.querySelector<HTMLElement>('[aria-invalid="true"]');
    const target=invalid??form?.querySelector<HTMLElement>('[data-validation-summary]');
    let parent=target?.parentElement;while(parent){if(parent instanceof HTMLDetailsElement)parent.open=true;parent=parent.parentElement;}
    target?.focus();
   });
   return;
  }
  onPreview(mode,effectiveProtectionDraft(effectiveDraft));
 };
 const referencePrice=marketPrice?(priceFilter?orderReferencePrice(marketPrice,priceFilter):botReferencePrice(marketPrice,priceTick)):null;
 const update=(patch:Partial<BotDraft>)=>onDraft(updateBotDraft(draft,patch));
 const execution=draft.execution??defaultExecution;
 const stopRequired=requiresInitialStop(draft);
 const stopEnabled=usesStop(draft);
 const targetEnabled=usesTargets(draft);
 const changes:{label:string;command:CommandInput}[]=[];
 if(accountSettings){
  const scope={symbol:draft.symbol};
  if(accountSettings.positionMode!==execution.positionMode)
   changes.push({label:'Pozisyon modu · USD-M ve COIN-M → '+execution.positionMode,command:{operation:'SET_POSITION_MODE',scope:{affected_products:['USD-M','COIN-M']},parameters:{enabled:execution.positionMode==='hedge'}}});
  if(accountSettings.margin!==execution.margin)
   changes.push({label:draft.symbol+' · Teminat → '+execution.margin,command:{operation:'SET_MARGIN_TYPE',scope,parameters:{margin_type:execution.margin}}});
  if(/^\d+$/.test(execution.leverage)&&Number(execution.leverage)>=1&&Number.isSafeInteger(Number(execution.leverage))&&accountSettings.leverage!==Number(execution.leverage))
   changes.push({label:draft.symbol+' · Kaldıraç → '+execution.leverage+'×',command:{operation:'SET_LEVERAGE',scope,parameters:{leverage:Number(execution.leverage)}}});
 }
 const field=(name:'entry'|'amount'|'stop'|'target',label:string)=><label>{label}
   <input name={name} autoComplete="off" inputMode="decimal" required value={draft[name]}
     aria-invalid={Boolean(errors[name])} aria-describedby={errors[name]?errorId+'-'+name:undefined}
     onChange={e=>update({[name]:e.target.value})}/>
   {errors[name]&&<small className="bot-field-error" id={errorId+'-'+name}>{errors[name]}</small>}
 </label>;
 const executionFields=(section:'settings'|'trigger'|'advanced')=>
   <ExecutionTicket section={section} draft={draft} onChange={update} errors={errors} errorId={errorId}/>;
 return <aside className="bot-ticket">
  <header><h2>Yeni Demo planı</h2></header>
  <form ref={formRef} noValidate onSubmit={e=>{e.preventDefault();submit();}}>
   {submitted&&!waitingForMark&&validation.message&&<p className="bot-field-error bot-validation-summary" data-validation-summary tabIndex={-1} role="alert">{Object.keys(errors).length?validation.message:draftError(effectiveDraft)}</p>}
   <fieldset className="bot-live-fieldset" disabled={pending}>
    <div className="bot-ticket-editor">
    <section className="bot-plan-step" aria-label="Sözleşme ve referans">
     <div className="bot-field-grid">
      <label>Sözleşme<select name="symbol" value={draft.symbol} onChange={e=>update({symbol:e.target.value})}>
       {Array.from(new Set([draft.symbol,...symbols])).map(s=><option key={s}>{s}</option>)}
      </select></label>
      <div className="bot-mark-reference">
       <span>{marketPrice?<>Mark <strong>{formatContractPrice(marketPrice,priceFilter?.tickSize??priceTick)}</strong> USDT · Güncel</>:marketPending?'Mark alınıyor…':'Güncel Mark bekleniyor'}</span>
       {!market&&marketPrice&&<button type="button" disabled={!referencePrice} onClick={()=>{if(referencePrice)update({entry:referencePrice});}}>Referans fiyatına aktar</button>}
      </div>
     </div>
     {single&&!market&&<p className="bot-note">{draft.options?.tif==='GTX'&&!draft.options.priceMatch
       ? 'GTX yalnız deftere yazılır. Mark’ın altında alış veya üstünde satış için fiyat mesafesi sapma sınırına takılmaz. Stop, hedef ve borsa filtreleri geçerlidir.'
       : 'Mark ile limit fiyatı arasındaki izin verilen fark '+execution.driftBps+' baz puan. Uzakta bekleyen emir için GTX seçeneğini inceleyin.'}</p>}
    </section>
    <section className="bot-plan-step" aria-label="Yön ve ayarlar">
      {draft.kind!=='NEUTRAL'&&<div className="bot-direction" role="group" aria-label="Demo işlem yönü">
       {(['Long','Short'] as const).map(side=><button type="button" key={side} aria-pressed={draft.side===side} onClick={()=>update({side})}>{side}</button>)}
      </div>}
     <div className="bot-ticket-settings">{executionFields('settings')}</div>
     <div className="bot-account-comparison">
      <span>{accountSettings?(settingsStale?'Son kayıtta ':'Hesapta ')+accountSettings.leverage+'× · '+(accountSettings.margin==='ISOLATED'?'Isolated':'Cross')+' · '+(accountSettings.positionMode==='hedge'?'Hedge':'One-way'):'Güncel hesap ayarları bekleniyor.'}</span>
      {accountSettings&&<button type="button" disabled={draft.kind==='NEUTRAL'&&accountSettings.positionMode!=='hedge'} onClick={()=>update({execution:{...execution,leverage:String(accountSettings.leverage),margin:accountSettings.margin,positionMode:accountSettings.positionMode}})}>Hesaptaki ayarları taslağa aktar</button>}
     </div>
     {accountSettings&&(Number(execution.leverage)!==accountSettings.leverage||execution.margin!==accountSettings.margin||execution.positionMode!==accountSettings.positionMode)&&<p className="bot-warning">Plan ve hesap ayarları farklı. İşlem onayı için eşleşmeleri gerekir.</p>}
    </section>
    <section className="bot-plan-step" aria-label="Emir ve korumalar">
     <div className="bot-field-grid">
      <label>Plan türü<select name="plan-kind" value={draft.kind} onChange={e=>update({kind:e.target.value as BotDraft['kind'],grid:draft.grid??{...defaultGrid}})}>
       <option value="SINGLE">Tek işlem</option><option value="GRID">Yönlü grid</option><option value="NEUTRAL">Nötr grid</option>
      </select></label>
     {single&&<>
      <label>Emir türü<select name="order-type" value={draft.orderType??'LIMIT'} onChange={e=>update({orderType:e.target.value as BotDraft['orderType']})}>
       <option value="LIMIT">Limit</option><option value="MARKET">Market</option>
      </select></label>
      <label>Büyüklük hesabı<select value={draft.sizing??'NOTIONAL'} onChange={e=>update({sizing:e.target.value as BotDraft['sizing']})}>
       <option value="NOTIONAL">Nominal</option><option value="MARGIN">Teminat</option><option value="MAX_LOSS">Azami kayıp</option>
      </select></label>
     </>}
     </div>
     {single?<><div className="bot-field-grid">
      {!market&&field('entry',draft.options?.priceMatch?'Risk referans fiyatı · USDT':'Limit fiyatı · USDT')}
      {field('amount',draft.sizing==='MARGIN'?'Teminat bütçesi · USDT':draft.sizing==='MAX_LOSS'?'Azami kayıp bütçesi · USDT':'Nominal bütçe · USDT')}
     </div>
     {waitingForMark&&<p role="status" className="bot-note">Binance Demo’dan güncel Mark fiyatı bekleniyor. Fiyat geldiğinde ön kontrol yapabilirsiniz.</p>}
     {market&&executionFields('trigger')}
     <fieldset className="bot-grid-fields"><legend>Korumalar</legend>
      <div className="bot-field-grid">
       <label className="bot-check"><input type="checkbox" checked={stopEnabled} disabled={stopRequired}
          onChange={e=>update({stopEnabled:e.target.checked})}/>Stop Loss</label>
       <label className="bot-check"><input type="checkbox" checked={targetEnabled}
          onChange={e=>update({targetEnabled:e.target.checked,breakEven:e.target.checked?draft.breakEven:undefined})}/>Take Profit</label>
       {stopEnabled&&field('stop','Stop fiyatı · USDT')}
       {targetEnabled&&field('target','İlk hedef · USDT')}
      </div>
      {single&&(stopEnabled||targetEnabled)&&<p className="bot-note">Pozisyon açıkken bot, borsada iptal edilen veya sona eren koruma emirlerini plana göre yeniden kurabilir.</p>}
      {stopRequired&&<p className="bot-note">{draft.sizing==='MAX_LOSS'?'Azami kayıp hesabı stop fiyatını gerektirir.':execution.margin==='CROSSED'?'AgentTrader, Cross modunda ortak teminattan karşılanacak kaybı bütçelemek için stop gerektirir.':'Seçilen stop yönetimi başlangıç stopu gerektirir.'}</p>}
      {single&&!stopEnabled&&!stopRequired&&<p className="bot-note">Stop Loss kapalı. İzole teminat ve masraflar risk hesabına katılır. Otomatik teminat ekleme kapalı olmalıdır. Başka bir sembolde giriş için açık pozisyonun riski doğrulanır.</p>}
      <PlanTrailing draft={effectiveDraft} onChange={update} errors={errors} errorId={errorId}/>
      {targetEnabled&&<SingleManagement draft={draft} onChange={update} errors={errors} errorId={errorId}/>}
     </fieldset>
     </>:<><GridTicket draft={draft} onChange={update} errors={errors} errorId={errorId}/>
       {executionFields('trigger')}<PlanTrailing draft={draft} onChange={update} errors={errors} errorId={errorId}/></>}
    </section>
    <details className="bot-plan-advanced"><summary>İleri ayarlar</summary>
     {executionFields('advanced')}
     <div className="bot-field-grid">
      <label>Yeni giriş süresi<select value={draft.entryWindowMinutes??5} onChange={e=>update({entryWindowMinutes:e.target.value==='60'?60:5})}>
       <option value={5}>5 dakika</option><option value={60}>60 dakika</option>
      </select></label>
      {canKeepRemainder(draft) && <>
        <label className="bot-check"><input type="checkbox" name="keep-remainder"
          checked={draft.keepRemainder ?? true} onChange={e=>update({keepRemainder:e.target.checked})}/>
          Kademeli dolum</label>
        <small>{draft.keepRemainder === false ? partialLimitPolicy : gradualLimitPolicy} Giriş süresi plan oluşturulduğunda başlar.</small>
      </>}
      {single&&<label>Emir yanıt tercihi<select value={draft.response??''} onChange={e=>update({response:(e.target.value||undefined) as BotDraft['response']})}>
       <option value="">Varsayılan</option><option>ACK</option><option>RESULT</option>
      </select></label>}
      {market&&<label>Sabit risk referansı · USDT<input name="entry" value={draft.entry} placeholder="Güncel Mark" inputMode="decimal"
       aria-invalid={Boolean(errors.entry&&draft.entry)} onChange={e=>update({entry:e.target.value})}/>{errors.entry&&draft.entry&&<small className="bot-field-error">{errors.entry}</small>}</label>}
     </div>
     {single&&!market&&<LimitTicketOptions draft={draft} onChange={update}/>}
     <div className="bot-actions"><button type="button" disabled={!canSave||waitingForMark} onClick={()=>submit('SAVE_PLAN')}>Plan taslağını kaydet</button>
      <button type="button" disabled={!canPreview||!single||waitingForMark} onClick={()=>submit('PREVIEW_PLAN_AUTHORIZATION')}>Toplu giriş yetkisini incele</button></div>
    </details>
    </div>
    <div className="bot-ticket-summary">
    {children}
    <div className="bot-ticket-submit">
     <small>{draft.symbol} · {draft.kind==='NEUTRAL'?'Nötr grid':draft.side} · {single?(market?'Market':'Limit'):'Grid'} · {execution.leverage}× · {single?draft.amount||'—':draft.grid?.budget||'—'} USDT</small>
     <small>{stopEnabled?'Stop Loss açık':'Stop Loss kapalı'} · {draft.kind==='NEUTRAL'?'Hücre çıkışları':targetEnabled?'Take Profit açık':'Take Profit kapalı'} · {draft.trailing?'Takip stopu açık':'Takip stopu kapalı'}</small>
     {onSettingPreview&&changes.map(({label,command})=><button key={command.operation} type="button" disabled={commandDisabled?.(command.operation)} onClick={()=>onSettingPreview(command)}>{label} · Değişikliği incele</button>)}
     <button disabled={!canPreview||waitingForMark} type="submit" className="bot-primary">{pending?'Ön kontrol bekleniyor…':'Hesapta ön kontrol yap'}</button>
    </div>
    </div>
   </fieldset>
  </form>
 </aside>;
}
