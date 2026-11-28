import type {Geometry} from './drawings';
import {clipFamilyLine,familyDefaults,type FamilyModel} from './channelFamily';
type Point={x:number;y:number};
type Curve={a:Point;b:Point;c1:number;c2:number;x1?:number;x2?:number};
type Project=(p:Point)=>Point|null;
export type RegressionViewport={logical:[number,number];prices:[number,number];tick:number;priceAt:(y:number)=>number|null};
const ns='http://www.w3.org/2000/svg';

function bezier(a:number,c1:number,c2:number,b:number,t:number){
 const s=1-t;
 return s*s*s*a+3*s*s*t*c1+3*s*t*t*c2+t*t*t*b;
}

// With u in [-1,1], the log-price parameter is
// h*u + B*h^2*(u^2-1) + C*h^3*(u^3-u). These coefficients
// cancel degrees 4 and 5 in the exponential through order h^5.
const B=-0.12273108466863161;
const C=-(B*B+B)/2-1/24;
function parametricCurve(a:Point,b:Point,mid:Point,p0:number,p1:number){
 const dy=b.y-a.y,dx=b.x-a.x,dp=p1-p0;
 if(dy===0||dp===0||dx<=0)return null;
 const offset=(mid.y-a.y)/dy-.5;
 let h=4*offset;
 if(!Number.isFinite(h)||Math.abs(h)>.4)return null;
 // Invert the midpoint of the shifted log used by the native axis, without
 // importing or assuming its shift. log(cosh(h)) is stable near zero.
 for(let i=0;i<2&&Math.abs(h)>1e-6;i++){
  const logCosh=Math.log1p(2*Math.sinh(h/2)**2);
  h-= (logCosh/(2*h)-offset)*2*h*h/(h*Math.tanh(h)-logCosh);
 }
 if(h===0)return null;
 const y1=(1-2*B*h+2*C*h*h)/3,y2=1-(1+2*B*h+2*C*h*h)/3;
 const span=Math.expm1(2*h);
 const relativePrice=(t:number)=>Math.expm1(2*h*bezier(0,y1,y2,1,t))/span;
 // Solve the two Bernstein equations in normalized x to avoid cancellation
 // from a large off-screen x origin.
 const l=relativePrice(.25)-1/64,r=relativePrice(.75)-27/64;
 const u1=(3*l-r)*8/9,u2=(3*r-l)*8/9;
 const curve={a,b,c1:a.y+dy*y1,c2:a.y+dy*y2,x1:a.x+dx*u1,x2:a.x+dx*u2};
 const error=(t:number)=>Math.abs(dp*(bezier(0,u1,u2,1,t)-relativePrice(t)));
 return 0<=u1&&u1<=u2&&u2<=1?{curve,error}:null;
}

/** Project the price-space line on the native log axis within the visible domain. */
export function projectRegressionPath(line:FamilyModel['lines'][number],project:Project,view:RegressionViewport,cubic:boolean|'parametric'=false){
 const {a,b,mode}=line,[from,to]=view.logical,[minimum,maximum]=view.prices;
 const lo=Math.max(from,mode==='left'||mode==='both'?-Infinity:a.x);
 const hi=Math.min(to,mode==='right'||mode==='both'?Infinity:b.x);
 const visible:Point[]=[], fill:Point[]=[];
 const visibleCurves:Curve[]=[],fillCurves:Curve[]=[];
 if(!(lo<hi)||!(a.x<b.x))return {visible,fill,visibleCurves,fillCurves};
 const slope=(b.y-a.y)/(b.x-a.x),price=(x:number)=>a.y+(x-a.x)*slope;
 const cuts=[lo,hi];
 if(slope!==0)for(const p of [minimum,maximum]){
  const x=a.x+(p-a.y)/slope;if(x>lo&&x<hi)cuts.push(x);
 }
 cuts.sort((x,y)=>x-y);
 const at=(x:number)=>{
  const point=project({x,y:Math.max(minimum,Math.min(maximum,price(x)))});
  if(!point||!Number.isFinite(point.x)||!Number.isFinite(point.y))throw Error('REGRESSION_PROJECTION_UNAVAILABLE');
  return point;
 };
 let splits=0;
 function sample(x0:number,p0:Point,x1:number,p1:Point,points:Point[],segments:Curve[],depth:number){
  const leftPrice=Math.max(minimum,Math.min(maximum,price(x0)));
  const rightPrice=Math.max(minimum,Math.min(maximum,price(x1)));
  const probes=(cubic?[.125,.25,.375,.5,.625,.75,.875]:[.25,.5,.75]).map(k=>at(x0+(x1-x0)*k));
  const t=(p:Point)=>p1.x===p0.x?.5:(p.x-p0.x)/(p1.x-p0.x);
  const basis=(s:number)=>[3*s*(1-s)**2,3*s*s*(1-s)];
  const base=(s:number)=>(1-s)**3*p0.y+s**3*p1.y;
  let controls:[number,number]|undefined;
  if(cubic===true){
   const left=t(probes[1]),right=t(probes[5]);
   const [a1,a2]=basis(left),[b1,b2]=basis(right),det=a1*b2-a2*b1;
   if(det!==0){
    const l=probes[1].y-base(left),r=probes[5].y-base(right);
    controls=[(l*b2-a2*r)/det,(a1*r-l*b1)/det];
   }
  }
  const parametric=cubic==='parametric'&&parametricCurve(p0,p1,probes[3],leftPrice,rightPrice);
  const fits=parametric?[.0625,.125,.1875,.25,.375,.5,.625,.75,.8125,.875,.9375].every(k=>{
   const {curve,error}=parametric;
   const x=bezier(p0.x,curve.x1,curve.x2,p1.x,k);
   const y=bezier(p0.y,curve.c1,curve.c2,p1.y,k);
   const logical=x0+(x1-x0)*(x-p0.x)/(p1.x-p0.x);
   const actual=at(logical),actualPrice=price(logical),implied=view.priceAt(y);
   return error(k)<=Math.max(view.tick/16,Math.abs(actualPrice)*Number.EPSILON/2)&&
    implied!==null&&Math.abs(actual.y-y)<=.25&&
    Math.abs(implied-actualPrice)<=Math.max(view.tick/4,Math.abs(actualPrice)*Number.EPSILON*8);
  }):probes.every(p=>{
   const ratio=t(p),[w1,w2]=basis(ratio);
   const y=controls?base(ratio)+w1*controls[0]+w2*controls[1]:p0.y+ratio*(p1.y-p0.y);
   const actual=view.priceAt(p.y), implied=view.priceAt(y);
   return actual!==null&&implied!==null&&Math.abs(p.y-y)<=.25&&
    Math.abs(implied-actual)<=Math.max(view.tick/4,Math.abs(actual)*Number.EPSILON*8);
  });
  if(fits){
   points.push(p1);
   if(cubic)segments.push(parametric?parametric.curve:{a:p0,b:p1,c1:controls?.[0]??(2*p0.y+p1.y)/3,c2:controls?.[1]??(p0.y+2*p1.y)/3});
   return;
  }
  if(depth===12||++splits===512)throw Error('REGRESSION_PROJECTION_LIMIT');
  const half=x0+(x1-x0)/2;
  // The log curvature is concentrated near the smaller price. In the
  // cubic pass, split at the geometric mean so each half spans a similar
  // price ratio, even where an extension clips close to zero.
  const split=cubic&&slope!==0
   ? x0+(Math.sqrt(Math.max(minimum,price(x0)))*Math.sqrt(Math.max(minimum,price(x1)))-price(x0))/slope
   : half;
  const mid=split>x0&&split<x1?split:half;
  const center=mid===half?probes[probes.length>>1]:at(mid);
  sample(x0,p0,mid,center,points,segments,depth+1);sample(mid,center,x1,p1,points,segments,depth+1);
 }
 for(let i=1;i<cuts.length;i++){
  const x0=cuts[i-1],x1=cuts[i],midPrice=price(x0+(x1-x0)/2),points=[at(x0)];
  if(midPrice>=minimum&&midPrice<=maximum){
   const segments:Curve[]=[];
   sample(x0,points[0],x1,at(x1),points,segments,0);
   visibleCurves.push(...segments);fillCurves.push(...segments);
   visible.push(...(visible.length?points.slice(1):points));
  }else{
   const b=at(x1),a=points[0];points.push(b);
   if(cubic)fillCurves.push({a,b,c1:a.y,c2:b.y});
  }
  fill.push(...(fill.length?points.slice(1):points));
 }
 return {visible,fill,visibleCurves,fillCurves};
}

function curveCommands(segments:Curve[],reverse=false){
 return (reverse?segments.slice().reverse():segments).map(s=>{
  const [a,b,y1,y2]=reverse?[s.b,s.a,s.c2,s.c1]:[s.a,s.b,s.c1,s.c2],dx=(b.x-a.x)/3;
  const x1=reverse?s.x2:s.x1,x2=reverse?s.x1:s.x2;
  return ` C${x1??a.x+dx},${y1} ${x2??b.x-dx},${y2} ${b.x},${b.y}`;
 }).join('');
}
export function renderFamilyUnavailable(node:SVGGElement,label:string,state:string,reason:string,message:string){
 const content=node.querySelector('.family-shapes');if(!content)return;
 node.setAttribute('data-family-state',state);node.setAttribute('data-family-reason',reason);
 const width=Math.max(120,(node.ownerSVGElement?.clientWidth??800)-24),background=document.createElementNS(ns,'rect');background.setAttribute('x','8');background.setAttribute('y','140');background.setAttribute('width',String(width));background.setAttribute('height','28');background.setAttribute('rx','4');background.setAttribute('fill','var(--panel, #151c27)');
 const text=document.createElementNS(ns,'text');text.setAttribute('class','shape-label family-unavailable');text.setAttribute('x','16');text.setAttribute('y','158');text.setAttribute('role','status');text.textContent=label+': '+message;content.replaceChildren(background,text);
}
/** Only this empty SVG subgroup is imperative; React owns selection and events. */
export function renderFamily(node:SVGGElement,handles:SVGGElement|null,g:Geometry,model:FamilyModel,project:Project,width:number,height:number,regression?:RegressionViewport){
 node.setAttribute('data-family-state','READY');node.removeAttribute('data-family-reason');
 const content=node.querySelector('.family-shapes');if(!content)return;
 const options=g.options??familyDefaults(g.kind),nodes:SVGElement[]=[];
 const element=(tag:string,attrs:Record<string,string|number>)=>{const e=document.createElementNS(ns,tag);for(const [k,v]of Object.entries(attrs))e.setAttribute(k,String(v));return e as SVGElement;};
 let curves=null,cubic=false;
 if(regression){
  try{curves=model.lines.map(line=>projectRegressionPath(line,project,regression));}
  catch(error){
   if(!(error instanceof Error)||error.message!=='REGRESSION_PROJECTION_LIMIT')throw error;
   cubic=true;
   curves=model.lines.map(line=>projectRegressionPath(line,project,regression,'parametric'));
  }
 }
 const edges=curves?[]:model.lines.map(l=>{const a=project(l.a),b=project(l.b);return a&&b?clipFamilyLine(a,b,width,height,l.mode):null;});
 const pointsText=(points:Point[])=>points.map(p=>p.x+','+p.y).join(' ');
 if(options.background&&curves){
  const upper=curves[model.lines.findIndex(l=>l.role==='upper')];
  const lower=curves[model.lines.findIndex(l=>l.role==='lower')];
  const attrs={class:'channel-fill family-fill',style:'fill-opacity:'+options.fill_opacity};
  if(cubic&&upper.fillCurves.length&&lower.fillCurves.length){
   const a=upper.fill[0],b=lower.fill.at(-1)!;
   nodes.push(element('path',{...attrs,d:`M${a.x},${a.y}${curveCommands(upper.fillCurves)} L${b.x},${b.y}${curveCommands(lower.fillCurves,true)} Z`}));
  }else if(upper.fill.length&&lower.fill.length){
   nodes.push(element('polygon',{...attrs,points:pointsText([...upper.fill,...lower.fill.slice().reverse()])}));
  }
 }else if(options.background&&model.fill){
  const p=model.fill.map(project);if(p.every(Boolean)){
   const span=Math.max(width,height,...p.flatMap(q=>[Math.abs(q!.x),Math.abs(q!.y)]))*4+1;
   const reach=(a:Point,b:Point)=>{const dx=b.x-a.x,dy=b.y-a.y,k=span/Math.max(1,Math.hypot(dx,dy)),point=(t:number)=>({x:a.x+dx*t,y:a.y+dy*t});return [point(options.extend==='left'||options.extend==='both'?-k:0),point(options.extend==='right'||options.extend==='both'?k:1)];};
   const left=reach(p[0]!,p[1]!),right=reach(p[3]!,p[2]!);
   // The SVG viewport clips the polygon, retaining corners between two borders.
   nodes.push(element('polygon',{class:'channel-fill family-fill',points:[left[0],left[1],right[1],right[0]].map(p=>p.x+','+p.y).join(' '),'fill-opacity':options.fill_opacity,style:'fill-opacity:'+options.fill_opacity}));
  }
 }
 for(const [i,line]of model.lines.entries()){
  const path=curves?.[i].visible,edge=edges[i];
  if(path ? path.length<2 : !edge)continue;
  const attrs:Record<string,string|number>=path?(cubic?{d:`M${path[0].x},${path[0].y}${curveCommands(curves![i].visibleCurves)}`,fill:'none'}:{points:pointsText(path),fill:'none'}):{x1:edge![0].x,y1:edge![0].y,x2:edge![1].x,y2:edge![1].y};
  const custom=options.line_styles?.[line.role];
  const customAttrs:Record<string,string|number>=custom?{style:`stroke:${custom.color};stroke-width:${custom.width};stroke-dasharray:${custom.style==='dashed'?'8 5':custom.style==='dotted'?'2 4':'none'}`}:{ };
  const tag=path?(cubic?'path':'polyline'):'line';
  nodes.push(element(tag,{...attrs,...customAttrs,class:'shape-line shape-trend family-line'+(line.role==='median'?' channel-middle':''),'data-family-role':line.role}));
  nodes.push(element(tag,{...attrs,class:'hit-line','data-family-hit':line.role}));
 }
 const points=model.handles.map(project);
 if(handles)for(const [i,p]of points.entries()){const handle=handles.querySelector('[data-anchor="'+i+'"]') as SVGElement|null;if(handle){handle.style.display=p?'':'none';if(p){handle.setAttribute('cx',String(p.x));handle.setAttribute('cy',String(p.y));}}}
 if(options.prices)for(const [i,p]of points.entries()){if(!p||p.y<0||p.y>height)continue;const label=element('text',{class:'shape-label family-price',x:Math.max(6,Math.min(width-75,p.x+8)),y:Math.max(13,Math.min(height-4,p.y-8))});label.textContent=new Intl.NumberFormat('tr-TR',{maximumFractionDigits:8}).format(model.handles[i].y);nodes.push(label);}
 const text=[g.label,g.text??'',options.pearson&&model.pearson!==undefined?'R: '+model.pearson.toFixed(4):''].filter(Boolean).join('\n');
 const origin=points.find(Boolean);if(origin&&text){const label=element('text',{class:'shape-label family-title',x:Math.max(8,Math.min(width-200,origin.x+8)),y:Math.max(15,Math.min(height-20,origin.y-10))});for(const [i,line]of text.split('\n').entries()){const span=element('tspan',{x:label.getAttribute('x')!,dy:i?15:0});span.textContent=line;label.append(span);}nodes.push(label);}
 content.replaceChildren(...nodes);
}
