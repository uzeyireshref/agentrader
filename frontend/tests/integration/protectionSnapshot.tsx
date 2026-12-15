import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {JSDOM} from 'jsdom';
import {act} from 'react';
import {createRoot} from 'react-dom/client';
import BotConnected from '../../src/trading/BotConnected.tsx';
import {previewBotDraft} from '../../src/trading/orderDraft';
import type {BotSnapshot} from '../../src/trading/botApi.ts';

const fixtureDir = process.env.AGENTRADER_PROTECTION_SNAPSHOT_DIR;
assert.ok(fixtureDir, 'Generate the fixtures with the Python worker and snapshot regression.');

for (const [variant, source] of [['listing', 'Açık emir listesi'], ['detail', 'Emir ayrıntısı']]) {
  test('Hesap renders the real backend protection snapshot for ' + variant, async t => {
    const snapshot: BotSnapshot = JSON.parse(readFileSync(join(fixtureDir, variant + '.json'), 'utf8'));
    const [session] = snapshot.sessions;
    const [leg] = session.runtime_health!.close_status!;
    const [trailing] = leg.local_protections!.filter(row => row.type === 'TRAILING_STOP_MARKET');
    t.mock.timers.enable({apis:['Date'], now:snapshot.observed_at * 1000 + 1000});
    const dom = new JSDOM('<body><div id="root"></div></body>', {url:'http://localhost/?view=bot&section=Hesap'});
    const globals = {window:dom.window, document:dom.window.document,
      HTMLElement:dom.window.HTMLElement, HTMLDialogElement:dom.window.HTMLDialogElement,
      localStorage:dom.window.localStorage, IS_REACT_ACT_ENVIRONMENT:true};
    for (const [key, value] of Object.entries(globals)) {
      const previous = Object.getOwnPropertyDescriptor(globalThis, key);
      t.after(() => {
        if (previous) Object.defineProperty(globalThis, key, previous);
        else Reflect.deleteProperty(globalThis, key);
      });
      Object.defineProperty(globalThis, key, {value, writable:true, configurable:true});
    }
    const host = document.getElementById('root')!;
    const root = createRoot(host);
    const original = globalThis.fetch;
    const actions: string[] = [];
    globalThis.fetch = async (input, init) => {
      const url = String(input);
      let data: unknown = {jobs:[]};
      if (url === '/api/session') data = {enabled:true,authenticated:true,session_owner:'terminal-fixture'};
      else if (url === '/api/bot/status') data = {enabled:true,worker:'FRESH',execution_enabled:false};
      else if (init?.body) {
        actions.push(JSON.parse(String(init.body)).action);
        data = {job_id:'protection-snapshot', action:'SNAPSHOT', state:'SUCCEEDED',
          created_at:1, updated_at:1, error_code:null, automatic_resend:false, result:snapshot};
      }
      return new Response(JSON.stringify(data));
    };
    try {
      await act(async () => root.render(<BotConnected draft={previewBotDraft} onDraft={()=>{}} onChart={()=>{}}/>));
      const text = host.textContent!;
      assert.deepEqual(actions, ['SNAPSHOT']);
      assert.match(text, /Hesap anlık görüntüsündeki miktar 0\.0007.*Rezerv COMMITTED/);
      assert.match(text, /SESSION_REVIEW_REQUIRED.*PROTECTION_UNRESOLVED/);
      assert.match(text, /Yerel koruma TRAILING_STOP_MARKET · NEW/);
      assert.ok(text.includes('Kimlik ' + trailing.client_algo_id));
      assert.ok(text.includes('Doğrulanamayan borsa gözlemi ' + trailing.observed_broker_record!.algo_id + ' / NEW'));
      assert.ok(text.includes('reduceOnly kayıtlı korumayla uyuşmuyor.'));
      assert.ok(text.includes('Kaynak ' + source));
      assert.ok(!text.includes('Kaynak ' + (variant === 'listing' ? 'Emir ayrıntısı' : 'Açık emir listesi')));
      assert.match(text, /· Gözlem /);
      assert.doesNotMatch(text, /Doğrulanan borsa korumaları[^·]*TRAILING_STOP_MARKET/);
    } finally {
      await act(async () => root.unmount());
      globalThis.fetch = original;
      t.mock.timers.reset();
      dom.window.close();
    }
  });
}
