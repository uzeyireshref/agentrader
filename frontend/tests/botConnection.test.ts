import {test} from 'node:test';
import assert from 'node:assert/strict';
import {pairIntentHeaders,workerCanRead,workerIssue} from '../src/trading/botConnection';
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
