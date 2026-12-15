import {test} from 'node:test';
import assert from 'node:assert/strict';
import {pairIntentHeaders,workerCanRead,workerIssue,workerCanExecute,workerCanPreviewNewRisk} from '../src/trading/botConnection';
import type {BotStatus} from '../src/trading/botApi';

test('a fresh heartbeat with a worker error cannot admit more account reads',()=>{
 const fresh={enabled:true,worker:'FRESH'} as BotStatus;
 assert.equal(workerCanRead(fresh),true);
 for(const error_code of ['EXECUTION_BUSY','BOT_MONITOR_UNAVAILABLE','BOT_STORAGE_UNAVAILABLE','DEMO_CREDENTIALS_REQUIRED','UNEXPECTED']){
  const status={...fresh,error_code};
  assert.equal(workerCanRead(status),false);
  assert.ok(workerIssue(status));
 }
 assert.equal(workerCanRead({...fresh,enabled:false}),false);
 assert.equal(workerCanRead({...fresh,worker:'OFFLINE'}),false);
 assert.equal(workerCanRead(null),false);
 const ready = {state:'READY', live:true, progressing:true, reasons:[]};
 const worker = {...fresh, execution_enabled:true, protection_enabled:true, readiness:ready};
 assert.equal(workerCanExecute(worker), true);
 for (const reason of ['ENTRY_HALTED','FINANCIAL_DELIVERY_UNCERTAIN','RESTORE_RECONCILIATION_REQUIRED']) {
   const blocked = {...worker, readiness:{...ready, reasons:['READ_ONLY',reason]}};
   assert.equal(workerCanExecute(blocked), false, reason);
   assert.equal(workerCanExecute(blocked, true), true, reason);
   assert.equal(workerCanPreviewNewRisk({...blocked, execution_enabled:false}), false, reason);
 }
 const fault = {...worker, error_code:'WORKER_READINESS_STORAGE_UNAVAILABLE'};
 assert.equal(workerCanRead(fault), true);
 assert.equal(workerCanExecute(fault), false);
 assert.equal(workerCanExecute(fault, true), true);
 assert.equal(workerCanExecute({...fault, protection_enabled:false}, true), false);
});

test('each pairing request binds a new intent to its cookie and header', () => {
  const browser = {cookie: ''};
  const page = {protocol: 'http:'};
  Object.assign(globalThis, {document: browser, location: page});
  try {
    const first = pairIntentHeaders()['X-Agentrader-Pair-Intent'];
    assert.match(first, /^[a-f0-9]{32}$/);
    assert.equal(browser.cookie, `agentrader_pair_intent=${first}; Path=/; SameSite=Strict; Max-Age=43260`);
    page.protocol = 'https:';
    const second = pairIntentHeaders()['X-Agentrader-Pair-Intent'];
    assert.notEqual(second, first);
    assert.equal(browser.cookie, `agentrader_pair_intent=${second}; Path=/; SameSite=Strict; Max-Age=43260; Secure`);
  } finally {
    Reflect.deleteProperty(globalThis, 'document');
    Reflect.deleteProperty(globalThis, 'location');
  }
});
