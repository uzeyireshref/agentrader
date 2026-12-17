import {decimalRational, exactDecimal, multiply, rational, subtract} from '../exactGeometry';

// Editable inputs only. Broker eligibility is checked by the server.
export type GridDraft={lower:string;upper:string;intervals:string;spacing:'ARITHMETIC'|'GEOMETRIC';budget:string;sizing:'NOTIONAL'|'MARGIN'|'MAX_LOSS';upperStop:string;longPercent:string};
export const priceMatches=['OPPONENT','OPPONENT_5','OPPONENT_10','OPPONENT_20','QUEUE','QUEUE_5','QUEUE_10','QUEUE_20'] as const;
export type LimitOptions={tif:'GTC'|'IOC'|'FOK'|'GTX'|'GTD';stp:''|'EXPIRE_MAKER'|'EXPIRE_TAKER'|'EXPIRE_BOTH';expires:string;priceMatch?:typeof priceMatches[number]|''};
export type ExecutionDraft={leverage:string;margin:'ISOLATED'|'CROSSED';positionMode:'one-way'|'hedge';condition:'IMMEDIATE'|'MARK_AT_OR_BELOW'|'MARK_AT_OR_ABOVE';trigger:string;driftBps:string};
export const defaultExecution:ExecutionDraft={leverage:'3',margin:'ISOLATED',positionMode:'hedge',condition:'IMMEDIATE',trigger:'90000',driftBps:'50'};
export type BotDraft={keepRemainder?:boolean;entryWindowMinutes?:5|60;symbol:string;side:'Long'|'Short';kind:'SINGLE'|'GRID'|'NEUTRAL';entry:string;stop:string;target:string;stopEnabled?:boolean;targetEnabled?:boolean;amount:string;grid?:GridDraft;options?:LimitOptions;execution?:ExecutionDraft;orderType?:'LIMIT'|'MARKET';sizing?:'QUANTITY'|'NOTIONAL'|'MARGIN'|'MAX_LOSS';targets?:{price:string;percent:string}[];breakEven?:string;response?:'ACK'|'RESULT';trailing?:{activation:string;distance:string;step:string;nativeStop:boolean};source?:{drawingId:string;revision:number;workspace:string}};
export function canKeepRemainder(draft:BotDraft) {
 return draft.kind==='SINGLE' && draft.orderType!=='MARKET' &&
   ['GTC','GTD','GTX'].includes(draft.options?.tif ?? 'GTC');
}
export function requiresInitialStop(draft:BotDraft) {
 return draft.kind!=='SINGLE'||draft.sizing==='MAX_LOSS'||(draft.execution??defaultExecution).margin==='CROSSED'
  || Boolean(draft.trailing)||Boolean(draft.breakEven);
}

export function usesStop(draft:BotDraft) {
 return requiresInitialStop(draft)||draft.stopEnabled!==false;
}

export function marginShare(balance:string,percent:number) {
 if (!/^\d+(\.\d+)?$/.test(balance) || balance.length>40 || !Number.isInteger(percent) || percent<1 || percent>100) return null;
 const available=decimalRational(balance);
 return available.n>0n ? exactDecimal(multiply(available,rational(BigInt(percent),100n))) : null;
}

export function shortShare(long:string) {
 if(!/^\d+(\.\d+)?$/.test(long) || long.length>40) return null;
 const value=decimalRational(long);
 const rest=subtract(rational(100n),value);
 return value.n>0n && rest.n>0n ? exactDecimal(rest) : null;
}

export function fixedLimit(draft:BotDraft) {
 return draft.kind==='SINGLE' && draft.orderType!=='MARKET' && !draft.options?.priceMatch;
}

export function ticketDraft(draft:BotDraft,mark?:string):BotDraft {
 if(draft.kind!=='SINGLE') return draft;
 return {...draft,
  entry:draft.orderType==='MARKET'&&!draft.entry&&mark?mark:draft.entry,
  target:draft.targets?.[0]?.price??draft.target};
}

// Quantity is an editor unit. The engine receives the exact limit notional in USDT.
export function effectivePlanDraft(draft:BotDraft):BotDraft {
 if(draft.kind!=='SINGLE') return draft;
 const plan=ticketDraft(draft);
 if(plan.stopEnabled===false && requiresInitialStop(plan)) plan.stopEnabled=true;
 if(plan.sizing!=='QUANTITY') return plan;
 const valid=fixedLimit(plan) && [plan.entry,plan.amount].every(v=>v.length<=40 && /^\d+(\.\d+)?$/.test(v));
 const amount=valid ? exactDecimal(multiply(decimalRational(plan.entry),decimalRational(plan.amount))) : null;
 return {...plan,sizing:'NOTIONAL',amount:amount??''};
}

export function usesTargets(draft:BotDraft) {
 return draft.kind==='GRID'||(draft.kind==='SINGLE'&&draft.targetEnabled!==false);
}

export const defaultGrid:GridDraft={lower:'89000',upper:'91000',intervals:'10',spacing:'ARITHMETIC',budget:'100',sizing:'MARGIN',upperStop:'92000',longPercent:'50'};
export const previewBotDraft:BotDraft={symbol:'BTCUSDT',side:'Long',kind:'SINGLE',entry:'90000',stop:'88000',target:'94000',amount:'100'};
export function updateBotDraft(draft:BotDraft,patch:Partial<BotDraft>):BotDraft{
 const next={...draft,...patch};
 if(['entry','stop','target','targets','symbol','side','kind','stopEnabled','targetEnabled'].some(k=>k in patch))next.source=undefined;
 if(patch.targets&&next.breakEven&&Number(next.breakEven)>=patch.targets.length)next.breakEven='';
 if(patch.target!==undefined&&!patch.targets&&next.targets)next.targets=next.targets.map((t,i)=>i===0?{...t,price:next.target}:t);
 if(patch.sizing && patch.sizing!==(draft.sizing??'NOTIONAL') && patch.amount===undefined) next.amount='';
 if(next.sizing==='QUANTITY' && (!fixedLimit(next) || next.symbol!==draft.symbol)){
  next.sizing='NOTIONAL';
  next.amount='';
 }
 if(patch.kind){next.execution={...(draft.execution??defaultExecution),positionMode:patch.kind==='NEUTRAL'?'hedge':(draft.execution??defaultExecution).positionMode,condition:patch.kind==='SINGLE'?'IMMEDIATE':(draft.execution??defaultExecution).condition};}
 if(next.kind!=='SINGLE'){next.targets=undefined;next.breakEven='';next.response=undefined;}
 if(next.kind==='NEUTRAL')next.trailing=undefined;
 if(next.kind==='SINGLE'&&next.trailing)next.trailing={...next.trailing,nativeStop:false};
 if(patch.orderType==='LIMIT'&&next.execution)next.execution={...next.execution,condition:'IMMEDIATE'};
 if(next.kind!=='SINGLE'||next.orderType==='MARKET')next.options=undefined;
 if(patch.symbol&&patch.symbol!==draft.symbol){
  next.entry='';next.stop='';next.target='';next.targets=undefined;next.breakEven='';next.trailing=undefined;
  if(next.grid)next.grid={...next.grid,lower:'',upper:'',upperStop:''};
  if(next.execution)next.execution={...next.execution,trigger:''};
 }
 return next;
}

/** Live plans start with no example prices or implicit financial budget. */
export function createLiveBotDraft(symbol='BTCUSDT'):BotDraft {
 return {symbol,side:'Long',kind:'SINGLE',entry:'',stop:'',target:'',amount:'',
  grid:{...defaultGrid,lower:'',upper:'',budget:'',upperStop:''},
  execution:{...defaultExecution,trigger:''}};
}
