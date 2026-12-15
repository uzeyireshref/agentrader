import {test} from 'node:test';
import assert from 'node:assert/strict';
import {PointerFrame,type DragPoint} from '../src/drawings/pointerFrame';
import {DrawingPreview} from '../src/drawings/drawingPreview';

test('pointer bursts compute only the latest sample, release flushes once, cancellation drops pending work',()=>{
 let id=0;const frames=new Map<number,FrameRequestCallback>(),points:DragPoint[]=[];
 const queue=new PointerFrame(p=>points.push(p),callback=>{frames.set(++id,callback);return id;},id=>{frames.delete(id);});
 const point=(x:number)=>({pointerId:1,clientX:x,clientY:10});
 for(let x=0;x<100;x++)queue.push(point(x));
 assert.equal(frames.size,1);assert.equal(points.length,0);
 const frame=[...frames.values()][0];frames.clear();frame(0);assert.deepEqual(points,[point(99)]);
 queue.push(point(100));queue.flush(point(120));assert.equal(frames.size,0);assert.deepEqual(points,[point(99),point(120)]);
 queue.push(point(200));queue.cancel();assert.equal(frames.size,0);assert.equal(points.length,2);
});

test('preview subscriptions are local and are released by the overlay',()=>{
 const preview=new DrawingPreview();let notifications=0;
 const unsubscribe=preview.subscribe(()=>notifications++);
 preview.set(null);assert.equal(notifications,0);
 const geometry={kind:'horizontal',anchors:[{time:1000,price:'100'}]} as import('../src/drawings/model').Geometry;
 preview.set(geometry);assert.equal(preview.current,geometry);assert.equal(notifications,1);
 unsubscribe();preview.set(null);assert.equal(notifications,1);
});
