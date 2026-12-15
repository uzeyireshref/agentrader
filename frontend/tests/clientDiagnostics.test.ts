import assert from 'node:assert/strict';
import {test} from 'node:test';
import {reportFormFailure, reportNativeFormFailure} from '../src/clientDiagnostics';

test('only projected fields are sent and manual attempts remain distinct', async (t) => {
  const deliveries: Array<{path: unknown; init: RequestInit | undefined}> = [];
  t.mock.method(globalThis, 'fetch', async (path: unknown, init?: RequestInit) => {
    deliveries.push({path, init});
    return new Response(null, {status: 204});
  });
  const draft = {execution: {leverage: '0', margin: 'ISOLATED', token: 'fake-secret'}, notes: 'fake-secret'};
  reportFormFailure('PLAN_PREVIEW', 'FORM_INVALID', draft);
  reportFormFailure('PLAN_PREVIEW', 'FORM_INVALID', draft);
  const form = {} as HTMLFormElement;
  reportNativeFormFailure(form, 'PRICE_ALERT');
  reportNativeFormFailure(form, 'PRICE_ALERT');
  await Promise.resolve();
  reportNativeFormFailure(form, 'PRICE_ALERT');
  assert.equal(deliveries.length, 4);
  const payloads = deliveries.map(({path, init}) => {
    assert.equal(path, '/api/diagnostics/client-errors');
    assert.equal(init?.credentials, 'same-origin');
    assert.equal(init?.method, 'POST');
    assert.doesNotMatch(String(init?.body), /fake-secret/);
    return JSON.parse(String(init?.body));
  });
  assert.deepEqual(payloads.map(p => p.action), ['PLAN_PREVIEW','PLAN_PREVIEW','PRICE_ALERT','PRICE_ALERT']);
  for (const p of payloads) {
    assert.equal(p.reason, 'FORM_INVALID');
    assert.match(p.attempt_id, /^[0-9a-f-]{36}$/);
  }
  assert.equal(new Set(payloads.map((payload) => payload.attempt_id)).size, 4);
  assert.deepEqual(payloads[0].input, {execution: {leverage: '0', margin: 'ISOLATED'}});
});
