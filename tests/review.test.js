'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const vm=require('node:vm');
const {rankedRepairs,videoVariantGraph}=require('../web/compare.js');
const {scanMatches,cutInside,issue,reviewOffset}=require('../web/review.js');
const graph=JSON.parse(readFileSync(join(__dirname,'../web/lip_preset.json'),'utf8'));
const entry=(ms,distance,valid=true,confidence=5)=>({measure:{score:{valid,correction_ms:ms,distance,confidence}}});

test('ranking uses absolute correction then distance at zero, never confidence alone',()=>{
  const poor=entry(-320,15,true,9),a=entry(40,8),b=entry(-40,11),u=entry(null,4,false),missing={};
  const items=[u,poor,b,missing,a];
  assert.deepEqual(rankedRepairs(items),[a,b,poor,u,missing]);
  assert.equal(items[0],u);
  assert.equal(rankedRepairs([b,a,entry(0,20)])[0].measure.score.correction_ms,0);
});
test('variants vary only the noise seed and leave the graph reusable',()=>{
  const first=graph[13].inputs.noise_seed;
  for(let i=0;i<4;i++){
    const g=videoVariantGraph(graph,i);
    assert.equal(g[13].inputs.noise_seed,first+i);
    g[13].inputs.noise_seed=first;
    assert.deepEqual(g,graph);
    assert.notEqual(g[13].inputs,graph[13].inputs);
  }
  assert.throws(()=>videoVariantGraph(graph,4));
  assert.throws(()=>videoVariantGraph({},0));
});
test('waveform marks a rejected estimate, a protected note and a large offset',()=>{
  assert.equal(issue({flags:[],result:entry(-40,7).measure}),false);
  assert.equal(issue({flags:[],result:entry(80,7).measure}),true);
  assert.equal(issue({flags:[],result:entry(0,7,false).measure}),true);
  assert.equal(issue({flags:['sustained_voice']}),true);
  assert.equal(reviewOffset(entry(10,9,false).measure),null);
  assert.equal(reviewOffset(entry(0,9).measure),0);
});
test('millisecond rounding at a cut does not block the adjacent shots',()=>{
  assert.equal(cutInside([1.888889,4.6],1.889,4.6),undefined);
  assert.equal(cutInside([1.888889,4.6],1,5),1.888889);
  assert.equal(scanMatches({start:1.888889,end:4.6},1.889,4.6),true);
  assert.equal(scanMatches({start:1.888889,end:4.6},1.92,4.6),false);
});

function trial(profile='dialogue'){
  const elements={},window=new EventTarget();
  const $=id=>elements[id]??={value:id==='reviewCount'?'2':'',hidden:true,children:[],
    setAttribute(){},replaceChildren(){this.children=[];},append(x){this.children.push(x);},
    pause(){this.paused=true;},paused:true,playbackRate:1,currentTime:0,removeAttribute(){},load(){}};
  const ctx=vm.createContext({window,Event,module:{exports:{}},URL,structuredClone,Blob,document:{createElement:()=>({append(){},setAttribute(){}})},
    $,lip:{track:{},point:{x:50,y:45}},batch:{running:false},dialogue:{turns:[]},tracks:{stem:null},
    state:{sourceFile:{},sourceUrl:'blob:source'},video:{videoWidth:100,videoHeight:100},clamp:(v,a,b)=>Math.max(a,Math.min(v,b)),
    turnAtSelection:()=>null,reviewProfile:()=>profile,verifyLipInputs(){},lipMsg(){},correctionLabel:()=>'-120 ms',
    queueLipGraph:async g=>({filename:'take'+g[13].inputs.noise_seed}),videoFile:o=>o,fetchComfyFile:async()=>new Blob(['clip']),
    reviewRequest:async()=>({source:{},repairs:[entry(80,10).measure,entry(-40,9).measure]})});
  vm.runInContext(readFileSync(join(__dirname,'../web/compare.js'),'utf8')+'\nglobalThis.current=()=>comparison',ctx);
  ctx.job={range:{start:0,end:3,clipStart:0},keepSourceAudio:true,profile};
  return ctx;
}
test('multiple renders require a click, remeasurement never overwrites the chosen take',async()=>{
  const env=trial();
  await env.renderLipVariants(env.job,graph);
  const c=env.current();
  assert.equal(env.lip.repaired,undefined);
  assert.equal(c.items.length,2);
  assert.match(env.$('rankingNote').textContent,/Variant 2 first/);
  env.chooseRepair(c,c.items[0]);env.previewItem(c.items[1]);
  await env.measureRepairs(c);
  assert.equal(env.lip.repaired,c.items[0]);
  env.clearComparison();
  assert.throws(()=>env.chooseRepair(c,c.items[1]));
  URL.revokeObjectURL(env.lip.repaired.url);
});
test('animation does not call the scorer and the first preview can be chosen immediately',async()=>{
  const env=trial('animation');
  env.reviewRequest=()=>assert.fail();
  await env.renderLipVariants(env.job,graph);
  assert.match(env.$('rankingNote').textContent,/Animation/);
  assert.equal(env.$('useRepair').disabled,false);
  assert.equal(env.$('rankAgain').hidden,true);
  env.clearComparison();
});
test('changing the target while a render is pending drops the result and prevents further submissions',async()=>{
  const env=trial();
  let n=0;
  env.queueLipGraph=async()=>{n++;env.lip.track={};return {filename:'late'};};
  await assert.rejects(env.renderLipVariants(env.job,graph),/changed/);
  assert.equal(env.lip.repaired,undefined);
  assert.equal(n,1);
});
test('a later generation failure preserves the first preview for manual choice',async()=>{
  const env=trial();
  let n=0;
  env.queueLipGraph=async()=>{if(n++)throw Error('interrupted');return {filename:'ok'};};
  await env.renderLipVariants(env.job,graph);
  assert.equal(env.current().items.length,1);
  assert.equal(env.lip.repaired,undefined);
  assert.equal(env.$('useRepair').disabled,false);
  env.clearComparison();
});
