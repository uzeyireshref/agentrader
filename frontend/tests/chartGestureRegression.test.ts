import {test} from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import type {IChartApi,ISeriesApi} from 'lightweight-charts';
import {installDominantWheel} from '../src/chart/chartNavigation';
import {installChartGestures} from '../src/chart/chartGestures';

const dom=new JSDOM('<div id="surface"><div id="host"><div id="canvas"></div></div></div>');
Object.assign(globalThis,{window:dom.window,Node:dom.window.Node,WheelEvent:dom.window.WheelEvent});
const host=dom.window.document.getElementById('host')!,canvas=host.firstElementChild!;
const delay=()=>new Promise(resolve=>setTimeout(resolve,60));

test('small isolated wheels are forwarded once; lines are normalized and disposal drops pending events',async()=>{
 const received:WheelEvent[]=[];
 const receive=(e:Event)=>received.push(e as WheelEvent);canvas.addEventListener('wheel',receive);
 const remove=installDominantWheel(host);
 const wheel=(dy:number,mode=0)=>canvas.dispatchEvent(new dom.window.WheelEvent('wheel',{bubbles:true,cancelable:true,deltaY:dy,deltaMode:mode}));
 try{
  wheel(3);assert.equal(received.length,0);await delay();assert.equal(received.length,1);assert.equal(received[0].deltaY,3);
  await new Promise(resolve=>setTimeout(resolve,210));wheel(1,1);assert.equal(received.at(-1)!.deltaY,16);assert.equal(received.at(-1)!.deltaMode,0);
 }finally{remove();canvas.removeEventListener('wheel',receive);}
 const cleanup=installDominantWheel(host);canvas.addEventListener('wheel',receive);wheel(2);cleanup();const before=received.length;await delay();assert.equal(received.length,before);canvas.removeEventListener('wheel',receive);
});

test('direction detection replays the accumulated dominant movement instead of discarding the beginning',()=>{
 const received:WheelEvent[]=[];const receive=(e:Event)=>received.push(e as WheelEvent);
 canvas.addEventListener('wheel',receive);const remove=installDominantWheel(host);
 try{for(const [x,y] of [[1,0],[0,3],[1,6]])canvas.dispatchEvent(new dom.window.WheelEvent('wheel',{bubbles:true,cancelable:true,deltaX:x,deltaY:y}));
 assert.equal(received.length,1);assert.equal(received[0].deltaX,0);assert.equal(received[0].deltaY,9);
 }finally{remove();canvas.removeEventListener('wheel',receive);}
});

test('horizontal drag keeps automatic price scaling despite minor vertical drift',()=>{
 let automatic=true;
 const chart={paneSize:()=>({width:800,height:500}),options:()=>({handleScale:true})} as unknown as IChartApi;
 const series={priceScale:()=>({applyOptions:(v:{autoScale:boolean})=>automatic=v.autoScale})} as unknown as ISeriesApi<'Candlestick'>;
 const remove=installChartGestures(host,chart,series,()=>true);
 const pointer=(type:string,x:number,y:number)=>{const e=new dom.window.MouseEvent(type,{bubbles:true,button:0,buttons:type==='pointerup'?0:1,clientX:x,clientY:y});Object.defineProperties(e,{pointerId:{value:1},isPrimary:{value:true}});canvas.dispatchEvent(e);};
 try{pointer('pointerdown',100,100);pointer('pointermove',160,105);pointer('pointermove',220,115);assert.equal(automatic,true);pointer('pointerup',220,115);
 pointer('pointerdown',100,100);pointer('pointermove',101,120);assert.equal(automatic,false);pointer('pointerup',101,120);
 }finally{remove();}
});
