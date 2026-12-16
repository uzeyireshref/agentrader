import {test} from 'node:test';
import assert from 'node:assert/strict';
import {jobReceipts, jobOutcome, cancellationText, firstMonitorPending, entryReceipt} from '../src/trading/botOutcome';
import {draftForServer} from '../src/trading/botApi';
import {previewBotDraft} from '../src/trading/orderDraft';
import type {BotSnapshot, BotJob, BotStatus, LiveSession} from '../src/trading/botApi';
test('queue success does not hide uncertain, rejected or partial business results',()=>{
 const job={state:'SUCCEEDED',result:null} as BotJob;
 assert.equal(jobOutcome(job),'Talep işlendi');
 for (const [state, label] of [
   ['NOT_SENT', 'Gönderilmedi'],
   ['READ_FAILED', 'Sorgu doğrulanamadı'],
   ['MONITOR_BUDGET_DEFERRED', 'Emir ve koruma doğrulaması sürüyor'],
   ['ENTRY_SUBMITTED', 'Giriş gönderildi · koruma doğrulanıyor'],
 ]) {
   assert.equal(jobOutcome({...job, result:{state}}), label);
   assert.equal(jobOutcome({...job, result_state:state}), label);
 }
 assert.equal(jobOutcome({...job, result:{state:'FINAL_WITH_ERRORS', close_phase:'NO_FILL'}}), 'Gerçekleşme yok');
 assert.equal(jobOutcome({...job,result_state:'UNKNOWN'}),'Sonuç belirsiz · inceleme gerekiyor');
 const filled=jobOutcome({...job,result:{state:'UNKNOWN',close_phase:'FULL_FILL'}});
 assert.match(filled,/tamamen gerçekleşti.*henüz doğrulanmadı.*Tekrar emir göndermeyin/);
 assert.equal(jobOutcome({...job,result_state:'UNKNOWN',close_phase:'FULL_FILL'}),filled);
 for(const [state,label] of [['UNKNOWN','Sonuç belirsiz · inceleme gerekiyor'],['FINAL_WITH_ERRORS','Kısmi sonuç · hata var'],['REJECTED','Borsa veya işlem kontrolü reddetti'],['APPLIED','Uygulandı']])assert.equal(jobOutcome({...job,result:{state}}),label);
 assert.equal(jobOutcome({...job,state:'NEEDS_REVIEW'}),'İnceleme gerekiyor');
});

test('canceled entry distinguishes historical evidence, partial fills and unreleased sessions', () => {
  const entry = {quantity:'1', filled:'0.000', reason:null, observed_ms:3000};
  const plan = {state:'CLOSED', released_session_id:'session', digest:'digest', approval_until:2,
    plan:{plan_id:'p', version:1, symbol:'BTCUSDT', direction:'LONG'}, canceled_entry:entry};
  assert.match(cancellationText(plan)!, /Pozisyon açılmadı.*Kesin iptal nedeni kaydedilmemiş.*süresi dolmuştu/);
  const manual = cancellationText({...plan, canceled_entry:{...entry, reason:'OPERATOR'}})!;
  assert.match(manual, /Pozisyon açılmadı.*kullanıcı iptal talebi/);
  assert.doesNotMatch(manual, /süresi dolmuştu/);
  assert.equal(cancellationText({...plan, released_session_id:undefined}), undefined);
  const partial = cancellationText({...plan, canceled_entry:{...entry, filled:'0.01', reason:'PARTIAL'}})!;
  assert.match(partial, /kalan giriş iptal edildi.*0.01 \/ 1/);
  assert.doesNotMatch(partial, /Pozisyon açılmadı/);
});

test('first observation grace cannot hide a stalled worker or a paused session',()=>{
  const status = {worker:'FRESH', readiness:{progressing:true}} as BotStatus;
  const row = {session_id:'s', symbol:'BTCUSDT', monitor_paused:false,
    monitor:{health:'NOT_OBSERVED' as const, started_ms:1000}};
  assert.equal(firstMonitorPending(row, 30000, status),true);
  assert.equal(firstMonitorPending(row, 999, status), false);
  assert.equal(firstMonitorPending(row, 2000, {...status, readiness:{...status.readiness!, progressing:false}}), false);
  assert.equal(firstMonitorPending(row, 31000, status),false);
  assert.equal(firstMonitorPending({...row,monitor_paused:true}, 2000, status),false);
  assert.equal(firstMonitorPending(row, 2000, {...status,worker:'STALE'}),false);
  assert.equal(firstMonitorPending({...row,monitor:{health:'STOPPED'}}, 2000, status),false);
});
test('pending cancel is distinct from terminal partial entry and from a racing fill',()=>{
  const s = {engine:'v2', entry_observation:{quantity:'0.0416',filled:'0.0080',unfilled:'0.0336',
    observed_ms:1000, status:'PARTIALLY_FILLED', cancel_pending:true, cancel_reason:'PARTIAL'}} as LiveSession;
  assert.match(entryReceipt(s)!, /henüz doğrulanmadı/);
  s.entry_observation!.status='CANCELED';
  assert.match(entryReceipt(s)!, /0.0080 \/ 0.0416.*İptal edilen miktar 0.0336/);
  Object.assign(s.entry_observation!, {status:'FILLED',filled:'0.0416',unfilled:'0'});
  assert.match(entryReceipt(s)!, /tamamen gerçekleşti/);
  assert.doesNotMatch(entryReceipt(s)!, /iptal/);
});

test('only resting SINGLE orders carry a partial fill preference',()=>{
  const draft = {...previewBotDraft,keepRemainder:true};
  assert.equal(draftForServer(previewBotDraft).keepRemainder,true);
  assert.equal(draftForServer({...draft,keepRemainder:false}).keepRemainder,false);
  for(const kind of ['GRID','NEUTRAL'] as const)
    assert.equal(draftForServer({...draft,kind}).keepRemainder,undefined);
  assert.equal(draftForServer({...draft,orderType:'MARKET'}).keepRemainder,undefined);
  for(const tif of ['GTC','GTX','GTD','IOC','FOK'] as const){
    const sent = draftForServer({...draft,options:{tif,stp:'',expires:'2030-01-01T00:00:00Z'}});
    assert.equal(sent.keepRemainder,['IOC','FOK'].includes(tif)?undefined:true);
  }
});

test('an interrupted confirmation needs a matching protected fill and a fresh active monitor', () => {
  const job = {action:'CONFIRM', job_id:'confirm', state:'NEEDS_REVIEW',
    updated_at:2, error_code:'WORKER_INTERRUPTED'} as BotJob;
  const older = {...job, job_id:'other', updated_at:1};
  const session = {confirmation_id:'confirm', session_id:'s', state:'PROTECTED',
    entry_observation:{status:'FILLED'}, runtime_health:{state:'MANAGING'}};
  const monitor = {session_id:'s', monitor:{health:'FRESH'}};
  function select(live = {}, watch = {}) {
    const snapshot = {sessions:[{...session, ...live}], plans:[], commands:[]} as unknown as BotSnapshot;
    const status = {monitors:[{...monitor, ...watch}]} as BotStatus;
    return jobReceipts([job, older], snapshot, status);
  }
  assert.deepEqual(select().reviewJobs, [older]);
  assert.equal(select().latestReview, older);
  const offline: BotStatus = {enabled:true, worker:'NOT_READY', execution_enabled:false, error_code:null,
    environment:'demo', product:'USD-M', recorded_closes:{confirm:'cmd-'+'a'.repeat(40)}};
  const cached = (id: string) => ({observed_at:3, plans:[], sessions:[], commands:[
    {command_id:id, state:'UNKNOWN', confirmation_id:'confirm'}
  ]} as unknown as BotSnapshot);
  assert.deepEqual(jobReceipts([job, older], null, offline).reviewJobs, [older]);
  assert.deepEqual(jobReceipts([job, older], cached('cmd-'+'a'.repeat(40)), offline).reviewJobs, [older]);
  for (const pending of [
    select({confirmation_id:'unrelated'}),
    select({entry_observation:{status:'PARTIALLY_FILLED'}}),
    select({monitor_paused:true}),
    select({runtime_health:{state:'MONITOR_BUDGET_DEFERRED'}}),
    select({state:'PROTECTION_REQUIRED'}),
    select({}, {session_id:'different'}),
    select({}, {monitor_paused:true}),
    select({}, {monitor:{health:'STALE'}}),
    jobReceipts([job, older], cached('cmd-'+'b'.repeat(40)), offline),
    jobReceipts([job, older], null, {...offline, worker:'FRESH'}),
    jobReceipts([job, older], null, {...offline, recorded_closes:{confirm:'invalid'}}),
    jobReceipts([job, older], null, null),
  ]) {
    assert.deepEqual(pending.reviewJobs, [job, older]);
    assert.equal(pending.latestReview, job);
  }
});
