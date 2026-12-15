import {test} from 'node:test';
import assert from 'node:assert/strict';
import {botRequest,runBotJob,BotApiError,BotJobTrackingError} from '../src/trading/botApi';

function receipt(action: string, state = 'PENDING', job_id = 'job-existing') {
  return {job_id, action, state, created_at: 1, updated_at: 1, error_code: null, automatic_resend: false, result: null};
}

test('a lost POST response retains request identity and is never resubmitted',async()=>{
 const original = globalThis.fetch;
 const submissions: Array<{action:string; request_id:string; payload:unknown}> = [];
 globalThis.fetch = async (_url, init) => {
   submissions.push(JSON.parse(String(init?.body)));
   throw Error('response lost');
 };
 try {
   for (const payload of [{}, {review_id:'accepted-review'}]) {
     const index = submissions.length;
     await assert.rejects(runBotJob('CONFIRM',payload), e => e instanceof BotJobTrackingError &&
       e.requestId === submissions[index].request_id && e.jobId === null);
     assert.equal(submissions.length, index + 1);
     assert.equal(submissions[index].action, 'CONFIRM');
     assert.deepEqual(submissions[index].payload, payload);
     assert.ok(submissions[index].request_id.length > 0);
   }
   assert.notEqual(submissions[0].request_id, submissions[1].request_id);
 } finally { globalThis.fetch = original; }
});

test('a failed result lookup preserves the accepted job identity without another POST',async()=>{
 const original=globalThis.fetch;let posts=0;const updates:string[]=[];
 globalThis.fetch=async(_url,init)=>{
  if(init?.method==='POST'){posts++;return new Response(JSON.stringify(receipt('CONFIRM')));}
  throw Error('GET disconnected');
 };
 try{await assert.rejects(runBotJob('CONFIRM',{},j=>updates.push(j.state)),e=>e instanceof BotJobTrackingError&&e.jobId==='job-existing');assert.equal(posts,1);assert.deepEqual(updates,['PENDING']);}
 finally{globalThis.fetch=original;}
});

test('terminal rejection is delivered to the UI before the public error is raised',async()=>{
 const original=globalThis.fetch;const updates:string[]=[];
 globalThis.fetch=async(_url,init)=>new Response(JSON.stringify(init?.method==='POST'
  ?receipt('CONFIRM')
  :{...receipt('CONFIRM','FAILED'),error_code:'PLAN_PREFLIGHT_CHANGED'}));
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

test('a revoked result read retains both accepted job identity and the authorization failure', async () => {
  const original = globalThis.fetch;
  const calls: string[] = [], updates: string[] = [];
  globalThis.fetch = async (_url, init) => {
    calls.push(init?.method ?? 'GET');
    if (init?.method === 'POST') {
      return Response.json(receipt('SNAPSHOT'));
    }
    return Response.json({error: {code: 'UNAUTHORIZED'}}, {status: 401});
  };
  try {
    await assert.rejects(runBotJob('SNAPSHOT', {}, job => updates.push(job.state)), error =>
      error instanceof BotJobTrackingError && error.jobId === 'job-existing' &&
      error.cause instanceof BotApiError && error.cause.code === 'UNAUTHORIZED');
    assert.deepEqual(calls, ['POST', 'GET']);
    assert.deepEqual(updates, ['PENDING']);
  } finally {
    globalThis.fetch = original;
  }
});

test('terminal submission and lookup retain the same session owner without replay', async () => {
  const original = globalThis.fetch;
  const calls: Array<[string | undefined, string | null]> = [];
  globalThis.fetch = async (_url, init) => {
    calls.push([init?.method, new Headers(init?.headers).get('X-Agentrader-Session-Owner')]);
    if (init?.method === 'POST') {
      return Response.json(receipt('CONFIRM'));
    }
    return Response.json({error: {code: 'SESSION_CHANGED'}}, {status: 409});
  };
  try {
    await assert.rejects(runBotJob('CONFIRM', {}, undefined, undefined, 'session-a'), error =>
      error instanceof BotJobTrackingError && error.jobId === 'job-existing' &&
      error.cause instanceof BotApiError && error.cause.code === 'SESSION_CHANGED');
    assert.deepEqual(calls, [['POST', 'session-a'], ['GET', 'session-a']]);
  } finally {
    globalThis.fetch = original;
  }
});

for (const [scenario, override] of [
  ['matching confirmation', {}],
  ['another job', {job_id: 'other'}],
  ['missing job ID', {job_id: undefined}],
  ['different action', {action: 'SAVE_PLAN'}],
] as const) {
  test('confirmation lookup binds its result to the accepted job and action · ' + scenario, async t => {
    const calls: string[] = [], updates: string[] = [];
    const pending = receipt('CONFIRM', 'PENDING', 'accepted');
    t.mock.method(globalThis, 'fetch', async (url: RequestInfo | URL, init?: RequestInit) => {
      calls.push(init?.method + ' ' + url);
      if (init?.method === 'POST') return Response.json(pending);
      return Response.json({...pending, ...override, updated_at: 2, state: 'SUCCEEDED', result: {state: 'APPLIED'}});
    });
    const request = runBotJob('CONFIRM', {review_id: 'review'}, job => updates.push(job.state));
    if (scenario === 'matching confirmation') {
      const job = await request;
      assert.equal(job.job_id, pending.job_id);
      assert.deepEqual(job.result, {state: 'APPLIED'});
      assert.deepEqual(updates, ['PENDING', 'SUCCEEDED']);
    } else {
      await assert.rejects(request, e => e instanceof BotJobTrackingError && e.jobId === pending.job_id);
      assert.deepEqual(updates, ['PENDING']);
    }
    assert.deepEqual(calls, ['POST /api/bot/jobs', 'GET /api/bot/jobs/accepted']);
  });
}
