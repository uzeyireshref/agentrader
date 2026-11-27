export type DragPoint={pointerId:number;clientX:number;clientY:number};

/** Keep the newest pointer sample; always flush the release synchronously. */
export class PointerFrame {
 private point:DragPoint|null=null;
 private frame:number|null=null;
 constructor(private run:(point:DragPoint)=>void,
  private request:(callback:FrameRequestCallback)=>number=callback=>requestAnimationFrame(callback),
  private cancelRequest:(id:number)=>void=id=>cancelAnimationFrame(id)){}
 push(point:DragPoint){
  this.point=point;
  if(this.frame===null)this.frame=this.request(()=>{this.frame=null;const next=this.point;this.point=null;if(next)this.run(next);});
 }
 flush(point:DragPoint){this.cancel();this.run(point);}
 cancel(){if(this.frame!==null)this.cancelRequest(this.frame);this.frame=null;this.point=null;}
}
