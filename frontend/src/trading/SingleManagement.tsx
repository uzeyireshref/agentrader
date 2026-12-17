import {usesStop, type BotDraft} from './orderDraft';
export default function SingleManagement({draft,onChange,errors={},errorId='targets'}:{draft:BotDraft;onChange:(p:Partial<BotDraft>)=>void;errors?:Record<string,string>;errorId?:string}){
 const targets=draft.targets??[{price:draft.target,percent:'100'}];
 const multiple=targets.length>1;
 function change(index:number,patch:Partial<typeof targets[number]>) {
  onChange({targets:targets.map((t,i)=>i===index?{...t,...patch}:t)});
 }
 function remove(index:number) {
  const remaining=targets.filter((_,i)=>i!==index);
  onChange({target:remaining[0].price,targets:remaining.length===1?undefined:remaining,breakEven:''});
 }
 return <details>
  <summary>Kademeli hedefler{multiple?' ('+targets.length+')':''}</summary>
  <div className="bot-stack">
   {multiple && targets.map((t,i)=>{
    const key='targets.'+i+'.price';
    const error=errors[key];
    return <div className="bot-field-grid" key={key}>
     {i>0 && <label>Hedef {i+1} · USDT
      <input name={key} inputMode="decimal" aria-invalid={!!error} aria-describedby={error?errorId+'-target-'+i:undefined}
       value={t.price} onChange={e=>change(i,{price:e.target.value})}/>
      {error&&<small className="bot-field-error" id={errorId+'-target-'+i}>{error}</small>}
     </label>}
     <label>Hedef {i+1} · pay %
      <input inputMode="decimal" value={t.percent} onChange={e=>change(i,{percent:e.target.value})}/>
     </label>
     <button type="button" onClick={()=>remove(i)}>Hedefi kaldır</button>
    </div>;
   })}
   <button type="button" disabled={targets.length>=8} onClick={()=>onChange({targets:[...targets,{price:'',percent:''}]})}>Hedef ekle · en fazla 8</button>
   {multiple&&usesStop(draft)&&<label>Hedef sonrası girişe stop
    <select value={draft.breakEven??''} onChange={e=>onChange({breakEven:e.target.value})}>
     <option value="">Devre dışı</option>
     {targets.slice(0,-1).map((_,i)=><option key={i} value={String(i+1)}>Hedef {i+1} sonrası</option>)}
    </select>
   </label>}
   {multiple&&<p className="bot-note">Paylar toplamı %100 olmalı. Hedefleri işlem yönünde sıralayın. Kademeli hedeflerde manuel artırma ve azaltma kapalıdır.</p>}
  </div>
 </details>;
}
