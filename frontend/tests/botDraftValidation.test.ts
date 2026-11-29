import {test} from 'node:test';
import assert from 'node:assert/strict';
import {draftValidation} from '../src/botDraftValidation';
import {createLiveBotDraft} from '../src/botLiveDraft';
import {defaultExecution,defaultGrid,draftError,initialBotDraft,type BotDraft} from '../src/botPrototype';
test('empty live form identifies every missing field before any preview',()=>{
 assert.deepEqual(Object.keys(draftValidation(createLiveBotDraft()).fields),['entry','stop','target','amount']);
 assert.equal(draftValidation(initialBotDraft).message,'');
});
test('direction errors attach to stop and target and do not change decimal input',()=>{
 const draft={...initialBotDraft,stop:'91000',target:'89000'};
 const result=draftValidation(draft);
 assert.deepEqual(Object.keys(result.fields),['stop','target']);
 assert.equal(draft.stop,'91000');
 assert.ok(draftValidation({...initialBotDraft,amount:'1,5'}).fields.amount);
});
test('grid bounds, intervals and blank budget receive distinct field errors',()=>{
 const result=draftValidation({...initialBotDraft,kind:'GRID',grid:{...defaultGrid,lower:'91000',upper:'89000',intervals:'1',budget:''}});
 for(const field of ['grid.upper','grid.intervals','grid.budget'])assert.ok(result.fields[field]);
});
test('directional grid accepts a stop inside its band and a target exactly at the exit boundary',()=>{
 const valid={...initialBotDraft,kind:'GRID' as const,stop:'89500',target:'91000',grid:{...defaultGrid}};
 assert.equal(draftValidation(valid).message,'');
 assert.ok(draftValidation({...valid,stop:'90001'}).fields.stop);
 assert.ok(draftValidation({...valid,target:'90999'}).fields.target);
});

test('only executable limit and protection prices require the exchange tick',()=>{
 const draft={...initialBotDraft,entry:'90000.123456',stop:'88000.15',target:'94000.25'};
 const fields=draftValidation(draft,'0.10').fields;
 for(const field of ['entry','stop','target'])assert.match(fields[field],/0.10/);
 assert.equal(draftValidation({...draft,orderType:'MARKET',stop:'88000.1',target:'94000.2'},'0.10').message,'');
 assert.ok(draftValidation({...initialBotDraft,targets:[{price:'94000.15',percent:'100'}]},'0.10').fields['targets.0.price']);
});

test('invalid advanced execution fields have field-specific errors',()=>{
 const fields=draftValidation({...initialBotDraft,execution:{leverage:'0',margin:'CROSSED',positionMode:'one-way',condition:'MARK_AT_OR_BELOW',trigger:'',driftBps:'101'}}).fields;
 for(const key of ['execution.leverage','execution.driftBps','execution.trigger'])assert.ok(fields[key]);
});

const fine = (step: number) => '100.' + String(step).padStart(18, '0');
const fineGrid = {...defaultGrid, lower: fine(3), upper: fine(11), upperStop: fine(13), intervals: '2'};
const directional: BotDraft = {...initialBotDraft, kind: 'GRID', grid: fineGrid, entry: fine(3),
 stop: fine(1), target: fine(11)};

test('form and model accept exact GRID entry and exit boundaries in both directions', () => {
 const short: BotDraft = {...directional, side: 'Short', entry: fine(7), stop: fine(13), target: fine(3)};
 for (const draft of [directional, short, {...short, entry: fine(3), target: fine(1)}]) {
  assert.equal(draftError(draft), '');
  assert.equal(draftValidation(draft).message, '');
 }
 for (const [draft, field] of [
  [{...directional, entry: fine(11)}, 'entry'],
  [{...directional, grid: {...fineGrid, upper: fine(3)}}, 'grid.upper'],
  [{...directional, grid: {...fineGrid, upper: fine(1)}}, 'grid.upper'],
  [{...directional, stop: fine(3)}, 'stop'],
  [{...directional, target: fine(9)}, 'target'],
  [{...short, stop: fine(5)}, 'stop'],
  [{...short, target: fine(5)}, 'target'],
  [{...short, entry: fine(3)}, 'target'],
 ] as const) {
  assert.ok(draftError(draft), field);
  assert.ok(draftValidation(draft).fields[field], field);
 }
});

test('NEUTRAL form and model share exact interior, stop and arithmetic level checks', () => {
 const neutral: BotDraft = {...directional, kind: 'NEUTRAL', entry: fine(7)};
 assert.equal(draftError(neutral), '');
 assert.equal(draftValidation(neutral).message, '');
 for (const [draft, field] of [
  [{...neutral, entry: fine(3)}, 'entry'],
  [{...neutral, entry: fine(11)}, 'entry'],
  [{...neutral, stop: fine(3)}, 'stop'],
  [{...neutral, grid: {...fineGrid, upperStop: fine(11)}}, 'grid.upperStop'],
  [{...neutral, grid: {...fineGrid, longPercent: '100'}}, 'grid.longPercent'],
 ] as const) {
  assert.ok(draftError(draft), field);
  assert.ok(draftValidation(draft).fields[field], field);
 }
 const between = {...neutral, entry: fine(5)};
 assert.match(draftError(between), /iç grid/);
 assert.match(draftValidation(between).message, /iç grid/);
 const nearEndpoint = {...neutral, entry: fine(4), grid: {...fineGrid, upper: '101', upperStop: '102'}};
 assert.match(draftValidation(nearEndpoint).message, /iç grid/);
});

test('rounded NEUTRAL geometric center reaches backend preflight', () => {
 const draft: BotDraft = {...directional, kind: 'NEUTRAL', entry: '102', stop: '99',
  grid: {...fineGrid, lower: '100', upper: '105', upperStop: '110', spacing: 'GEOMETRIC'}};
 assert.equal(draftValidation(draft).message, '');
 assert.ok(draftValidation({...draft, entry: '100'}).fields.entry);
});

test('conditional SINGLE uses executable first target, and trailing uses executable last target', () => {
 const draft: BotDraft = {...initialBotDraft, orderType: 'MARKET',
  stop: fine(1), entry: fine(3), target: fine(9),
  targets: [{price: fine(7), percent: '50'}, {price: fine(11), percent: '50'}],
  execution: {...defaultExecution, condition: 'MARK_AT_OR_ABOVE', trigger: fine(5)},
  trailing: {activation: fine(9), distance: '10', step: '1', nativeStop: false}};
 assert.equal(draftValidation(draft).message, '');
 assert.match(draftValidation({...draft, execution: {...draft.execution!, trigger: fine(7)}}).message, /ilk hedef/);
 assert.match(draftValidation({...draft, trailing: {...draft.trailing!, activation: fine(11)}}).message, /son hedef/);
});

test('NEUTRAL arithmetic center matches finite Decimal level rounding', () => {
 const base: BotDraft = {...directional, kind: 'NEUTRAL', stop: '99',
  entry: '100.3333333333333333333333333',
  grid: {...fineGrid, lower: '100', upper: '101', upperStop: '110', intervals: '3'}};
 for (const entry of ['100.3333333333333333333333333', '100.6666666666666666666666667']) {
  assert.equal(draftError({...base, entry}), '');
  assert.equal(draftValidation({...base, entry}).message, '');
 }
 for (const entry of ['100.3333333333333333333333332', '100.3333333333333333333333334', '100.5']) {
  assert.match(draftError({...base, entry}), /iç grid/);
  assert.match(draftValidation({...base, entry}).message, /iç grid/);
 }
 const narrow = {...base, entry: '100.0000000000000000000000002',
  grid: {...base.grid!, upper: '100.0000000000000000000000005', intervals: '9'}};
 assert.match(draftError(narrow), /iç grid/);
 assert.match(draftValidation(narrow).message, /iç grid/);
});

test('plan decimal length is shared across strategies and advanced price fields', () => {
 const withLength = (length: number) => '100.01'.padEnd(length, '0');
 const single = {...initialBotDraft, stop: '98.01', target: '102.01'};
 const filter = {minPrice: '0.01', maxPrice: '1000.01', tickSize: '0.02'};
 for (const length of [39, 40]) {
  const draft = {...single, entry: withLength(length)};
  assert.equal(draftError(draft), '');
  assert.equal(draftValidation(draft, filter).message, '');
 }
 for (const length of [41, 45]) {
  const price = withLength(length);
  const draft = {...single, entry: price};
  assert.match(draftError(draft), /40 karakter/);
  assert.match(draftValidation(draft, filter).fields.entry, /40 karakter/);
  assert.match(draftValidation({...directional, grid: {...fineGrid, upper: price}}).fields['grid.upper'], /40 karakter/);
  const neutral: BotDraft = {...directional, kind: 'NEUTRAL', entry: fine(7), grid: {...fineGrid, upperStop: price}};
  assert.match(draftValidation(neutral).fields['grid.upperStop'], /40 karakter/);
  assert.match(draftValidation({...single, entry: '100.01', targets: [{price, percent: '100'}]}).fields['targets.0.price'], /40 karakter/);
  const execution = {...defaultExecution, condition: 'MARK_AT_OR_ABOVE' as const, trigger: price};
  assert.match(draftValidation({...single, entry: '100.01', orderType: 'MARKET', execution}).fields['execution.trigger'], /40 karakter/);
  const trailing = {activation: price, distance: '10', step: '1', nativeStop: false};
  assert.match(draftValidation({...single, entry: '100.01', trailing}).fields['trailing.activation'], /40 karakter/);
 }
});

test('plan decimal adjusted exponent boundaries use exact text across price fields', () => {
 const low = '0.000000000000000001';
 const tooLow = '0.0000000000000000009';
 const high = '9999999999999999999';
 const tooHigh = '10000000000000000000';
 const single = {...initialBotDraft, stop: low, entry: '1', target: high};
 assert.equal(draftValidation(single).message, '');
 assert.match(draftValidation({...single, stop: tooLow}).fields.stop, /ondalık aralığın/);
 assert.match(draftValidation({...single, target: tooHigh}).fields.target, /ondalık aralığın/);
 assert.match(draftValidation({...single, entry: '0000.0000000000000000001'}).fields.entry, /ondalık aralığın/);
 assert.equal(draftValidation({...single, entry: '0001.0000'}).message, '');
 assert.ok(draftValidation({...single, entry: '1e0'}).fields.entry);
 assert.ok(draftValidation({...single, entry: '0.000'}).fields.entry);
});
