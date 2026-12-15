import {test} from 'node:test';
import assert from 'node:assert/strict';
import {previewBotDraft, defaultGrid, defaultExecution, updateBotDraft, priceMatches} from '../src/trading/orderDraft';
import {draftError,draftValidation} from '../src/trading/orderValidation';

test('prototype rejects invalid amounts and prices instead of showing an approval',()=>{
 for(const value of ['','0','-1','NaN','Infinity','1e309','1,2'])for(const key of ['entry','amount','stop','target'])assert.notEqual(draftError({...previewBotDraft,[key]:value}),'');
});
test('prototype long and short stop/target orientation is checked',()=>{
 assert.equal(draftError(previewBotDraft),'');
 assert.notEqual(draftError({...previewBotDraft,side:'Short'}),'');
 assert.equal(draftError({...previewBotDraft,side:'Short',stop:'94000',target:'88000'}),'');
 assert.notEqual(draftError({...previewBotDraft,stop:previewBotDraft.entry}),'');
});
test('grid and neutral cannot reuse a single ticket for approval',()=>{
 for(const kind of ['GRID','NEUTRAL'] as const) {
  const draft = {...previewBotDraft,kind};
  assert.notEqual(draftError(draft),'');
  assert.ok(draftValidation(draft).fields['grid.budget']);
  assert.equal(draftError({...draft, grid:{...defaultGrid}}),'');
 }
});

test('directional grid uses budget, band and exit boundary rules',()=>{
 const d={...previewBotDraft,kind:'GRID' as const,grid:{...defaultGrid}};
 assert.equal(draftError(d),'');
 assert.notEqual(draftError({...d,target:'90500'}),'');
 assert.notEqual(draftError({...d,grid:{...defaultGrid,intervals:'101'}}),'');
 assert.notEqual(draftError({...d,grid:{...defaultGrid,budget:'0'}}),'');
 assert.equal(draftError({...d,side:'Short',stop:'92000',target:'88000'}),'');
});
test('neutral requires external stops, internal center, bounded count and nonzero shares',()=>{
 const d={...previewBotDraft,kind:'NEUTRAL' as const,grid:{...defaultGrid}};
 assert.equal(draftError(d),'');
 for(const grid of [{...defaultGrid,intervals:'21'},{...defaultGrid,longPercent:'100'},{...defaultGrid,longPercent:'0'},{...defaultGrid,upperStop:'90500'}])assert.notEqual(draftError({...d,grid}),'');
 assert.notEqual(draftError({...d,entry:'90001'}),'');
 assert.notEqual(draftError({...d,stop:'89500'}),'');
});
test('limit options reject incompatible STP and expired GTD',()=>{
 assert.notEqual(draftError({...previewBotDraft,options:{tif:'FOK',stp:'EXPIRE_BOTH',expires:''}}),'');
 assert.notEqual(draftError({...previewBotDraft,options:{tif:'GTD',stp:'',expires:'2000-01-01T00:00'}}),'');
 assert.equal(draftError({...previewBotDraft,options:{tif:'IOC',stp:'EXPIRE_BOTH',expires:''}}),'');
});

test('execution draft rejects invalid leverage and drift without inventing a bracket maximum',()=>{
 for(const leverage of ['0','-1','1.5','Infinity','99999999999999999'])assert.notEqual(draftError({...previewBotDraft,execution:{...defaultExecution,leverage}}),'');
 for(const driftBps of ['0','101','NaN'])assert.notEqual(draftError({...previewBotDraft,execution:{...defaultExecution,driftBps}}),'');
 assert.equal(draftError({...previewBotDraft,execution:{...defaultExecution,leverage:'20',driftBps:'100'}}),'');
});
test('neutral needs hedge and conditional triggers remain within protection boundaries',()=>{
 const d={...previewBotDraft,kind:'NEUTRAL' as const,grid:{...defaultGrid}};
 assert.notEqual(draftError({...d,execution:{...defaultExecution,positionMode:'one-way'}}),'');
 assert.equal(draftError({...d,execution:{...defaultExecution,condition:'MARK_AT_OR_BELOW',trigger:'90000'}}),'');
 assert.notEqual(draftError({...d,execution:{...defaultExecution,condition:'MARK_AT_OR_ABOVE',trigger:'92000'}}),'');
 assert.notEqual(draftError({...previewBotDraft,execution:{...defaultExecution,condition:'MARK_AT_OR_BELOW'}}),'');
});

test('market and grid transitions remove limit-only authority from the draft',()=>{
 const limit={...previewBotDraft,options:{tif:'GTD' as const,stp:'EXPIRE_BOTH' as const,expires:'2099-01-01T00:00',priceMatch:'QUEUE' as const}};
 const market=updateBotDraft(limit,{orderType:'MARKET'});
 assert.equal(market.options,undefined);
 assert.equal(draftError(market),'');
 assert.equal(updateBotDraft(market,{orderType:'LIMIT'}).options,undefined);
 assert.equal(updateBotDraft(limit,{kind:'GRID',grid:{...defaultGrid}}).options,undefined);
 assert.notEqual(draftError({...market,options:limit.options}),'');
});
test('all supported price matching methods retain a risk reference',()=>{
 assert.deepEqual([...priceMatches].sort(), [
   'OPPONENT','OPPONENT_10','OPPONENT_20','OPPONENT_5','QUEUE','QUEUE_10','QUEUE_20','QUEUE_5',
 ]);
 for(const priceMatch of priceMatches){
  const d={...previewBotDraft,options:{tif:'GTC' as const,stp:'' as const,expires:'',priceMatch}};
  assert.equal(draftError(d),'');
  assert.notEqual(draftError({...d,entry:''}),'');
 }
});

test('exact draft relations preserve narrow prices in both directions and in grid boundaries',()=>{
 const p=(n:number)=>'100.'+String(n).padStart(18,'0');
 const long={...previewBotDraft,stop:p(1),entry:p(3),target:p(5),targets:[{price:p(5),percent:'50'},{price:p(7),percent:'50'}],
  trailing:{activation:p(4),distance:'10',step:'1',nativeStop:false}};
 const short={...long,side:'Short' as const,stop:p(7),entry:p(5),target:p(3),targets:[{price:p(3),percent:'50'},{price:p(1),percent:'50'}],
  trailing:{...long.trailing,activation:p(4)}};
 for(const draft of [long,short]){
  assert.equal(draftError(draft),'');
  assert.notEqual(draftError({...draft,stop:draft.entry}),'');
  assert.notEqual(draftError({...draft,targets:[...draft.targets].reverse()}),'');
  assert.notEqual(draftError({...draft,trailing:{...draft.trailing,activation:draft.targets[1].price}}),'');
 }
 const market={...long,orderType:'MARKET' as const,execution:{...defaultExecution,condition:'MARK_AT_OR_ABOVE' as const,trigger:p(2)}};
 assert.equal(draftError(market),'');
 assert.notEqual(draftError({...market,execution:{...market.execution,trigger:market.stop}}),'');
 const grid={...defaultGrid,lower:p(3),upper:p(7),upperStop:p(9),intervals:'2'};
 const directional={...previewBotDraft,kind:'GRID' as const,grid,entry:grid.lower,stop:p(1),target:grid.upper};
 assert.equal(draftError(directional),'');
 assert.notEqual(draftError({...directional,entry:grid.upper}),'');
 assert.equal(draftError({...directional,kind:'NEUTRAL',entry:p(5)}),'');
 assert.notEqual(draftError({...directional,kind:'NEUTRAL',entry:p(4)}),'');
 assert.notEqual(draftError({...long,targets:[{price:'9'.repeat(129),percent:'100'}]}),'');
});
