import {useState} from 'react';
import {decimalRational, exactDecimal, multiply, subtract} from '../exactGeometry';
import type {LiveSession,StopPolicy} from './botApi';
import {snapshotLifetimeMs} from './botSnapshot';

export type AnalyzeProtection = (payload:Record<string,unknown>, done:(result:unknown)=>void)=>Promise<void>;
type Change = {kind:'TIGHTEN_STOP';stop:string} | {kind:'CHANGE_TARGETS';targets:{price:string;fraction:string}[]}
  | {kind:'MOVE_TO_ENTRY'} | ({kind:'CHANGE_STOP_POLICY'} & StopPolicy);
export type ReviewProtection = (session:LiveSession, basis:string, change:Change, result:Comparison)=>void;
type Props = {basis:string; session:LiveSession; initialStop:string; analyze:AnalyzeProtection;
  completed?:number;closed?:string;quantity:string;
  reviewProtection?:ReviewProtection; pending:boolean; now:number; stale:boolean; expiresAt:number};
type Comparison = {
  completed_targets?:number|null;closed_quantity?:string|null;
  draft:StopPolicy & {stop:string}; new_stop:string; entry_stop:string;
  observed_at:number; mark:string; old_stop:string; old_pnl:string; new_pnl:string; quantity:string;
  targets:{price:string;quantity:string;pnl:string}[];
};
const decimal = (v:unknown):v is string => typeof v==='string' && v.length<=64 && /^-?\d+(?:\.\d+)?$/.test(v);
const scale = (v:string, factor:string) => exactDecimal(multiply(decimalRational(v),decimalRational(factor))) ?? '';
const show = (v:string) => v.replace('.',',');
const normalize = (v:string) => v.trim().replace(',','.');
export function policyText(policy:Partial<StopPolicy>) {
  const t=policy.trailing;
  const after=policy.break_even_after_target;
  return (after ? after+'. hedeften sonra girişe çek' : 'Hedef sonrası girişe çekme kapalı')+
    (t ? ' · Takip '+show(t.activation_price)+' seviyesinde başlar, mesafe %'+show(scale(t.distance_bps,'0.01'))+
      ', asgari adım %'+show(scale(t.min_step_bps,'0.01')) : ' · Takip kapalı');
}
function changeLabel(result:Comparison) {
  const delta=subtract(decimalRational(result.new_pnl),decimalRational(result.old_pnl));
  if (!delta.n) return 'Stopta brüt sonuç değişmiyor.';
  const difference=exactDecimal(delta);
  return difference ? 'Stopta brüt sonuç '+show(difference.replace(/^-/,''))
    +' USDT '+(delta.n>0n?'artıyor.':'azalıyor.') : '';
}
export function sameProtection(a:unknown,b:unknown):boolean {
  if (a===b) return true;
  if (!a || !b || typeof a!=='object' || typeof b!=='object' || Array.isArray(a)!==Array.isArray(b)) return false;
  return Object.keys(a).length===Object.keys(b).length &&
    Object.entries(a).every(([k,v])=>Object.hasOwn(b,k) && sameProtection(v,(b as Record<string,unknown>)[k]));
}

export default function ProtectionEditor(props:Props) {
  const {plan} = props.session;
  if (!Array.isArray(plan.targets) || !plan.targets.length || !plan.management ||
      !plan.targets.every(t=>decimal(t?.price) && decimal(t.fraction))) return null;
  return <details className="protection-editor">
    <summary>Koruma taslağı · Plan v{plan.version}</summary>
    <Editor {...props}/>
  </details>;
}

function Editor({basis,session,initialStop,analyze,reviewProtection,pending,now,stale,expiresAt,completed,closed,quantity}:Props) {
  const {plan}=session;
  const current=plan.management!;
  const [stop,setStop]=useState(initialStop);
  const [targets,setTargets]=useState(()=>plan.targets!.map(t=>({price:t.price,percent:scale(t.fraction,'100')})));
  const [after,setAfter]=useState(current.break_even_after_target ?? 0);
  const original=current.trailing;
  const defaults=original ? {activation_price:original.activation_price,distance:scale(original.distance_bps,'0.01'),
    step:scale(original.min_step_bps,'0.01')} : {activation_price:'',distance:'',step:'0,01'};
  const [trail,setTrail]=useState(original ? defaults : null);
  const [result,setResult]=useState<Comparison|null>(null);
  const [problem,setProblem]=useState('');
  const [busy,setBusy]=useState(false);
  const field=(label:string,value:string,change:(v:string)=>void)=>
    <label>{label}<input value={value} required maxLength={32} inputMode="decimal"
      onChange={e=>change(e.target.value)}/></label>;
  async function review(entry=false){
    if (busy || pending || stale || Date.now()>expiresAt) return;
    setProblem('');setResult(null);
    const values=[stop,...targets.flatMap(t=>[t.price,t.percent]),...Object.values(trail??{})];
    if (values.some(v=>!decimal(normalize(v)) || Number(normalize(v))<=0)){
      setProblem('Pozitif fiyat ve pay girin.');return;
    }
    const draft={stop:normalize(stop),targets:targets.map(t=>({price:normalize(t.price),fraction:scale(normalize(t.percent),'0.01')})),
      break_even_after_target:after||null,trailing:trail && {activation_price:normalize(trail.activation_price),
        distance_bps:scale(normalize(trail.distance),'100'),min_step_bps:scale(normalize(trail.step),'100')}};
    if (entry) draft.stop='ENTRY';
    if (original && draft.trailing && (Object.keys(original) as (keyof typeof original)[]).every(k=>
        subtract(decimalRational(original[k]),decimalRational(draft.trailing![k])).n===0n)) {
      draft.trailing=original;
    }
    setBusy(true);
    try {
      await analyze({symbol:session.symbol,basis,draft}, raw=>{
        const r=raw as Comparison & {basis:string;session_id:string;version:number;draft:unknown;executable:boolean;error?:string};
        if (typeof r?.error==='string') return setProblem(r.error);
        if (!r || r.basis!==basis || r.session_id!==session.session_id || r.executable!==false || !sameProtection(draft,r.draft) ||
            r.version!==plan.version+1 || !Number.isFinite(r.observed_at) ||
            ![r.mark,r.old_stop,r.old_pnl,r.new_pnl,r.quantity,r.new_stop,r.entry_stop].every(decimal) ||
            (r.completed_targets??undefined)!==completed || (r.closed_quantity??undefined)!==closed ||
            subtract(decimalRational(r.quantity),decimalRational(quantity)).n!==0n ||
            r.new_stop!==(entry?r.entry_stop:draft.stop) || !Array.isArray(r.targets) ||
            r.targets.length!==targets.length || !r.targets.every((t,i)=>t?.price===draft.targets[i].price && decimal(t.quantity) && decimal(t.pnl)))
          return setProblem('Sonuç bu taslakla eşleşmedi. Hesabı yenileyin.');
        setResult(r);
      });
    } finally {setBusy(false);}
  }
  const fixed=result && !after && !trail && !current.trailing && !current.break_even_after_target;
  const entry=result?.draft.stop==='ENTRY';
  const revised=result && targets.map(t=>({price:normalize(t.price),fraction:scale(normalize(t.percent),'0.01')}));
  const changedTargets=revised && (revised.length!==plan.targets!.length || revised.some((t,i)=>
      subtract(decimalRational(t.price),decimalRational(plan.targets![i].price)).n!==0n ||
      subtract(decimalRational(t.fraction),decimalRational(plan.targets![i].fraction)).n!==0n));
  const sameStop=result && result.old_stop===initialStop &&
    subtract(decimalRational(normalize(stop)),decimalRational(initialStop)).n===0n;
  const unchangedPolicy=result && after===(current.break_even_after_target??0) && sameProtection(result.draft.trailing,original??null);
  const stopOnly=!entry && result && !changedTargets && (completed ? unchangedPolicy : fixed && targets.length===1) &&
    result.old_stop===initialStop && subtract(decimalRational(result.new_pnl),decimalRational(result.old_pnl)).n>0n;
  const targetsOnly=(fixed || (completed && unchangedPolicy && !after)) && sameStop && changedTargets;
  const untouched=stop===initialStop && after===(current.break_even_after_target??0) &&
    sameProtection(trail,original?defaults:null) && sameProtection(targets,
      plan.targets!.map(t=>({price:t.price,percent:scale(t.fraction,'100')})));
  const policyOnly=result && !entry && sameStop && !changedTargets &&
    (after!==(current.break_even_after_target??0) || !sameProtection(result.draft.trailing,original??null));
  return <form onSubmit={e=>{e.preventDefault();void review();}} onChange={()=>{setResult(null);setProblem('');}}>
    <p>Karşılaştırma emirleri değiştirmez. Hedefleri ve stopu ayrı ayrı inceleyin.</p>
    {completed && <p>Paylar kalan {show(quantity)} üzerinden hesaplanır. Hedef numaraları kalan ilk hedeften başlar. Brüt sonuç yalnız açık miktarı kapsar.</p>}
    {completed && current.break_even_after_target && <p>Hedefleri değiştirmek için önce hedef sonrası girişe çekme kuralını kapatıp onaylayın.</p>}
    <fieldset disabled={busy}>
      <button type="button" disabled={!untouched||pending||stale} onClick={()=>void review(true)}>Şimdi maliyete çek</button>
      <small>Giriş ortalaması fiyat adımına yuvarlanır. Ücret ve kayma nedeniyle net zarar oluşabilir.</small>
      {field('Stop Loss',stop,setStop)}
      {targets.map((t,i)=><div key={i}>
        {field('Hedef '+(i+1),t.price,price=>setTargets(targets.map((v,j)=>i===j?{...v,price}:v)))}
        {field('Pay %',t.percent,percent=>setTargets(targets.map((v,j)=>i===j?{...v,percent}:v)))}
        {targets.length>1 && <button type="button" onClick={()=>{setTargets(targets.filter((_,j)=>j!==i));setAfter(0);setResult(null);setProblem('');}}>Kaldır</button>}
      </div>)}
      {targets.length<8 && <button type="button" onClick={()=>{setTargets([...targets,{price:'',percent:''}]);setResult(null);setProblem('');}}>Hedef ekle</button>}
      {targets.length>1 && <small>Paylar toplamı %100 olmalı. Ara hedefleri bot izler. Son hedef borsa emridir.</small>}
      {targets.length>1 && <label>Stopu girişe çek<select value={after} onChange={e=>setAfter(Number(e.target.value))}>
        <option value={0}>Kapalı</option>
        {targets.slice(1).map((_,i)=><option key={i} value={i+1}>{i+1}. hedeften sonra</option>)}
      </select></label>}
      <label><input type="checkbox" checked={!!trail} onChange={e=>setTrail(e.target.checked?
        defaults:null)}/> Takip eden stop</label>
      {trail && <div>
        {field('Etkinleşme fiyatı',trail.activation_price,v=>setTrail({...trail,activation_price:v}))}
        {field('Takip mesafesi (%)',trail.distance,v=>setTrail({...trail,distance:v}))}
        {field('Asgari adım (%)',trail.step,v=>setTrail({...trail,step:v}))}
        <small>Mesafe %0,01–50 arasında olmalı. Asgari adım %0,01 ile takip mesafesi arasında olmalı.</small>
      </div>}
      <button disabled={pending||busy||stale}>{busy?'İnceleniyor…':'Riski karşılaştır'}</button>
    </fieldset>
    {problem && <p role="alert">{problem}</p>}
    {stale && <p>Son kayıt. Taslağı karşılaştırmak için hesabı yenileyin.</p>}
    {!stale && result && (Math.max(now,Date.now())<result.observed_at*1000-1000 || now-result.observed_at*1000>snapshotLifetimeMs
      ? <p>Karşılaştırma eskidi. Yeniden inceleyin.</p>
      : <div role="status">
        <strong>Plan v{plan.version} → Taslak v{plan.version+1} · Mark {show(result.mark)}</strong>
        <p>Stop {show(result.old_stop)} → {show(result.new_stop)} · Brüt sonuç {show(result.old_pnl)} → {show(result.new_pnl)} USDT</p>
        {policyOnly && <p>{policyText(result.draft)}</p>}
        <p>{changeLabel(result)}</p>
        {result.targets.map((t,i)=><p key={i}>Hedef {i+1} · {show(t.price)} × {show(t.quantity)} · {show(t.pnl)} USDT</p>)}
        <small>Seviyelerde tam dolum varsayılır. Ücret, fonlama, kayma ve sonraki stop hareketleri hariçtir.</small>
        {(entry || policyOnly || stopOnly || targetsOnly) && revised ? <p><button type="button" disabled={!reviewProtection||pending||busy} onClick={()=>{
          if (Date.now()>expiresAt || Date.now()-result.observed_at*1000>snapshotLifetimeMs)
            return setProblem('Hesabı yenileyin.');
          reviewProtection?.(session,basis,entry ? {kind:'MOVE_TO_ENTRY'} :
            policyOnly ? {kind:'CHANGE_STOP_POLICY',trailing:result.draft.trailing,break_even_after_target:result.draft.break_even_after_target} :
            stopOnly ? {kind:'TIGHTEN_STOP',stop:normalize(stop)} :
            {kind:'CHANGE_TARGETS',targets:revised},result);
        }}>{entry?'Maliyete çekmeyi incele':policyOnly?'Stop ayarlarını incele':stopOnly?'Stop değişikliğini incele':'Hedef değişikliğini incele'}</button></p> : <p>Bu taslak yalnız karşılaştırılabilir.</p>}
      </div>)}
  </form>;
}
