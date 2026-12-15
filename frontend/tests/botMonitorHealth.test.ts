import {test} from 'node:test';
import assert from 'node:assert/strict';
import {monitorIsStale} from '../src/trading/botConnection';
test('recent heartbeat or deferred read is not a successful monitor proof',()=>{
 assert.equal(monitorIsStale({state:'MONITOR_TIMER_DEFERRED',observed_at:100,last_success_at:null},100000),true);
 assert.equal(monitorIsStale({state:'MONITOR_READ_RETRY',observed_at:100,last_success_at:60},100000),true);
 assert.equal(monitorIsStale({state:'MONITOR_READ_RETRY',observed_at:100,last_success_at:90},100000),false);
});
test('legacy verified health remains supported and future or missing proof is stale',()=>{
 assert.equal(monitorIsStale({state:'MANAGING',observed_at:90},100000),false);
 assert.equal(monitorIsStale({state:'MANAGING',observed_at:101},100000),true);
 assert.equal(monitorIsStale(null,100000),true);
});
