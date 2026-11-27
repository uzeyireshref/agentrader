import {test} from 'node:test';
import assert from 'node:assert/strict';
import {botRequest,runBotJob,BotApiError,BotJobTrackingError} from '../src/botApi';

test('a lost POST response retains request identity and is never resubmitted',async()=>{
 const original=globalThis.fetch;let posts=0,requestId='';
 globalThis.fetch=async(_url,init)=>{posts++;requestId=JSON.parse(String(init?.body)).request_id;throw Error('response lost');};
 try{await assert.rejects(runBotJob('CONFIRM',{}),e=>e instanceof BotJobTrackingError&&e.requestId===requestId&&e.jobId===null);assert.equal(posts,1);}
 finally{globalThis.fetch=original;}
});

test('a failed result lookup preserves the accepted job identity without another POST',async()=>{
 const original=globalThis.fetch;let posts=0;const updates:string[]=[];
 globalThis.fetch=async(_url,init)=>{
  if(init?.method==='POST'){posts++;return new Response(JSON.stringify({job_id:'job-existing',state:'PENDING'}));}
  throw Error('GET disconnected');
 };
 try{await assert.rejects(runBotJob('CONFIRM',{},j=>updates.push(j.state)),e=>e instanceof BotJobTrackingError&&e.jobId==='job-existing');assert.equal(posts,1);assert.deepEqual(updates,['PENDING']);}
 finally{globalThis.fetch=original;}
});

test('terminal rejection is delivered to the UI before the public error is raised',async()=>{
 const original=globalThis.fetch;const updates:string[]=[];
 globalThis.fetch=async(_url,init)=>new Response(JSON.stringify(init?.method==='POST'
  ?{job_id:'job-existing',state:'PENDING'}
  :{job_id:'job-existing',state:'FAILED',error_code:'PLAN_PREFLIGHT_CHANGED',result:null}));
 try{await assert.rejects(runBotJob('CONFIRM',{},j=>updates.push(j.state)),e=>e instanceof BotApiError&&e.code==='PLAN_PREFLIGHT_CHANGED');assert.deepEqual(updates,['PENDING','FAILED']);}
 finally{globalThis.fetch=original;}
});

test('an unresponsive request is aborted so the UI cannot wait indefinitely',async(t)=>{
 const original=globalThis.fetch;
 t.mock.timers.enable({apis:['setTimeout']});
 globalThis.fetch=async(_url,init)=>new Promise((_resolve,reject)=>init?.signal?.addEventListener('abort',()=>reject(Error('request aborted'))));
 try{const request=botRequest('/api/bot/status');const rejected=assert.rejects(request,/request aborted/);t.mock.timers.tick(15000);await rejected;}
 finally{globalThis.fetch=original;t.mock.timers.reset();}
});
