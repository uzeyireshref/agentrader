import {test} from 'node:test';
import assert from 'node:assert/strict';
import {BotApiError,exchangeDiagnosticMessage,jobProblem,preflightDiagnosticMessage,type BotJob} from '../src/trading/botApi';
test('completed job preserves an unsent close reason after reload',()=>{
 const job={action:'CONFIRM',state:'SUCCEEDED',result_state:'NOT_SENT'} as BotJob;
 assert.match(jobProblem({...job,preflight_reason:'LOCAL_RATE_LIMIT'})??'',/sorgu sınırına/);
 assert.match(jobProblem({...job,preflight_reason:'POSITION_QUANTITY_MISMATCH'})??'',/pozisyon miktarı.*gerçekleşme kayıtları/);
 assert.match(jobProblem({...job,result:{state:'NOT_SENT',delivery_status:'NOT_SENT',reason:'REQUEST_BUDGET_PRE_DISPATCH'}})??'',/süre doldu/);
 assert.match(jobProblem(job)??'',/gönderilmedi/);
});
test('preflight reasons explain only explicit typed rejections and leave unknown failures generic',()=>{
 for(const reason of ['GRID_BUDGET_TOO_SMALL','GRID_PRICE_OUTSIDE_BAND','ACCOUNT_NOT_ELIGIBLE','ACCOUNT_MODE_MISMATCH','ACCOUNT_SETTINGS_MISMATCH','ACCOUNT_NOT_FLAT','SNAPSHOT_STALE','COLLATERAL_INSUFFICIENT','BUDGET_TOO_SMALL','PRICE_OUTSIDE_PROTECTION','PRICE_DRIFT_EXCEEDED','NOTIONAL_LIMIT','POSITION_COUNT_LIMIT','TRADE_RISK_LIMIT','TOTAL_RISK_LIMIT','DAILY_LOSS_LIMIT','LIQUIDATION_BUFFER']){
  const diagnostic={category:'PREFLIGHT',reason,correlation_id:'job-test'};
  assert.ok(preflightDiagnosticMessage(diagnostic));
  assert.equal(new BotApiError('BOT_VALIDATION_OR_PREFLIGHT_REJECTED',diagnostic).message,preflightDiagnosticMessage(diagnostic));
  assert.match(new BotApiError('WORKER_INTERRUPTED',diagnostic).message,/yeniden gönderilmedi/);
 }
 assert.match(preflightDiagnosticMessage({category:'PREFLIGHT',reason:'ACCOUNT_MODE_UNVERIFIED'}) ?? '', /Tek yön \/ Hedge bilgisi alınamadı/);
 for(const reason of ['PEER_SETTINGS_UNVERIFIED','SYMBOL_SETTINGS_UNVERIFIED','SYMBOL_RISK_RESTRICTED','SYMBOL_ORDER_LIMIT','ORDER_COUNT_UNVERIFIED',
  'SYMBOL_FILTERS_UNVERIFIED','SYMBOL_NOT_TRADING','ORDER_TYPE_UNSUPPORTED','BRACKETS_UNVERIFIED','BRACKET_LIMIT','MULTI_ASSETS_UNVERIFIED','COLLATERAL_UNVERIFIED','PLAN_TIME_INVALID'])
  assert.ok(preflightDiagnosticMessage({category:'PREFLIGHT',reason}));
 for(const reason of ['UNKNOWN','__proto__','toString'])assert.equal(preflightDiagnosticMessage({category:'PREFLIGHT',reason}),null);
 assert.equal(preflightDiagnosticMessage({category:'EXCHANGE',reason:'DAILY_LOSS_LIMIT'}),null);
});
test('local quota and failed reads explain different causes',()=>{
 const msg=(delivery_status:string,reason?:string)=>new BotApiError('BOT_EXCHANGE_UNAVAILABLE',{category:'EXCHANGE',delivery_status,reason}).message;
 assert.match(msg('NOT_SENT','LOCAL_RATE_LIMIT'),/istek sınırına/);
 assert.match(msg('READ_FAILED'),/verisi okunamadı/);
 assert.match(msg('READ_FAILED','READ_BUDGET_EXPIRED'),/ayrılan sürede/);
 assert.doesNotMatch(msg('UNKNOWN','LOCAL_RATE_LIMIT'),/istek sınırına/);
});

test('only a proven exchange rejection receives a specific explanation',()=>{
 for(const code of [-2019,-2027,-4061,-1111,-4164]){
  assert.ok(exchangeDiagnosticMessage({category:'EXCHANGE',delivery_status:'REJECTED',code}));
  for(const delivery_status of ['UNKNOWN','NOT_SENT','READ_FAILED'])assert.equal(exchangeDiagnosticMessage({category:'EXCHANGE',delivery_status,code}),null);
 }
 assert.equal(exchangeDiagnosticMessage({category:'EXCHANGE',delivery_status:'REJECTED',code:-1013}),null);
 assert.match(new BotApiError('BOT_EXCHANGE_UNAVAILABLE',{category:'EXCHANGE',delivery_status:'UNKNOWN',code:-2019}).message,/mevcut kimlikle/);
});

test('an intentionally disabled stop is distinct from missing protection',()=>{
 const disabled=preflightDiagnosticMessage({category:'PREFLIGHT',reason:'SESSION_STOP_DISABLED'});
 const missing=preflightDiagnosticMessage({category:'PREFLIGHT',reason:'SESSION_PROTECTION_UNVERIFIED'});
 assert.match(disabled!,/planında Stop Loss kapalı/);
 assert.match(disabled!,/başka bir sembolde.*bakım teminatını/);
 assert.match(missing!,/doğrulanamadı/);
});

test('exchange filter failures have specific public messages',()=>{
 for(const reason of ['PRICE_FILTER_REJECTED','LOT_SIZE_REJECTED','MIN_NOTIONAL_REJECTED','TARGET_SYMBOL_OCCUPIED','SYMBOL_PLAN_ACTIVE','SESSION_PROTECTION_UNVERIFIED','SESSION_ENTRY_CONFLICT',
  'ORDER_OWNERSHIP_UNVERIFIED','ALGO_OWNERSHIP_UNVERIFIED','POSITION_OWNERSHIP_UNVERIFIED','POSITION_QUANTITY_MISMATCH']){
  const diagnostic={category:'PREFLIGHT',reason};
  assert.ok(preflightDiagnosticMessage(diagnostic));
  assert.equal(new BotApiError('BOT_VALIDATION_OR_PREFLIGHT_REJECTED',diagnostic).message,preflightDiagnosticMessage(diagnostic));
 }
});
