import {test} from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {act} from 'react';
import BotPlanForm from '../src/trading/BotPlanForm';
import {createLiveBotDraft, previewBotDraft} from '../src/trading/orderDraft';
test('quantity previews use nominal USDT and balance shortcuts only change a fresh draft',async t=>{
 const dom=new JSDOM('<div id="root"></div>');
 Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true});
 const {createRoot}=await import('react-dom/client');
 const host=document.getElementById('root')!,root=createRoot(host);
 const drafts:typeof previewBotDraft[]=[],previews:typeof previewBotDraft[]=[];
 const draft={...previewBotDraft,sizing:'QUANTITY' as const,amount:'0.001'};
 const render=(expires:number)=>root.render(<BotPlanForm draft={draft} balance="830.20" balanceExpiresAt={expires}
  onDraft={d=>drafts.push(d)} onPreview={(_,d)=>previews.push(d)}/>);
 const share=()=>[...host.querySelectorAll('button')].find(b=>b.textContent==='%25')!;
 try{
  t.mock.timers.enable({apis:['Date'],now:1000});
  await act(async()=>render(2000));
  assert.equal(host.querySelector('[name="targets.0.price"]'),null);
  assert.ok(host.querySelector('[name="execution.driftBps"]')!.closest('details'));
  await act(async()=>host.querySelector<HTMLButtonElement>('button[type=submit]')!.click());
  assert.deepEqual(previews.map(d=>[d.sizing,d.amount]),[['NOTIONAL','90']]);
  await act(async()=>share().click());
  assert.deepEqual(drafts.map(d=>[d.sizing,d.amount]),[['MARGIN','207.55']]);
  t.mock.timers.tick(1001);
  await act(async()=>share().click());
  assert.equal(drafts.length,1);
  await act(async()=>render(2000));
  assert.ok(share().disabled);
  assert.equal(previews.length,1);
 }finally{await act(async()=>root.unmount());dom.window.close();}
});
test('invalid preview and save focus the first field and never submit; corrected form can preview',async()=>{
 const dom=new JSDOM('<html><body><div id="root"></div></body></html>');
 Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,HTMLDetailsElement:dom.window.HTMLDetailsElement,IS_REACT_ACT_ENVIRONMENT:true,requestAnimationFrame:(fn:()=>void)=>setTimeout(fn,0)});
 const {createRoot}=await import('react-dom/client');const host=document.getElementById('root')!,root=createRoot(host);let submitted=0;
 const render=(draft:typeof previewBotDraft)=>root.render(<BotPlanForm draft={draft} onDraft={()=>{}} onPreview={()=>submitted++}/>);
 try{
  await act(async()=>render(createLiveBotDraft()));
  await act(async()=>{host.querySelector('form')!.dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await new Promise(r=>setTimeout(r,15));});
  assert.equal(submitted,0);assert.equal(host.querySelectorAll('[aria-invalid=true]').length,4);
  assert.equal(document.activeElement?.getAttribute('name'),'entry');
  await act(async()=>{[...host.querySelectorAll('button')].find(b=>b.textContent==='Plan taslağını kaydet')!.click();await new Promise(r=>setTimeout(r,15));});
  assert.equal(submitted,0);
  await act(async()=>render(previewBotDraft));
  assert.equal(host.querySelectorAll('[aria-invalid=true]').length,0);
  await act(async()=>host.querySelector('form')!.dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true})));
  assert.equal(submitted,1);
 }finally{await act(async()=>root.unmount());dom.window.close();}
});


test('invalid advanced fields open their disclosure and receive focus before any request',async()=>{
 const dom=new JSDOM('<html><body><div id="root"></div></body></html>');
 Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,HTMLDetailsElement:dom.window.HTMLDetailsElement,IS_REACT_ACT_ENVIRONMENT:true,requestAnimationFrame:(fn:()=>void)=>setTimeout(fn,0)});
 const {createRoot}=await import('react-dom/client');const host=document.getElementById('root')!,root=createRoot(host);let submitted=0;
 const draft={...previewBotDraft,execution:{leverage:'3',margin:'CROSSED' as const,positionMode:'one-way' as const,condition:'IMMEDIATE' as const,trigger:'',driftBps:'200'}};
 try{
  await act(async()=>root.render(<BotPlanForm draft={draft} priceTick="0.10" onDraft={()=>{}} onPreview={()=>submitted++}/>));
  await act(async()=>{host.querySelector('form')!.dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await new Promise(r=>setTimeout(r,15));});
  assert.equal(submitted,0);assert.equal(document.activeElement?.getAttribute('name'),'execution.driftBps');
  assert.equal((document.activeElement!.closest('details') as HTMLDetailsElement).open,true);
 }finally{await act(async()=>root.unmount());dom.window.close();}
});


test('Market uses the latest mark without changing an explicitly entered reference',async()=>{
 const dom=new JSDOM('<html><body><div id="root"></div></body></html>');
 Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,HTMLDetailsElement:dom.window.HTMLDetailsElement,IS_REACT_ACT_ENVIRONMENT:true,requestAnimationFrame:(fn:()=>void)=>setTimeout(fn,0)});
 const {createRoot}=await import('react-dom/client');
 const host=document.getElementById('root')!,root=createRoot(host);
 const submitted:string[]=[];
 const draft={...previewBotDraft,orderType:'MARKET' as const,entry:'',stop:'invalid',target:'invalid',stopEnabled:false,targetEnabled:false};
 const render=(entry:string, marketPrice:string,markExpiresAt?:number)=>root.render(<BotPlanForm draft={{...draft,entry}} marketPrice={marketPrice} markExpiresAt={markExpiresAt}
   onDraft={()=>assert.fail('market updates must not edit the draft')} onPreview={(_, effective)=>submitted.push(effective.entry)}/>);
 const submit=()=>host.querySelector('form')!.dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));
 try{
  await act(async()=>render('','90050.01'));
  assert.equal(host.querySelector('input[name=stop]'),null);
  assert.equal(host.querySelector('input[name=target]'),null);
  assert.match(host.textContent!,/Stop Loss kapalı · Take Profit kapalı/);
  assert.match(host.textContent!,/Otomatik teminat ekleme kapalı olmalıdır/);
  await act(async()=>submit());
  await act(async()=>render('',''));
  await act(async()=>submit());
  assert.equal(host.querySelector<HTMLButtonElement>('button[type=submit]')!.disabled,true);
  assert.equal(host.querySelector('[data-validation-summary]'),null);
  assert.match(host.textContent!,/güncel Mark fiyatı bekleniyor/);
  await act(async()=>render('','90051.01',Date.now()-1));
  await act(async()=>submit());
  assert.equal(host.querySelector<HTMLButtonElement>('button[type=submit]')!.disabled,true);
  await act(async()=>render('','90051.01'));
  assert.equal(host.querySelector<HTMLButtonElement>('button[type=submit]')!.disabled,false);
  await act(async()=>render('90020.02','90150.03'));
  await act(async()=>submit());
  assert.deepEqual(submitted,['90050.01','90020.02']);
 }finally{await act(async()=>root.unmount());dom.window.close();}
});
