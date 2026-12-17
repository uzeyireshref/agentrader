import {useRef,useState,useId,type ReactNode} from 'react';
import {draftValidation} from './orderValidation';
import GridTicket from './GridTicket';
import ExecutionTicket from './ExecutionTicket';
import SingleManagement from './SingleManagement';
import PlanTrailing from './PlanTrailing';
import LimitTicketOptions from './LimitTicketOptions';
import {canKeepRemainder, defaultExecution, defaultGrid, fixedLimit, marginShare, effectivePlanDraft, ticketDraft,
 requiresInitialStop, usesStop, usesTargets, updateBotDraft, type BotDraft} from './orderDraft';
import {formatContractPrice,botReferencePrice, orderReferencePrice, type OrderPriceFilter} from './botReferencePrice';

import type {BotAccountSettings,CommandInput} from './botApi';
import {reportFormFailure} from '../clientDiagnostics';

import { gradualLimitPolicy, partialLimitPolicy } from './botOutcome';
type Props = {
 draft:BotDraft;
 onDraft:(draft:BotDraft)=>void;
 onPreview:(mode:'SAVE_PLAN'|'PREVIEW_PLAN_AUTHORIZATION'|undefined,draft:BotDraft)=>void;
 symbols?:string[];
 pending?:boolean;
 canPreview?:boolean;
 canSave?:boolean;
 children?:ReactNode;
 marketPrice?:string;
 markExpiresAt?:number;
 priceTick?:string;
 priceFilter?:OrderPriceFilter;
 marketPending?:boolean;
 balance?:string;
 balanceExpiresAt?:number;
 accountSettings?:BotAccountSettings|null;
 settingsStale?:boolean;
 onSettingPreview?:(command:CommandInput)=>void;
 commandDisabled?:(op:string)=>boolean;
};

export default function BotPlanForm({
 draft,onDraft,onPreview,symbols=[],pending=false,canPreview=true,canSave=true,children,
 marketPrice,markExpiresAt,priceTick,priceFilter,marketPending,balance,balanceExpiresAt,
 accountSettings,settingsStale,onSettingPreview,commandDisabled,
}:Props){
 const [submitted,setSubmitted]=useState(false);
 const formRef=useRef<HTMLFormElement>(null),errorId=useId();
 const single=draft.kind==='SINGLE', market=single&&draft.orderType==='MARKET';
 const automaticMark=market&&!draft.entry;
 const missingMark=()=>automaticMark&&(!marketPrice||(markExpiresAt!==undefined&&Date.now()>markExpiresAt));
 const waitingForMark=missingMark();
 const effectiveDraft=ticketDraft(draft,marketPrice);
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
  onPreview(mode,effectivePlanDraft(effectiveDraft));
 };
 const referencePrice=marketPrice?(priceFilter?orderReferencePrice(marketPrice,priceFilter):botReferencePrice(marketPrice,priceTick)):null;
 const update=(patch:Partial<BotDraft>)=>onDraft(updateBotDraft(draft,patch));
 const execution=draft.execution??defaultExecution;
 const stopRequired=requiresInitialStop(draft);
 const stopEnabled=usesStop(draft);
 const targetEnabled=usesTargets(draft);
 const unit=draft.symbol.replace(/USDT$/,'');
 const freshBalance=()=>balance!==undefined && !settingsStale && balanceExpiresAt!==undefined && Date.now()<=balanceExpiresAt;
 const budgetLabel=draft.sizing==='QUANTITY'?'Referans miktar · '+unit:draft.sizing==='MARGIN'?'Teminat bütçesi · USDT':
   draft.sizing==='MAX_LOSS'?'Azami kayıp bütçesi · USDT':'Nominal bütçe · USDT';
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
   <input name={name} autoComplete="off" inputMode="decimal" required value={effectiveDraft[name]}
     aria-invalid={Boolean(errors[name])} aria-describedby={errors[name]?errorId+'-'+name:undefined}
     onChange={e=>update({[name]:e.target.value})}/>
   {errors[name]&&<small className="bot-field-error" id={errorId+'-'+name}>{errors[name]}</small>}
 </label>;
 const executionFields=(section:'settings'|'trigger'|'advanced')=>
   <ExecutionTicket section={section} draft={draft} onChange={update} errors={errors} errorId={errorId}/>;
 return <aside className="bot-ticket">
  <header><h2>Yeni Demo planı</h2></header>
  <form ref={formRef} noValidate onSubmit={e=>{e.preventDefault();submit();}}>
   {submitted&&!waitingForMark&&validation.message&&<p className="bot-field-error bot-validation-summary" data-validation-summary tabIndex={-1} role="alert">{validation.message}</p>}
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
    </section>
    <section className="bot-plan-step" aria-label="Yön ve ayarlar">
     <div className={single?'bot-single-direction':undefined}>
      {draft.kind!=='NEUTRAL'&&<div className="bot-direction" role="group" aria-label="Demo işlem yönü">
       {(['Long','Short'] as const).map(side=><button type="button" key={side} aria-pressed={draft.side===side} onClick={()=>update({side})}>{side}</button>)}
      </div>}
     <div className="bot-ticket-settings">{executionFields('settings')}</div>
     </div>
     <div className="bot-account-comparison">
      <span>{accountSettings?(settingsStale?'Son kayıtta ':'Hesapta ')+accountSettings.leverage+'× · '+(accountSettings.margin==='ISOLATED'?'Isolated':'Cross')+' · '+(accountSettings.positionMode==='hedge'?'Hedge':'One-way'):'Güncel hesap ayarları bekleniyor.'}</span>
      {accountSettings&&changes.length>0&&<button type="button" disabled={settingsStale||draft.kind==='NEUTRAL'&&accountSettings.positionMode!=='hedge'} onClick={()=>update({execution:{...execution,leverage:String(accountSettings.leverage),margin:accountSettings.margin,positionMode:accountSettings.positionMode}})}>Hesaptaki ayarları taslağa aktar</button>}
     </div>
     {changes.length>0&&<p className="bot-warning">Taslak {execution.leverage}× · {execution.margin==='ISOLATED'?'Isolated':'Cross'} · {execution.positionMode}. İşlem onayı için hesap ayarlarıyla eşleşmeli.</p>}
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
      <label>Büyüklük hesabı<select name="sizing" value={draft.sizing??'NOTIONAL'} onChange={e=>update({sizing:e.target.value as BotDraft['sizing']})}>
       {fixedLimit(draft)&&<option value="QUANTITY">Miktardan bütçe ({unit})</option>}
       <option value="NOTIONAL">Nominal</option><option value="MARGIN">Teminat</option><option value="MAX_LOSS">Azami kayıp</option>
      </select></label>
     </>}
     </div>
     {single?<><div className="bot-field-grid">
      {!market&&field('entry',draft.options?.priceMatch?'Risk referans fiyatı · USDT':'Limit fiyatı · USDT')}
      {field('amount',budgetLabel)}
     </div>
     <div className="bot-account-comparison bot-margin-share" role="group" aria-label="Bakiyeden teminat seç">
      <span>{balance && freshBalance()?'Teminat için kullanılabilir '+balance.replace('.',',')+' USDT':'Bakiye payı için hesabı yenileyin.'}</span>
      {[10,25,50,75].map(percent=>{
       const amount=balance && marginShare(balance,percent);
       return <button type="button" key={percent} disabled={!freshBalance()||!amount}
         onClick={()=>{if(amount&&freshBalance())update({sizing:'MARGIN',amount});}}>%{percent}</button>;
      })}
     </div>
     {draft.sizing==='QUANTITY'&&<small>Limit fiyatı × miktar nominal bütçeyi verir. Fiyat sapması ve lot adımı nedeniyle ön kontroldeki emir miktarı daha düşük olabilir.</small>}
     {market&&draft.entry&&<small>Sabit risk referansı {draft.entry} USDT · Güncel Mark’ı kullanmak için ileri ayarlarda bu alanı temizleyin.</small>}
     {waitingForMark&&<p role="status" className="bot-note">Binance Demo’dan güncel Mark fiyatı bekleniyor. Fiyat geldiğinde ön kontrol yapabilirsiniz.</p>}
     <fieldset className="bot-grid-fields"><legend>Korumalar</legend>
      <div className="bot-field-grid">
       <label className="bot-check"><input type="checkbox" checked={stopEnabled} disabled={stopRequired}
          onChange={e=>update({stopEnabled:e.target.checked})}/>Stop Loss</label>
       <label className="bot-check"><input type="checkbox" checked={targetEnabled}
          onChange={e=>update({targetEnabled:e.target.checked,breakEven:e.target.checked?draft.breakEven:undefined})}/>Take Profit</label>
       {stopEnabled&&field('stop','Stop fiyatı · USDT')}
       {targetEnabled&&field('target','İlk hedef · USDT')}
      </div>
      {stopRequired&&<p className="bot-note">{draft.sizing==='MAX_LOSS'?'Azami kayıp hesabı stop fiyatını gerektirir.':execution.margin==='CROSSED'?'AgentTrader, Cross modunda ortak teminattan karşılanacak kaybı bütçelemek için stop gerektirir.':'Seçilen stop yönetimi başlangıç stopu gerektirir.'}</p>}
      {single&&!stopEnabled&&!stopRequired&&<p className="bot-note">Stop Loss kapalı. İzole teminat ve masraflar risk hesabına katılır. Otomatik teminat ekleme kapalı olmalıdır. Başka bir sembolde giriş için açık pozisyonun riski doğrulanır.</p>}
      {targetEnabled&&<SingleManagement draft={draft} onChange={update} errors={errors} errorId={errorId}/>}
     </fieldset>
     </>:<GridTicket draft={draft} onChange={update} errors={errors} errorId={errorId}/>}
     {(market||!single)&&execution.condition!=='IMMEDIATE'&&<p className="bot-note">Koşullu giriş · Mark {execution.condition==='MARK_AT_OR_BELOW'?'≤':'≥'} {execution.trigger}</p>}
    </section>
    <details className="bot-plan-advanced"><summary>İleri ayarlar</summary>
     {executionFields('advanced')}
     {(market||!single)&&executionFields('trigger')}
     <PlanTrailing draft={effectiveDraft} onChange={update} errors={errors} errorId={errorId}/>
     {single&&(stopEnabled||targetEnabled)&&<p className="bot-note">Bot, borsada iptal edilen veya sona eren koruma emirlerini plana göre yeniden kurabilir.</p>}
     {single&&!market&&<p className="bot-note">{canKeepRemainder(draft)&&!draft.options?.priceMatch
       ? <>{draft.options?.tif==='GTX'?'GTX yalnız deftere yazılır.':'Emir hemen eşleşebilir.'} Mark’ın altında alış veya üstünde satış için fiyat mesafesi sapma sınırına takılmaz. Stop, hedef ve borsa filtreleri geçerlidir.</>
       : 'Mark ile limit fiyatı arasındaki izin verilen fark '+execution.driftBps+' baz puan.'}</p>}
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
     <small>{draft.symbol} · {draft.kind==='NEUTRAL'?'Nötr grid':draft.side} · {single?(market?'Market':'Limit'):'Grid'} · {execution.leverage}× · {single?draft.amount||'—':draft.grid?.budget||'—'} {single&&draft.sizing==='QUANTITY'?unit:'USDT'}</small>
     <small>{stopEnabled?'Stop Loss açık':'Stop Loss kapalı'} · {draft.kind==='NEUTRAL'?'Hücre çıkışları':targetEnabled?'Take Profit açık':'Take Profit kapalı'} · {draft.trailing?'Takip stopu açık':'Takip stopu kapalı'}</small>
     {onSettingPreview&&changes.length>0&&<details><summary>Hesap ayarı farkları ({changes.length})</summary>
      {changes.map(({label,command})=><button key={command.operation} type="button" disabled={settingsStale||commandDisabled?.(command.operation)} onClick={()=>onSettingPreview(command)}>{label} · Değişikliği incele</button>)}
     </details>}
     <button disabled={!canPreview||waitingForMark} type="submit" className="bot-primary">{pending?'Ön kontrol bekleniyor…':'Hesapta ön kontrol yap'}</button>
    </div>
    </div>
   </fieldset>
  </form>
 </aside>;
}
