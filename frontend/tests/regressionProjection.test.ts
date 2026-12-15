import assert from 'node:assert/strict';
import {test} from 'node:test';
import {projectRegressionPath,type RegressionViewport} from '../src/drawings/channelFamilyRender';

const y = (price:number) => 500-100*Math.log(price);
const priceAt = (y:number) => Math.exp((500-y)/100);
const project = (p:{x:number;y:number}) => ({x:p.x*20,y:y(p.y)});
const view:RegressionViewport={logical:[3,17],prices:[60,350],tick:.01,priceAt};

test('raw-price regression is projected through the logarithmic axis before drawing',()=>{
  for(const [start,end] of [[100,300],[300,100],[200,200]]){
    const {visible,fill}=projectRegressionPath({a:{x:0,y:start},b:{x:20,y:end},role:'median',mode:'none'},project,view);
    assert.deepEqual(visible,fill);
    assert.equal(visible[0].x,60);
    assert.equal(visible.at(-1)!.x,340);
    assert.ok(visible.length<=514);
    for(let ix=60;ix<=340;ix++){
      const j=visible.findIndex(p=>p.x>=ix), a=visible[Math.max(0,j-1)], b=visible[j];
      const screen=a.x===b.x?a.y:a.y+(ix-a.x)*(b.y-a.y)/(b.x-a.x);
      const expected=start+(end-start)*ix/400;
      assert.ok(Math.abs(priceAt(screen)-expected)<=.005);
      assert.ok(Math.abs(y(expected)-screen)<=.5);
    }
  }
});

test('off-screen center and band extensions clip in price space without fabricating a screen edge',()=>{
  const {visible,fill}=projectRegressionPath({a:{x:5,y:50},b:{x:10,y:150},role:'lower',mode:'both'},project,view);
  assert.equal(fill[0].x,60);
  assert.ok(Math.abs(visible[0].x-110)<1e-10);
  assert.equal(visible.at(-1)!.x,340);
  assert.equal(fill[0].y,y(60));
  assert.equal(visible[0].y,y(60));
});

test('a bounded cubic preserves the fine-tick regression model across the viewport',()=>{
  const line={a:{x:0,y:100},b:{x:20,y:300},role:'median',mode:'none' as const};
  for(const tick of [0.0001,0.000001]){
    const {visibleCurves,fillCurves}=projectRegressionPath(line,project,{...view,logical:[0,20],tick},true);
    assert.deepEqual(visibleCurves,fillCurves);
    assert.ok(visibleCurves.length>0&&visibleCurves.length<512);
    for(const {a,b,c1,c2} of visibleCurves)for(let step=0;step<=24;step++){
      const t=step/24,s=1-t,x=a.x+(b.x-a.x)*t;
      const actual=s**3*a.y+3*s*s*t*c1+3*s*t*t*c2+t**3*b.y;
      const expected=100+x/2;
      assert.ok(Math.abs(priceAt(actual)-expected)<=tick/2);
      assert.ok(Math.abs(y(expected)-actual)<=.5);
    }
  }
});

test('log subdivisions remain bounded for a descending extension clipped near zero',()=>{
  const result=projectRegressionPath(
    {a:{x:0,y:1000},b:{x:20,y:-100},role:'lower',mode:'none'},project,
    {...view,logical:[0,20],prices:[.001,1000],tick:.0001},true,
  );
  assert.ok(result.visibleCurves.length>0&&result.visibleCurves.length<512);
  assert.ok(Math.abs(result.visible.at(-1)!.x-400*(1000-.001)/1100)<1e-9);
  assert.equal(result.fill.at(-1)!.x,400);
  for(const {a,b,c1,c2} of result.visibleCurves){
    const curve=(a.y+3*c1+3*c2+b.y)/8;
    assert.ok(Math.abs(priceAt(curve)-(1000-1100*(a.x+b.x)/800))<=.00005);
  }
});

test('parametric log segments retain wide projections at a fine tick',()=>{
  const tick=1e-8;
  for(const [start,end] of [[100,10000],[10000,100]]){
    const line={a:{x:0,y:start},b:{x:20,y:end},role:'median',mode:'none' as const};
    const {visibleCurves,fillCurves}=projectRegressionPath(
      line,project,{...view,logical:[0,20],prices:[100,10000],tick},'parametric',
    );
    assert.deepEqual(visibleCurves,fillCurves);
    assert.ok(visibleCurves.length>0&&visibleCurves.length<512);
    assert.equal(visibleCurves[0].a.x,0);
    assert.equal(visibleCurves.at(-1)!.b.x,400);
    for(const {a,b,x1,x2,c1,c2} of visibleCurves){
      assert.ok(x1!==undefined&&x2!==undefined&&a.x<=x1&&x1<=x2&&x2<=b.x);
      for(let step=0;step<=128;step++){
        const t=step/128,s=1-t;
        const x: number = s**3*a.x+3*s*s*t*x1+3*s*t*t*x2+t**3*b.x;
        const actual=s**3*a.y+3*s*s*t*c1+3*s*t*t*c2+t**3*b.y;
        const expected: number = start+(end-start)*x/400;
        assert.ok(Math.abs(priceAt(actual)-expected)<=tick/2);
        assert.ok(Math.abs(y(expected)-actual)<=.5);
      }
    }
  }
});
