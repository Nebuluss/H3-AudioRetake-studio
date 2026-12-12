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

test('only visible pictures reach the loader, tracker and stitcher agree on padding',()=>{
  for (const [start,end,duration,visible,frames] of [
    [1,2,10,24,39], [0,2,2,48,56], [0,56/24,10,56,56],
    [1.01,1.02,10,1,22], [2.501,3.375,3.375,21,22]
  ]) {
    const r=lipWindow(start,end,duration);
    const g=structuredClone(require('../web/lip_preset.json'));
    padLipVideo(g,r);
    assert.equal(g[80].inputs.frame_load_cap,visible);
    assert.equal(r.frames,frames);
    assert.deepEqual(g[90].inputs.base_images,g[81].inputs.images);
    assert.deepEqual(g[81].inputs.images,[frames===visible?'80':'padded',0]);
    if (visible===frames) assert.equal(g.tail,undefined);
    else {
      assert.equal(g.padded.inputs.length,frames);
      assert.ok(g.tail.inputs.amount>=frames-visible);
      assert.deepEqual(g.last.inputs.image,['80',0]);
    }
    // The render preset uses IDs 3 and 5 for model loaders.
    assert.equal(g.visible3,undefined);
    assert.equal(g.visible5,undefined);
  }
});

test('both tracking previews stop on the last editable frame',()=>{
  const g={80:{inputs:{}},81:{inputs:{images:['80',0]}},
    3:{class_type:'CreateVideo',inputs:{images:['81',0]}},
    5:{class_type:'CreateVideo',inputs:{images:['81',2]}}};
  padLipVideo(g,lipWindow(1,2,10));
  for (const [id,channel] of [[3,0],[5,2]]) {
    const trim=g[g[id].inputs.images[0]];
    assert.equal(trim.class_type,'ImageFromBatch');
    assert.deepEqual(trim.inputs,{image:['81',channel],batch_index:0,length:24});
  }
});

test('25 fps cuts on either side hold only the selected shot, without moving the audio clock',()=>{
  // At 25 fps the shot [1,24) spans 40–960 ms. FFmpeg at 24 fps maps
  // the previous shot to tick 0 and the next shot to tick 23.
  const r=lipWindow(.04,.96,4);
  const g={80:{inputs:{start_time:r.clipStart}},81:{inputs:{}}};
  padLipVideo(g,r);
  assert.equal(g[80].inputs.start_time,1/24);
  assert.equal(g[80].inputs.frame_load_cap,22);
  assert.deepEqual(g.first.inputs,{image:['80',0],batch_index:0,length:1});
  assert.deepEqual(g.head.inputs,{image1:['first',0],image2:['80',0]});
  assert.deepEqual(g.extend.inputs.image1,['head',0]);
  assert.equal(g.padded.inputs.length,r.frames);
  assert.equal(r.frames-r.pad,23);
  assert.equal(r.clipStart,0);
  const src=buffer(1,48000,48000);
  src.getChannelData(0)[24000]=1;
  assert.equal(guideWindow(src,r,0,buffer).getChannelData(0).indexOf(1),24000);
});

test('fractional EOF still has a decodable frame and a short decode can reach the grid',()=>{
  const r=lipWindow(.959,.96,.96);
  assert.equal(r.skip,22);
  assert.equal(r.frames-r.pad,1);
  assert.equal(lipWindow(0,.24,.24).pad,16); // 5.76 ticks, decoded as 6
  const g={80:{inputs:{}},81:{inputs:{}}};
  padLipVideo(g,lipWindow(0,22/24,22/24));
  assert.equal(g[80].inputs.frame_load_cap,22);
  assert.ok(g.tail.inputs.amount>=1);
  assert.equal(g.padded.inputs.length,22);
});

test('a shifted guide never borrows adjacent words or plays over H3 padding',()=>{
  for (const sr of [32000,44100,48000]) {
    const src=buffer(1,3*sr,sr);
    const data=src.getChannelData(0);
    const r=lipWindow(1.007,2,3);
    const first=Math.round(r.start*sr), stop=2*sr;
    data.fill(-1);
    data.fill(1,first,stop);
    data[Math.round(1.5*sr)]=.5;
    for (const ms of [-125,0,125]) {
      const guide=guideWindow(src,r,ms,buffer).getChannelData(0);
      assert.ok(!guide.includes(-1));
      assert.ok(guide.subarray(0,first-sr).every(v=>v===0));
      assert.ok(guide.subarray(stop-sr).every(v=>v===0));
      assert.equal(guide.indexOf(.5),Math.round(1.5*sr)-Math.round((r.clipStart-ms/1000)*sr));
      assert.ok(guide.length>sr);
    }
  }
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
