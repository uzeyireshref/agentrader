import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {JSDOM} from 'jsdom';
import {act} from 'react';
import {previewBotDraft} from '../../src/trading/orderDraft';
import type {BotSnapshot} from '../../src/trading/botApi.ts';

const fixtureDir = process.env.AGENTRADER_PROTECTION_SNAPSHOT_DIR;
assert.ok(fixtureDir, 'Generate the fixtures with the Python worker and snapshot regression.');

for (const [variant, source] of [
  ['listing', 'Açık emir listesi'], ['detail', 'Emir ayrıntısı'], ['managed', 'İzleme'],
  ['protection-edit','Taslak'], ['target-reloaded','Devir'], ['now-edit','Giriş'],
  ['trail-edit','Takip'], ['trail-reloaded','Takip devri'], ['remaining-edit','Kalan'], ['exit-pending','Çıkış']
]) {
  test('Hesap renders the real backend protection snapshot for ' + variant, async t => {
    const fixture = JSON.parse(readFileSync(join(fixtureDir, variant + '.json'), 'utf8'));
    const snapshot: BotSnapshot = fixture.snapshot ?? fixture;
    const [session] = snapshot.sessions;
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
    Object.assign(dom.window.HTMLDialogElement.prototype,{
      showModal(this:HTMLDialogElement){this.open=true;},
      close(this:HTMLDialogElement){this.open=false;},
    });
    // React detects input event support at module load. Install the DOM first.
    const {createRoot} = await import('react-dom/client');
    const {default:BotConnected} = await import('../../src/trading/BotConnected.tsx');
    const root = createRoot(host);
    const original = globalThis.fetch;
    const actions: string[] = [];
    const drafts: unknown[] = [];
    globalThis.fetch = async (input, init) => {
      const url = String(input);
      let data: unknown = {jobs:[]};
      if (url === '/api/session') data = {enabled:true,authenticated:true,session_owner:'terminal-fixture'};
      else if (url === '/api/bot/status') data = {enabled:true,worker:'FRESH',execution_enabled:false};
      else if (init?.body) {
        const {action,payload}=JSON.parse(String(init.body));
        actions.push(action);
        if (action==='ANALYZE_PROTECTION') {
          drafts.push(payload);
          const result = drafts.length===1 ? fixture.result : drafts.length===3 ? fixture.stop_only : drafts.length===4 ? fixture.target_only :
            {...fixture.result,basis:'0'.repeat(64)};
          return Response.json({job_id:'compare-'+drafts.length,action,state:'SUCCEEDED',created_at:1,updated_at:1,
            error_code:null,automatic_resend:false,result});
        }
        if (action==='PREVIEW_CONTROL') {
          const preview=payload.kind==='CHANGE_TARGETS'?fixture.target_preview:fixture.preview;
          assert.deepEqual(payload,preview.payload);
          return Response.json({job_id:'stop-preview',action,state:'SUCCEEDED',created_at:1,updated_at:1,
            error_code:null,automatic_resend:false,result:preview});
        }
        data = {job_id:'protection-snapshot', action:'SNAPSHOT', state:'SUCCEEDED',
          created_at:1, updated_at:1, error_code:null, automatic_resend:false, result:snapshot};
      }
      return new Response(JSON.stringify(data));
    };
    try {
      await act(async () => root.render(<BotConnected draft={previewBotDraft} onDraft={()=>{}} onChart={()=>{}}/>));
      const text = host.textContent!;
      assert.deepEqual(actions, ['SNAPSHOT']);
      const risk = host.querySelector('.position-risk')!.textContent!;
      if (variant==='exit-pending') {
        assert.match(risk,/Koruma düzenlemesi kapalı/);
        assert.equal(host.querySelector('.protection-editor'),null);
        assert.equal(host.querySelector('.position-plan'),null);
        return;
      }
      if (variant==='trail-reloaded') {
        assert.match(risk,/Takip 80500 seviyesinde başlar, mesafe %1, asgari adım %0,1/);
        assert.ok(host.querySelector<HTMLInputElement>('.protection-editor [type=checkbox]')!.checked);
        assert.deepEqual([...host.querySelectorAll<HTMLInputElement>('.protection-editor input:not([type=checkbox])')]
          .map(el=>el.value).slice(-3),['80500','1','0.1']);
        return;
      }
      if (variant==='target-reloaded') {
        assert.match(risk,/Take Profit82\.000,00 \(doğrulandı\)/);
        assert.match(risk,/Güncel hedefler \(sürüm 1\) 81\.000,00 \(%50\) \/ 82\.000,00 \(%50\)/);
        assert.deepEqual([...host.querySelectorAll<HTMLInputElement>('.protection-editor input:not([type=checkbox])')]
          .map(el=>el.value),['78400','81000','50','82000','50']);
        assert.doesNotMatch(host.querySelector('.position-actions')!.textContent!,/Azalt/);
        return;
      }
      if (variant.endsWith('-edit')) {
        const editor=host.querySelector<HTMLDetailsElement>('.protection-editor')!;
        assert.ok(editor);
        const change=async(index:number,value:string)=>act(async()=>{
          const input=editor.querySelectorAll('input')[index];
          Object.getOwnPropertyDescriptor(dom.window.HTMLInputElement.prototype,'value')!.set!.call(input,value);
          input.dispatchEvent(new dom.window.Event('input',{bubbles:true}));
        });
        const submit=async()=>act(async()=>{
          editor.querySelector('form')!.dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));
        });
        if (variant==='remaining-edit') {
          assert.match(risk,/1 hedef tamamlandı · Kapanan 0,0003 · Kalan 0,0004/);
          assert.match(risk,/Kalan hedefler 82\.000,00 \(%100\)/);
          assert.doesNotMatch(host.querySelector('.position-actions')!.textContent!,/Azalt/);
          assert.deepEqual([...editor.querySelectorAll<HTMLInputElement>('input:not([type=checkbox])')].map(i=>i.value),
            ['80500','82000','100']);
          await change(1,'81200');
          await change(2,'50');
          await act(async()=>[...editor.querySelectorAll('button')].find(b=>b.textContent==='Hedef ekle')!.click());
          await change(3,'82500');
          await change(4,'50');
          await submit();
          assert.deepEqual(drafts,[{symbol:'BTCUSDT',basis:fixture.result.basis,draft:fixture.result.draft}]);
          await act(async()=>[...editor.querySelectorAll('button')].find(b=>b.textContent==='Hedef değişikliğini incele')!.click());
          const dialog=host.querySelector('dialog')!;
          assert.match(dialog.textContent!,/Kapanan 0,0003 · Kalan 0,0004/);
          assert.equal(dialog.textContent!.match(/Miktar 0.0002/g)?.length,2);
          assert.deepEqual(actions,['SNAPSHOT','ANALYZE_PROTECTION','PREVIEW_CONTROL']);
          return;
        }
        if (variant!=='protection-edit') {
          const click=async(label:string)=>act(async()=>[...editor.querySelectorAll('button')].find(b=>b.textContent===label)!.click());
          const entry=variant==='now-edit';
          if (entry) await click('Şimdi maliyete çek');
          else {
            await act(async()=>editor.querySelector<HTMLInputElement>('[type=checkbox]')!.click());
            await change(4,'80500');
            await change(5,'1');
            await change(6,'0,1');
            await submit();
          }
          assert.deepEqual(drafts,[{symbol:'BTCUSDT',basis:fixture.result.basis,draft:fixture.result.draft}]);
          await click(entry?'Maliyete çekmeyi incele':'Stop ayarlarını incele');
          const dialog=host.querySelector('dialog')!;
          assert.match(dialog.textContent!,entry?/Stop 78400 → 80000/:/mesafe %1, asgari adım %0,1/);
          assert.ok([...dialog.querySelectorAll('button')].find(b=>b.textContent==='Demo hesabında uygula')!.disabled);
          assert.deepEqual(actions,['SNAPSHOT','ANALYZE_PROTECTION','PREVIEW_CONTROL']);
          return;
        }
        await change(0,'79000');
        await change(1,'82000');
        await submit();
        assert.deepEqual(drafts,[{symbol:'BTCUSDT',basis:fixture.result.basis,draft:fixture.result.draft}]);
        assert.match(editor.textContent!,/Brüt sonuç -1,1200 → -0,7000 USDT/);
        assert.match(editor.textContent!,/Stopta brüt sonuç 0,42 USDT artıyor/);
        assert.doesNotMatch(editor.textContent!,/Stop değişikliğini incele/);
        await change(0,'78999');
        assert.equal(editor.querySelector('[role=status]'),null);
        await submit();
        assert.match(editor.textContent!,/eşleşmedi/);
        assert.deepEqual(actions,['SNAPSHOT','ANALYZE_PROTECTION','ANALYZE_PROTECTION']);
        assert.equal(host.querySelector('dialog'),null);
        await change(0,'79000');
        await change(1,'81600');
        await submit();
        const button=[...editor.querySelectorAll('button')].find(b=>b.textContent==='Stop değişikliğini incele')!;
        await act(async()=>button.click());
        const dialog=host.querySelector('dialog')!;
        assert.match(dialog.textContent!,/Stop 78400 → 79000/);
        assert.ok([...dialog.querySelectorAll('button')].find(b=>b.textContent==='Demo hesabında uygula')!.disabled);
        assert.deepEqual(actions.slice(3),['ANALYZE_PROTECTION','PREVIEW_CONTROL']);
        await act(async()=>[...dialog.querySelectorAll('button')].find(b=>b.textContent==='Vazgeç')!.click());
        await change(0,'78400');
        await change(1,'81000');
        await change(2,'50');
        await act(async()=>[...editor.querySelectorAll('button')].find(b=>b.textContent==='Hedef ekle')!.click());
        await change(3,'82000');
        await change(4,'50');
        await submit();
        assert.deepEqual(drafts[3],{symbol:'BTCUSDT',basis:fixture.target_only.basis,draft:fixture.target_only.draft});
        await act(async()=>[...editor.querySelectorAll('button')].find(b=>b.textContent==='Hedef değişikliğini incele')!.click());
        const targetDialog=host.querySelector('dialog')!;
        assert.match(targetDialog.textContent!,/1. hedef · 81000 · %50 · Miktar 0.0003/);
        assert.match(targetDialog.textContent!,/2. hedef · 82000 · %50 · Miktar 0.0004/);
        assert.ok([...targetDialog.querySelectorAll('button')].find(b=>b.textContent==='Demo hesabında uygula')!.disabled);
        assert.deepEqual(actions.slice(5),['ANALYZE_PROTECTION','PREVIEW_CONTROL']);
        return;
      }
      assert.equal(host.querySelector('.protection-editor'),null);
      if (variant === 'managed') {
        assert.deepEqual([...host.querySelectorAll('.position-actions button')].map(b=>b.textContent), ['Azalt','Kapat']);
        assert.equal(host.querySelector('.account-positions tbody td:nth-child(3)')?.textContent, '0.0007 BTC');
        assert.match(risk, /Nominal USDT—Başlangıç teminatı USDT—/);
        assert.match(risk, /Bot izliyor/);
        assert.match(risk, /Stop Loss78\.400,00 \(doğrulandı\)/);
        assert.match(risk, /Take Profit81\.600,00 \(doğrulandı\)/);
        assert.match(risk, /Plan · Stop 78\.400,00 · Hedef 81\.600,00/);
        return;
      }
      assert.match(risk, /Oturum doğrulanamadı/);
      assert.equal(host.querySelector('.position-actions'), null);
      assert.doesNotMatch(risk, /\(doğrulandı\)/);
      const [leg] = session.runtime_health!.close_status!;
      const [trailing] = leg.local_protections!.filter(row => row.type === 'TRAILING_STOP_MARKET');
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
