import {defaultExecution, type BotDraft, type ExecutionDraft} from './orderDraft';

export default function ExecutionTicket({draft,onChange,errors={},errorId='execution', section='all'}:{draft:BotDraft;onChange:(patch:Partial<BotDraft>)=>void;errors?:Record<string,string>;errorId?:string;section?:'all'|'settings'|'trigger'|'advanced'}){
 const e=draft.execution??defaultExecution;
 const errorProps=(key:string)=>({name:'execution.'+key,'aria-invalid':Boolean(errors['execution.'+key]),'aria-describedby':errors['execution.'+key]?errorId+'-'+key:undefined});
 const hint=(key:string)=>errors['execution.'+key]&&<small className="bot-field-error" id={errorId+'-'+key}>{errors['execution.'+key]}</small>;
 const update=(patch:Partial<ExecutionDraft>)=>onChange({execution:{...e,...patch}});
 return <fieldset className="bot-grid-fields"><legend>{section==='trigger'?'Başlatma ayarları':'Plan ayarları'}</legend><div className="bot-field-grid">
 {(section==='all'||section==='settings')&&<label>Kaldıraç<input {...errorProps('leverage')} required inputMode="numeric" value={e.leverage} onChange={event=>update({leverage:event.target.value})}/>{hint('leverage')}</label>
 }
 {(section==='all'||(draft.kind==='SINGLE'?section==='advanced':section==='settings'))&&<>
 <label>Marjin modu<select value={e.margin} onChange={event=>update({margin:event.target.value as ExecutionDraft['margin']})}><option value="ISOLATED">Isolated</option><option value="CROSSED">Cross</option></select></label>
 <label>Pozisyon modu<select disabled={draft.kind==='NEUTRAL'} value={draft.kind==='NEUTRAL'?'hedge':e.positionMode} onChange={event=>update({positionMode:event.target.value as ExecutionDraft['positionMode']})}><option value="one-way">One-way</option><option value="hedge">Hedge</option></select></label></>}
 {(section==='all'||section==='advanced')&&<label>Sapma toleransı · bps<input {...errorProps('driftBps')} required inputMode="decimal" value={e.driftBps} onChange={event=>update({driftBps:event.target.value})}/>{hint('driftBps')}</label>}
 {(section==='all'||section==='trigger')&&(draft.kind!=='SINGLE'||draft.orderType==='MARKET')&&<><label>Başlatma koşulu<select value={e.condition} onChange={event=>update({condition:event.target.value as ExecutionDraft['condition']})}><option value="IMMEDIATE">Anında piyasa başlangıcı</option><option value="MARK_AT_OR_BELOW">Mark fiyatı eşit veya altında</option><option value="MARK_AT_OR_ABOVE">Mark fiyatı eşit veya üstünde</option></select></label>{e.condition!=='IMMEDIATE'&&<label>Tetik fiyatı · USDT<input {...errorProps('trigger')} required inputMode="decimal" value={e.trigger} onChange={event=>update({trigger:event.target.value})}/>{hint('trigger')}</label>}</>}
 </div></fieldset>;
}
