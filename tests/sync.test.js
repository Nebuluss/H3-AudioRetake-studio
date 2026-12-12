'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {lipWindow,padLipVideo,guideWindow,ovalAt,pinOval}=require('../web/sync.js');

function buffer(channels,n,sr) {
  const data=Array.from({length:channels},()=>new Float32Array(n));
  return {sampleRate:sr,numberOfChannels:channels,length:n,getChannelData:i=>data[i]};
}

test('the first selected picture stays at the requested time, even at EOF',()=>{
  const r=lipWindow(2.501,3.375,3.375);
  assert.deepEqual(r,{start:2.501,end:3.375,skip:60,clipStart:2.5,frames:22,pad:1});
  assert.equal(lipWindow(0,3.375,3.375).pad,9);
  assert.equal(lipWindow(0,56/24,10).frames,56);
  assert.throws(()=>lipWindow(0,8,10));
  assert.throws(()=>lipWindow(1,1,1));
  assert.throws(()=>lipWindow(0,5,3));
  assert.throws(()=>lipWindow(0,1,NaN));
  for (let n=1;n<=175;n++) {
    const window=lipWindow(0,n/24,n/24);
    assert.equal((window.frames-5)%17,0);
    assert.equal(window.frames-window.pad,n);
  }
});

test('the mask tracker and the stitcher see exactly the same padded batch',()=>{
  const g={81:{inputs:{images:['80',0]}},90:{inputs:{base_images:['80',0]}}};
  padLipVideo(g,lipWindow(0,2,8));
  assert.equal(g.tail,undefined);
  padLipVideo(g,lipWindow(0,2,2));
  assert.equal(g.padded.inputs.length,56);
  assert.deepEqual(g[81].inputs.images,['padded',0]);
  assert.deepEqual(g[90].inputs.base_images,g[81].inputs.images);
});

test('guide timing is signed, uses the clip clock and never mutates the source',()=>{
  for (const sr of [32000,44100,48000]) {
    const src=buffer(2,sr,sr);
    const pos=Math.round(.5*sr);
    src.getChannelData(1)[pos]=1;
    const r={clipStart:.25,frames:22};
    for (const ms of [-200,0,125,500]) {
      const guide=guideWindow(src,r,ms,buffer);
      assert.equal(guide.getChannelData(1).indexOf(1),pos-Math.round((.25-ms/1000)*sr));
      assert.ok(guide.getChannelData(0).every(v=>v===0));
    }
    assert.equal(src.getChannelData(1).indexOf(1),pos);
    assert.ok(guideWindow(src,{clipStart:.9,frames:22},-500,buffer).getChannelData(1).every(v=>v===0));
  }
});

test('drag direction, replacing a pin, interpolation and holding the ends',()=>{
  const a={x1:80,y1:90,x2:20,y2:30}, b={x1:40,y1:10,x2:120,y2:50};
  let pins=pinOval([],10,b);
  pins=pinOval(pins,2,a);
  pins=pinOval(pins,2,a);
  assert.deepEqual(pins.map(k=>k.frame),[2,10]);
  assert.deepEqual(ovalAt(pins,6),{x1:30,y1:20,x2:100,y2:70});
  assert.equal(ovalAt(pins,0).x1,20);
  assert.equal(ovalAt(pins,29).x2,120);
});
