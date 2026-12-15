import {test} from 'node:test';
import assert from 'node:assert/strict';
import {LatestRead} from '../src/latestRead.ts';
test('obsolete completion cannot clear current read pending state',async()=>{const reads=new LatestRead();let releaseA!:()=>void,releaseB!:()=>void;const a=reads.run(()=>new Promise<void>(resolve=>{releaseA=resolve;}),()=>{},()=>{});const b=reads.run(()=>new Promise<void>(resolve=>{releaseB=resolve;}),()=>{},()=>{});assert.equal(reads.pending,true);releaseA();await a;assert.equal(reads.pending,true);releaseB();await b;assert.equal(reads.pending,false);reads.invalidate();assert.equal(reads.pending,false);});
function deferred<T>(){let resolve!:(value:T)=>void,reject!:(reason:unknown)=>void;const promise=new Promise<T>((yes,no)=>{resolve=yes;reject=no;});return {promise,resolve,reject};}
test('late original load cannot overwrite newer refresh value',async()=>{const reads=new LatestRead(),a=deferred<string>(),b=deferred<string>();const values:string[]=[],errors:unknown[]=[];const first=reads.run(()=>a.promise,v=>values.push(v),e=>errors.push(e));const second=reads.run(()=>b.promise,v=>values.push(v),e=>errors.push(e));b.resolve('revision 2');await second;a.resolve('revision 1');await first;assert.deepEqual(values,['revision 2']);assert.deepEqual(errors,[]);});
test('A to B to A cannot revive first A request even though symbol matches', async () => {
 const reads = new LatestRead();
 const values:string[] = [];
 const load = (source:ReturnType<typeof deferred<string>>) =>
   reads.run(() => source.promise, v => values.push(v), e => assert.fail(String(e)));
 const old = deferred<string>(), other = deferred<string>(), fresh = deferred<string>();
 const first = load(old);
 reads.invalidate();
 const between = load(other);
 reads.invalidate();
 const last = load(fresh);
 other.resolve('B');
 await between;
 assert.equal(reads.pending, true);
 assert.deepEqual(values, []);
 fresh.resolve('new A');
 await last;
 old.resolve('old A');
 await first;
 assert.deepEqual(values, ['new A']);
 assert.equal(reads.pending, false);
});
test('obsolete errors do not replace successful current state',async()=>{const reads=new LatestRead(),old=deferred<string>();const values:string[]=[],errors:unknown[]=[];const first=reads.run(()=>old.promise,v=>values.push(v),e=>errors.push(e));await reads.run(async()=> 'current',v=>values.push(v),e=>errors.push(e));old.reject(Error('old 401'));await first;assert.deepEqual(values,['current']);assert.equal(errors.length,0);});
test('unmount or unpair invalidation suppresses pending success and failure',async()=>{for(const fails of [false,true]){const reads=new LatestRead(),old=deferred<string>();let published=0;const first=reads.run(()=>old.promise,()=>published++,()=>published++);reads.invalidate();if(fails)old.reject(Error('network'));else old.resolve('stale');await first;assert.equal(published,0);}});
test('current read errors are published and subsequent retry can succeed',async()=>{const reads=new LatestRead();let value='',errors=0;await reads.run(async()=>{throw Error('network');},()=>{},()=>errors++);await reads.run(async()=> 'saved',v=>value=v,()=>errors++);assert.equal(errors,1);assert.equal(value,'saved');});
