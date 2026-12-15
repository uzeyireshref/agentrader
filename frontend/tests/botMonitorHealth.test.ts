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
 for (const state of ['MANAGING','GRID_RUNNING','NEUTRAL_RUNNING']) {
   const health = {state, observed_at:100, last_success_at:70};
   assert.equal(monitorIsStale(health, 100000), false, state);
   assert.equal(monitorIsStale(health, 100001), true, state);
   for (const invalid of [0, Number.NaN, Number.POSITIVE_INFINITY, 101]) {
     assert.equal(monitorIsStale({...health, last_success_at:invalid}, 100000), true, state);
   }
 }
});
