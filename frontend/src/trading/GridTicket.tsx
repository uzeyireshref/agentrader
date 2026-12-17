import {defaultGrid, shortShare, type BotDraft} from './orderDraft';
import type {GridLayout, LiveSession} from './botApi';
import {positionEvidenceLifetimeMs,validGridLayout,validGridPerformance} from './botSnapshot';

const display=(text?:string|null)=>typeof text==='string'?text.replace(/(\.\d*?[1-9])0+$|\.0+$/,'$1').replace('.',','):'—';

export function GridSummary({layout,symbol}:{layout:GridLayout;symbol:string}){
 if(!validGridLayout(layout)) return <small>Grid hesaplaması doğrulanamadı.</small>;
 const unit=symbol.replace(/USDT$/,'');
 return <dl className="grid-summary">
  <div><dt>Bant · USDT</dt><dd>{display(layout.lower)} – {display(layout.upper)}</dd></div>
  {layout.legs.map(leg=><div key={leg.side}>
   <dt>{leg.side} · {leg.cells} hücre</dt><dd>{display(leg.quantity)} {unit} / hücre</dd>
  </div>)}
  <div><dt>Azami nominal · USDT</dt><dd>{display(layout.notional_ceiling)}</dd></div>
  <div><dt>Masraf rezervi · USDT</dt><dd>{display(layout.fee_reserve)}</dd></div>
 </dl>;
}

export function GridMonitor({session,now,stale}:{session:LiveSession;now:number;stale:boolean}){
 const health=session.runtime_health;
 const grid=health?.grid;
 const neutral=session.engine==='neutral-v2';
 const states=neutral?['NEUTRAL_RUNNING','NEUTRAL_DRAINING']:['GRID_RUNNING','GRID_DRAINING'];
 if(!grid || !health || stale || session.monitor_paused || !states.includes(health.state) || !validGridPerformance(grid) ||
    !grid.legs.every(leg=>/^[+-]?\d+(\.\d+)?$/.test((neutral?health.grid_positions?.[leg.side]:health.grid_position)??'')) ||
    health.session_id!==session.session_id || health.last_success_at!==health.observed_at ||
    now<health.observed_at*1000 || now-health.observed_at*1000>positionEvidenceLifetimeMs ||
    session.symbol!==session.plan.symbol || (neutral ? grid.legs.length!==2 : grid.legs.length!==1||grid.legs[0].side!==session.plan.direction))
  return <small>Güncel grid sonuçları doğrulanamadı.</small>;
 return <section className="grid-monitor" aria-label="Grid performansı">
  <GridSummary layout={grid} symbol={session.symbol}/>
  <dl className="grid-summary">
   {grid.legs.map(({side})=><div key={side}><dt>{side} açık miktar</dt>
    <dd>{display(neutral?health.grid_positions?.[side]:health.grid_position)} {session.symbol.replace(/USDT$/,'')}</dd>
   </div>)}
   <div><dt>Bekleyen emir</dt><dd>{grid.pending}</dd></div>
   <div><dt>Tam dolan çıkış</dt><dd>{grid.filled_exits}</dd></div>
   <div><dt>Gerçekleşen brüt · USDT</dt><dd>{display(grid.gross)}</dd></div>
   <div><dt>Komisyon · USDT</dt><dd>{display(grid.commission)}</dd></div>
   <div><dt>Komisyon sonrası · USDT</dt><dd><strong>{display(grid.net)}</strong></dd></div>
  </dl>
  <small>{grid.net==null?'Kâr veya USDT komisyonu eksik. ':''}Fonlama ve açık pozisyonun kârı hariç.</small>
 </section>;
}

export default function GridTicket({draft,onChange,errors={},errorId="grid"}:{draft:BotDraft;onChange:(patch:Partial<BotDraft>)=>void;errors?:Record<string,string>;errorId?:string}){
 const g=draft.grid??defaultGrid;const neutral=draft.kind==='NEUTRAL';
 const grid=(patch:Partial<typeof g>)=>onChange({grid:{...g,...patch}});
 const input=(name:string,value:string,change:(value:string)=>void,numeric=false)=><><input name={name} autoComplete="off" required inputMode={numeric?'numeric':'decimal'} value={value} aria-invalid={Boolean(errors[name])} aria-describedby={errors[name]?`${errorId}-${name}`:undefined} onChange={e=>change(e.target.value)}/>{errors[name]&&<small className="bot-field-error" id={`${errorId}-${name}`}>{errors[name]}</small>}</>;
 const short=shortShare(g.longPercent);
 return <fieldset className="bot-grid-fields"><legend>{neutral?'Nötr grid':'Yönlü grid'}</legend>
 <p className="bot-note">{neutral?'Merkez, bant içindeki bir grid seviyesine denk gelmeli. İki global stop tüm gridi korur.':'Stop veya son hedef tetiklenince grid sonlandırılır.'}</p>
 <div className="bot-field-grid">{([['lower','Alt bant · USDT'],['upper','Üst bant · USDT'],['intervals',neutral?'Aralık sayısı · 2–20':'Aralık sayısı · 2–100']] as const).map(([key,label])=><label key={key}>{label}{input('grid.'+key,g[key],value=>grid({[key]:value}),key==='intervals')}</label>)}
 <label>Aralık türü<select value={g.spacing} onChange={e=>grid({spacing:e.target.value as typeof g.spacing})}><option value="ARITHMETIC">Aritmetik</option><option value="GEOMETRIC">Geometrik</option></select></label>
 <label>{neutral?'Merkez / referans':'Referans fiyatı'} · USDT{input('entry',draft.entry,value=>onChange({entry:value}))}</label>
 <label>{neutral?'Alt global stop':'Stop'} · USDT{input('stop',draft.stop,value=>onChange({stop:value}))}</label>
 {neutral?<><label>Üst global stop · USDT{input('grid.upperStop',g.upperStop,value=>grid({upperStop:value}))}</label>
 <label>Long % · Short {short?'%'+display(short):'—'}{input('grid.longPercent',g.longPercent,value=>grid({longPercent:value}))}</label>
 </>:<label>Son hedef · USDT{input('target',draft.target,value=>onChange({target:value}))}</label>}
 <label>Bütçe türü<select value={g.sizing} onChange={e=>grid({sizing:e.target.value as typeof g.sizing})}><option value="NOTIONAL">Toplam nominal</option><option value="MARGIN">Teminat bütçesi</option><option value="MAX_LOSS">Azami kayıp bütçesi</option></select></label><label>Bütçe · USDT{input('grid.budget',g.budget,value=>grid({budget:value}))}</label></div>
 <p className="bot-note">Bütçe tüm hücreleri kapsar.</p>
 </fieldset>;
}
