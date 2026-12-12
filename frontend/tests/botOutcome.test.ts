import {test} from 'node:test';
import assert from 'node:assert/strict';
import {jobOutcome, cancellationText} from '../src/botOutcome';
import type {BotJob} from '../src/botApi';
test('queue success does not hide uncertain, rejected or partial business results',()=>{
 const job={state:'SUCCEEDED',result:null} as BotJob;
 assert.equal(jobOutcome(job),'Talep işlendi');
 assert.equal(jobOutcome({...job,result_state:'UNKNOWN'}),'Sonuç belirsiz · inceleme gerekiyor');
 for(const [state,label] of [['UNKNOWN','Sonuç belirsiz · inceleme gerekiyor'],['FINAL_WITH_ERRORS','Kısmi sonuç · hata var'],['REJECTED','Borsa veya işlem kontrolü reddetti'],['APPLIED','Uygulandı']])assert.equal(jobOutcome({...job,result:{state}}),label);
 assert.equal(jobOutcome({...job,state:'NEEDS_REVIEW'}),'İnceleme gerekiyor');
});

test('canceled entry distinguishes historical evidence, partial fills and unreleased sessions', () => {
  const entry = {quantity:'1', filled:'0.000', reason:null, observed_ms:3000};
  const plan = {state:'CLOSED', released_session_id:'session', digest:'digest', approval_until:2,
    plan:{plan_id:'p', version:1, symbol:'BTCUSDT', direction:'LONG'}, canceled_entry:entry};
  assert.match(cancellationText(plan)!, /Pozisyon açılmadı.*Kesin iptal nedeni kaydedilmemiş.*süresi dolmuştu/);
  assert.equal(cancellationText({...plan, released_session_id:undefined}), undefined);
  const partial = cancellationText({...plan, canceled_entry:{...entry, filled:'0.01', reason:'PARTIAL'}})!;
  assert.match(partial, /kalan giriş iptal edildi.*0.01 \/ 1/);
  assert.doesNotMatch(partial, /Pozisyon açılmadı/);
});
