import type {DeepPartial,ChartOptions} from 'lightweight-charts';
/** Keep navigation deliberate rather than relying on changing engine defaults. */
export const navigationOptions:DeepPartial<ChartOptions>={
 handleScroll:{mouseWheel:true,pressedMouseMove:true,horzTouchDrag:true,vertTouchDrag:false},
 handleScale:{mouseWheel:true,pinch:true,axisPressedMouseMove:{time:true,price:true},axisDoubleClickReset:{time:true,price:true}},
 kineticScroll:{mouse:false,touch:true},
 timeScale:{minBarSpacing:2,maxBarSpacing:50,rightBarStaysOnScroll:false,shiftVisibleRangeOnNewBar:true,lockVisibleTimeRangeOnResize:true},
};
/** One physical gesture can contain many events with fluctuating minor deltas. */
export class WheelGestureAxis {
 private axis:'horizontal'|'vertical'|null=null;
 private last=-Infinity;
 private pinch=false;
 private totalX=0;
 private totalY=0;
 settle():'horizontal'|'vertical'|null{
  if(this.axis===null&&(this.totalX||this.totalY))this.axis=this.totalX>this.totalY?'horizontal':'vertical';
  return this.axis;
 }
 choose(dx:number,dy:number,pinch:boolean,now:number):'horizontal'|'vertical'|null{
  if(!Number.isFinite(dx)||!Number.isFinite(dy)||(!dx&&!dy))return null;
  if(now-this.last>200||pinch!==this.pinch){this.axis=null;this.totalX=0;this.totalY=0;}
  this.last=now;this.pinch=pinch;
  if(pinch)return this.axis='vertical';
  if(this.axis!==null)return this.axis;
  this.totalX+=Math.abs(dx);this.totalY+=Math.abs(dy);
  // Ignore tiny initial drift; settle ambiguous diagonals after a bounded distance.
  const major=Math.max(this.totalX,this.totalY),minor=Math.min(this.totalX,this.totalY);
  if(major<8||(major<24&&major<minor*1.25))return null;
  return this.axis=this.totalX>this.totalY?'horizontal':'vertical';
 }
}
/** Keep one axis until the gesture is idle; native engine owns zoom and locks. */
export function installDominantWheel(host:HTMLElement):()=>void{
 const surface=host.parentElement??host;
 const forwarded=new WeakSet<Event>();
 const gesture=new WheelGestureAxis();
 let pending:{event:WheelEvent;target:EventTarget;x:number;y:number}|null=null;
 let timer:ReturnType<typeof setTimeout>|undefined;
 const clear=()=>{if(timer!==undefined)clearTimeout(timer);timer=undefined;pending=null;};
 const flush=(axis:'horizontal'|'vertical'|null)=>{
  const batch=pending;clear();if(!batch||!axis)return;
  const {event,target}=batch;
  if(target instanceof Node&&!target.isConnected)return;
  const next=new WheelEvent('wheel',{bubbles:true,cancelable:true,composed:true,
   deltaX:axis==='horizontal'?batch.x:0,deltaY:axis==='vertical'?batch.y:0,deltaMode:0,
   clientX:event.clientX,clientY:event.clientY,screenX:event.screenX,screenY:event.screenY,
   ctrlKey:event.ctrlKey,shiftKey:event.shiftKey,altKey:event.altKey,metaKey:event.metaKey});
  forwarded.add(next);target.dispatchEvent(next);
 };
 const wheel=(event:WheelEvent)=>{
  if(forwarded.has(event)||!event.target)return;
  const inside=host.contains(event.target as Node);
  const unit=event.deltaMode===1?16:event.deltaMode===2?Math.max(1,host.clientHeight):1;
  const dx=event.deltaX*unit,dy=event.deltaY*unit;
  if(!Number.isFinite(dx)||!Number.isFinite(dy)||(!dx&&!dy))return;
  const target=inside?event.target:host.firstElementChild;
  if(!target)return;
  event.preventDefault();event.stopImmediatePropagation();
  if(pending&&pending.event.ctrlKey!==event.ctrlKey)flush(gesture.settle());
  const axis=gesture.choose(dx,dy,event.ctrlKey,performance.now());
  pending={event,target,x:(pending?.x??0)+dx,y:(pending?.y??0)+dy};
  if(axis)flush(axis);
  else if(timer===undefined)timer=setTimeout(()=>flush(gesture.settle()),40);
 };
 surface.addEventListener('wheel',wheel,{capture:true,passive:false});
 window.addEventListener('blur',clear);
 return()=>{clear();surface.removeEventListener('wheel',wheel,true);window.removeEventListener('blur',clear);};
}
