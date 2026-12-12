'use strict';
// H3 needs complete temporal blocks even at the last frame of the file.
// Source coordinates and the visible edit interval never include this padding.
function lipWindow(start, end, duration) {
  if (![start, end, duration].every(Number.isFinite) || start < 0 || end <= start ||
      start >= duration || end > duration + .05) throw Error('Select a passage within the picture.');
  const skip = Math.floor(start * 24);
  const needed = Math.ceil(end * 24 - 1e-6) - skip;
  const frames = 5 + 17 * Math.max(1, Math.ceil((needed - 5) / 17));
  if (frames > 175) throw Error('Select up to about 7 seconds for a lip repair.');
  const available = Math.max(1, Math.floor(duration * 24) - skip);
  return {start, end, skip, frames, clipStart: skip/24, pad: Math.max(0, frames - available)};
}

function padLipVideo(graph, range) {
  if (!range.pad) return;
  // VHS can return one frame more or less at fractional frame rates.
  // Take the last decoded frame, extend, then trim to the exact grid.
  graph.last = {class_type:'ImageFromBatch', inputs:{image:['80',0], batch_index:4095, length:1}};
  graph.tail = {class_type:'RepeatImageBatch', inputs:{image:['last',0], amount:range.pad+3}};
  graph.extend = {class_type:'ImageBatch', inputs:{image1:['80',0], image2:['tail',0]}};
  graph.padded = {class_type:'ImageFromBatch', inputs:{image:['extend',0], batch_index:0, length:range.frames}};
  graph['81'].inputs.images = ['padded',0];
  if (graph['90']) graph['90'].inputs.base_images = ['padded',0];
}

function sourceMode() { return $('repairMode').value === 'source'; }
function sourceSettings() {
  const ms = $('mouthOffset').valueAsNumber;
  const voices = $('sourceGuide').value === 'voices';
  if (!Number.isInteger(ms) || Math.abs(ms) > 500) throw Error('Choose a mouth offset in whole milliseconds from −500 to +500.');
  if (voices && !tracksOn()) throw Error('Split into voices and sound first, or choose Original soundtrack.');
  return {ms, voices};
}

// For an event at source time t, +ms places it at t + ms in the H3 guide.
// Copy real surrounding samples where available. Never shift the exported master.
function guideWindow(buffer, range, ms, createBuffer) {
  const sr = buffer.sampleRate;
  const from = Math.round((range.clipStart - ms/1000) * sr);
  const length = Math.ceil((range.frames/24 + .1) * sr);
  const out = createBuffer(Math.min(2, buffer.numberOfChannels), length, sr);
  const first = Math.max(0, from), end = Math.min(buffer.length, from + length);
  if (end > first) {
    for (let c=0; c<out.numberOfChannels; c++) {
      out.getChannelData(c).set(buffer.getChannelData(c).subarray(first,end), first-from);
    }
  }
  return out;
}

function sourceAudio(range, settings) {
  const buffer = settings.voices ? tracks.lanes.voices.base : state.buffer;
  const guide = guideWindow(buffer, range, settings.ms, (...args)=>audioContext.createBuffer(...args));
  const begin = Math.round((range.start-range.clipStart)*guide.sampleRate);
  const end = Math.round((range.end-range.clipStart)*guide.sampleRate);
  for (let c=0; c<guide.numberOfChannels; c++) {
    if (guide.getChannelData(c).subarray(begin,end).some(v=>Math.abs(v)>1e-6)) return guide;
  }
  throw Error('No audible guide in this selection. Check the shift, choose another passage or import a take.');
}

function syncSourcePanel() {
  const locked = sourceMode();
  $('sourceFields').hidden = !locked;
  $('retakeIntro').textContent = locked
    ? 'Select the original line on the waveform. Choose the speaker, track their face and mark the mouth. No audio take needed.'
    : jointMode() ? 'Select the passage to repair on the waveform.'
    : 'Select a passage and an audio take. Choose the speaker, track their face and mark the mouth.';
  $('lipExport').textContent=locked?'↓ Export with original audio':'↓ Export full video';
  if (locked) $('lipRender').textContent = '3  Repair lips to source';
}

function bindSyncTools() {
  for (const id of ['sourceGuide','mouthOffset','prompt','language']) $(id).addEventListener('input',()=>{
    if (!lip.repaired || jointMode()) return;
    if (!sourceMode() && !['prompt','language'].includes(id)) return;
    window.dispatchEvent(new Event('studio-lip-changed'));
    lip.repaired=null;
    $('lipCompare').hidden=true;
    lipMsg('Guide or wording changed. Keep your tracking and render the mouth again.');
  });
  const control = $('audioSlip'), player = $('slipVideo'), save = $('slipSave');
  const status = text => { $('slipStatus').textContent=text; };
  let revision=0, stop=null, upload=null;
  function reset() {
    revision++;
    stop=null;
    player.pause();
    player.hidden=save.hidden=$('slipPlay').hidden=true;
    save.removeAttribute('href');
    if (player.hasAttribute('src')) {
      URL.revokeObjectURL(player.src);
      player.removeAttribute('src');
      player.load();
    }
    status('');
  }
  window.addEventListener('studio-source-changed',()=>{
    reset(); upload=null; control.value=0;
    $('mouthOffset').value=0;
    $('sourceGuide').value='original';
  });
  control.addEventListener('input',reset);
  document.querySelectorAll('[data-slip]').forEach(button=>button.onclick=()=>{
    const delta=Number(button.dataset.slip);
    const value=delta ? clamp((control.valueAsNumber||0)+delta,-2000,2000) : 0;
    control.value=Number(value.toFixed(3));
    reset();
  });
  $('slipPreview').onclick=async()=>{
    reset();
    const version=revision, file=state.sourceFile, ms=control.valueAsNumber;
    try {
      if (!file?.type.startsWith('video/') || !video.videoWidth) throw Error('Open a video first.');
      if (!Number.isFinite(ms) || ms===0 || Math.abs(ms)>2000) throw Error('Choose a nonzero shift within ±2000 ms.');
      $('slipPreview').disabled=true;
      status('Copying the original picture and shifting its audio…');
      if (!upload) {
        const name = lip.track?.source===file ? lip.track.sourceName :
          await uploadStudio(file,'source_'+crypto.randomUUID()+extFor(file.name));
        if (version!==revision) return;
        upload=name;
      }
      const result=await (await api('/studio/shift',{method:'POST',
        headers:{'Content-Type':'application/json'},body:JSON.stringify({source:upload,offsetMs:ms})})).json();
      if (version!==revision) return;
      const blob=await (await api(result.url)).blob();
      if (version!==revision) return;
      save.href=player.src=URL.createObjectURL(blob);
      player.hidden=save.hidden=$('slipPlay').hidden=false;
      status('Whole source · audio '+Math.abs(ms)+' ms '+(ms<0?'earlier':'later')+'. Download saves this exact preview.');
    } catch(e) { if (version===revision) status(e.message); }
    finally { $('slipPreview').disabled=false; }
  };
  $('slipPlay').onclick=async()=>{
    const version=revision;
    try {
      readRange();
      if (state.end<=state.start) throw Error('Select a passage on the waveform.');
      video.pause();
      const {start,end}=state;
      await seekFrame(player,start);
      if (version!==revision) return;
      stop=end;
      await player.play();
      function tick() {
        if (version!==revision || player.paused || stop===null) return;
        if (player.currentTime>=stop) { player.pause(); stop=null; }
        else requestAnimationFrame(tick);
      }
      tick();
    } catch(e) { if(version===revision) status(e.message); }
  };
  player.addEventListener('pause',()=>{stop=null;});
}

function mouthFrame(time=$('trackVideo').currentTime) {
  return clamp(Math.floor((time||0)*24+1e-6),0,(lip.track?.range.frames||1)-1);
}

function ovalAt(keys,frame) {
  const i=keys.findIndex(k=>k.frame>=frame);
  if (i===-1) return keys[keys.length-1];
  if (!i || keys[i].frame===frame) return keys[i];
  const a=keys[i-1], b=keys[i], w=(frame-a.frame)/(b.frame-a.frame);
  return Object.fromEntries(['x1','y1','x2','y2'].map(k=>[k,a[k]+w*(b[k]-a[k])]));
}

function pinOval(keys,frame,m) {
  const key={frame,x1:Math.min(m.x1,m.x2),y1:Math.min(m.y1,m.y2),
    x2:Math.max(m.x1,m.x2),y2:Math.max(m.y1,m.y2)};
  return [...keys.filter(k=>k.frame!==frame),key].sort((a,b)=>a.frame-b.frame);
}

function mouthGraph(g,range) {
  if (!lip.pins.length) return false;
  delete g['85'];
  delete g['86'];
  g['87']={class_type:'AudioRetakeMouthPath',inputs:{
    keyframes:JSON.stringify(lip.pins),frames:range.frames,softness:Number($('maskSoftness').value)
  }};
  return true;
}

function refreshPins() {
  const list=$('pathPins');
  list.replaceChildren();
  $('fixedMask').hidden=!lip.pins.length;
  for (const key of lip.pins) {
    const b=document.createElement('button');
    b.type='button';
    b.className='subtle';
    b.textContent='Frame '+key.frame;
    b.onclick=()=>seekFrame($('trackVideo'),(key.frame+.5)/24).catch(e=>lipMsg(e.message));
    list.append(b);
  }
  drawMask();
}

function setPins(keys) {
  lip.pins=keys;
  lip.base=null;
  lip.repaired=null;
  $('lipCompare').hidden=true;
  window.dispatchEvent(new Event('studio-lip-changed'));
  refreshPins();
  lipMsg(keys.length?'Mouth path updated. Check the oval in motion.':'Using a fixed oval throughout the passage.');
}

function bindPathTools() {
  const v=$('trackVideo');
  $('pinMask').onclick=()=>{
    v.pause();
    if (!lip.mask) return lipMsg('Draw an oval around the mouth first.');
    const frame=mouthFrame();
    setPins(pinOval(lip.pins,frame,lip.pins.length?ovalAt(lip.pins,frame):lip.mask));
  };
  $('removePin').onclick=()=>{
    v.pause();
    const frame=mouthFrame();
    lip.mask={...ovalAt(lip.pins,frame)};
    setPins(lip.pins.filter(k=>k.frame!==frame));
  };
  $('fixedMask').onclick=()=>{
    v.pause();
    lip.mask={...ovalAt(lip.pins,mouthFrame())};
    setPins([]);
  };
  v.addEventListener('seeked',()=>drawMask());
  v.addEventListener('loadeddata',refreshPins);
  let pending=false;
  function follow(){
    if(pending || v.paused) return;
    pending=true;
    const paint=time=>{
      pending=false;
      if (!lip.maskDrag) drawMask(mouthFrame(time));
      follow();
    };
    if (v.requestVideoFrameCallback) v.requestVideoFrameCallback((_,frame)=>paint(frame.mediaTime));
    else requestAnimationFrame(()=>paint(v.currentTime));
  }
  v.addEventListener('play',follow);
  v.addEventListener('pause',()=>{if(!lip.maskDrag)drawMask();});
}

if (typeof module!=='undefined' && module.exports) {
  module.exports={lipWindow,padLipVideo,guideWindow,ovalAt,pinOval};
} else {
  bindSyncTools();
  bindPathTools();
}
