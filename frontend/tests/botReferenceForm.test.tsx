import {test} from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {act} from 'react';
import {createRoot} from 'react-dom/client';
import BotPlanForm from '../src/trading/BotPlanForm';
import {previewBotDraft, type BotDraft} from '../src/trading/orderDraft';

test('reference copy aligns a limit price only on explicit click and never previews or executes',async()=>{
 const dom=new JSDOM('<html><body><div id="test"></div></body></html>');
 Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true});
 const host=document.querySelector('#test')!;const root=createRoot(host);
 let changed:BotDraft|null=null,previews=0;
 const props={draft:previewBotDraft,onDraft:(d:BotDraft)=>{changed=d;},onPreview:()=>{previews++;},marketPrice:'60470.73876812'};
 await act(async()=>root.render(<BotPlanForm {...props} priceTick="0.10"/>));
 assert.equal(changed,null);
 const button=Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Referans fiyatına aktar')!;
 await act(async()=>button.click());
 assert.equal((changed as BotDraft|null)?.entry,'60470.7');assert.equal(previews,0);
 for(const [sizing,label] of [['NOTIONAL','Nominal bütçe'],['MARGIN','Teminat bütçesi'],['MAX_LOSS','Azami kayıp bütçesi']] as const){
  await act(async()=>root.render(<BotPlanForm {...props} draft={{...previewBotDraft,sizing}} priceTick="0.10"/>));
  assert.match(host.querySelector('input[name="amount"]')!.closest('label')!.textContent!,new RegExp(label));
 }
 await act(async()=>root.render(<BotPlanForm {...props}/>));
 assert.equal((Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Referans fiyatına aktar') as HTMLButtonElement).disabled,true);
 await act(async()=>root.unmount());dom.window.close();
});
