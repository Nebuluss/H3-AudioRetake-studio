'use strict';
// The next picture can belong to a different shot, even in the middle of a file.
// Keep the edit clock on floor(start * 24). The nearest 24 fps picture may
// be half a frame later, in which case we hold it over that fraction too.
function lipWindow(start, end, duration) {
  if (![start, end, duration].every(Number.isFinite) || start < 0 || end <= start ||
      start >= duration || end > duration + .05) throw Error('Select a passage within the picture.');
  // VHS uses FFmpeg's fps=24 filter, which rounds a cut to the nearest
  // output tick. In a short fractional tail even floor(start*24) can be EOF.
  const total = Math.max(1, Math.round(duration * 24));
  const skip = Math.min(Math.floor(start * 24), total - 1);
  const needed = Math.max(1, Math.ceil(end * 24 - 1e-6) - skip);
  const frames = 5 + 17 * Math.max(1, Math.ceil((needed - 5) / 17));
  if (frames > 175) throw Error('Select up to about 7 seconds for a lip repair.');
  const visible = Math.max(1, Math.min(total, Math.round(end * 24)) - skip);
  const range = {start, end, skip, frames, clipStart: skip/24, pad: frames - visible};
  if (visible > 1 && Math.round(start * 24) > skip) range.holdFirst = true;
  // The container can report a slightly longer duration than its video stream.
  if (!range.pad && total - skip - visible <= 2) range.guardLast = true;
  return range;
}

function padLipVideo(graph, range) {
  const visible = range.frames - range.pad;
  graph['80'].inputs.frame_load_cap = visible - (range.holdFirst ? 1 : 0);
  if (!range.pad && !range.guardLast && !range.holdFirst) return;
  let pictures = ['80',0];
  if (range.holdFirst) {
    graph['80'].inputs.start_time = (range.skip + 1)/24;
    graph.first = {class_type:'ImageFromBatch', inputs:{image:['80',0], batch_index:0, length:1}};
    graph.head = {class_type:'ImageBatch', inputs:{image1:['first',0], image2:['80',0]}};
    pictures = ['head',0];
  }
  // VHS can return one frame more or less at fractional frame rates.
  // Take the last decoded frame, extend, then trim to the exact grid.
  graph.last = {class_type:'ImageFromBatch', inputs:{image:['80',0], batch_index:4095, length:1}};
  graph.tail = {class_type:'RepeatImageBatch', inputs:{image:['last',0], amount:range.pad+3}};
  graph.extend = {class_type:'ImageBatch', inputs:{image1:pictures, image2:['tail',0]}};
  graph.padded = {class_type:'ImageFromBatch', inputs:{image:['extend',0], batch_index:0, length:range.frames}};
  graph['81'].inputs.images = ['padded',0];
  if (graph['90']) graph['90'].inputs.base_images = ['padded',0];
  // Keep the tracking preview and the reference/pin controls on real frames.
  // Only the tracking graph has these CreateVideo nodes.
  for (const id of ['3','5']) {
    if (graph[id]?.class_type !== 'CreateVideo') continue;
    const node = graph[id].inputs;
    graph['visible'+id] = {class_type:'ImageFromBatch', inputs:{image:node.images,batch_index:0,length:visible}};
    node.images = ['visible'+id,0];
  }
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
// Bound both the source samples and their destination. A shift may truncate
// the line but must not import a neighbour's words or fill the repeated frames.
function guideWindow(buffer, range, ms, createBuffer) {
  const sr = buffer.sampleRate;
  const from = Math.round((range.clipStart - ms/1000) * sr);
  const length = Math.ceil((range.frames/24 + .1) * sr);
  const out = createBuffer(Math.min(2, buffer.numberOfChannels), length, sr);
  const inTime = range.start ?? range.clipStart;
  const outTime = range.end ?? (range.clipStart + range.frames/24);
  const first = Math.max(0, Math.round(inTime * sr), from + Math.round((inTime - range.clipStart) * sr));
  const end = Math.min(buffer.length, Math.round(outTime * sr), from + Math.round((outTime - range.clipStart) * sr));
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
    ? 'Select one line within a single shot. Add a turn before tracking to keep this setup when you reopen the project. Choose the speaker, track their face and mark the mouth.'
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
  const drift=$('slipDrift'), last=$('audioSlipEnd');
  const head=$('slipHead'), tail=$('slipTail');
  let revision=0, segment=0, upload=null;
  function reset() {
    revision++;
    segment++;
    player.pause();
    player.hidden=save.hidden=$('slipPlay').hidden=head.hidden=tail.hidden=true;
    save.removeAttribute('href');
    if (player.hasAttribute('src')) {
      URL.revokeObjectURL(player.src);
      player.removeAttribute('src');
      player.load();
    }
    status('');
  }
  function showDrift() {
    $('slipLabel').textContent=drift.checked?'Start':'Audio';
    $('slipEndFields').hidden=!drift.checked;
    reset();
  }
  window.addEventListener('studio-source-changed',()=>{
    upload=null; control.value=last.value=0; drift.checked=false; showDrift();
    $('mouthOffset').value=0;
    $('sourceGuide').value='original';
  });
  control.addEventListener('input',reset);
  last.addEventListener('input',reset);
  drift.addEventListener('change',showDrift);
  document.querySelectorAll('[data-slip]').forEach(button=>button.onclick=()=>{
    const delta=Number(button.dataset.slip);
    const value=delta ? clamp((control.valueAsNumber||0)+delta,-2000,2000) : 0;
    control.value=Number(value.toFixed(3));
    if (!delta) last.value=0;
    reset();
  });
  $('slipPreview').onclick=async()=>{
    reset();
    const version=revision, file=state.sourceFile, ms=control.valueAsNumber;
    const endMs=drift.checked?last.valueAsNumber:ms;
    try {
      if (!file?.type.startsWith('video/') || !video.videoWidth) throw Error('Open a video first.');
      if (![ms,endMs].every(x=>Number.isFinite(x) && Math.abs(x)<=2000) || (!ms && !endMs))
        throw Error('Choose a correction within ±2000 ms. At least one value must be nonzero.');
      $('slipPreview').disabled=true;
      const request={offsetMs:ms};
      if (ms!==endMs) request.endOffsetMs=endMs;
      status(ms===endMs?'Copying the picture and shifting the audio…':'Adjusting the tempo and copying the picture…');
      if (!upload) {
        const name = lip.track?.source===file ? lip.track.sourceName :
          await uploadStudio(file,'source_'+crypto.randomUUID()+extFor(file.name));
        if (version!==revision) return;
        upload=name;
      }
      const result=await (await api('/studio/shift',{method:'POST',
        headers:{'Content-Type':'application/json'},body:JSON.stringify({source:upload,...request})})).json();
      if (version!==revision) return;
      const blob=await (await api(result.url)).blob();
      if (version!==revision) return;
      save.href=player.src=URL.createObjectURL(blob);
      player.hidden=save.hidden=$('slipPlay').hidden=head.hidden=tail.hidden=false;
      const summary=ms===endMs ? Math.abs(ms)+' ms '+(ms<0?'earlier':'later') :
        'start '+ms+' ms → end '+endMs+' ms';
      status('Whole source · '+summary+'. Download saves this exact preview.');
    } catch(e) { if (version===revision) status(e.message); }
    finally { $('slipPreview').disabled=false; }
  };
  async function audition(edge) {
    player.pause();
    const id=++segment;
    try {
      video.pause();
      if (player.readyState<1) await seekFrame(player,0);
      if (id!==segment) return;
      if (!edge) readRange();
      const duration=player.duration;
      const start=edge==='head'?0:edge==='tail'?Math.max(0,duration-3):state.start;
      const end=edge==='head'?Math.min(duration,3):edge==='tail'?duration:Math.min(duration,state.end);
      if (!(end>start)) throw Error('Select a passage on the waveform.');
      await seekFrame(player,start);
      if (id!==segment) return;
      await player.play();
      function tick() {
        if (id!==segment || player.paused) return;
        if (player.currentTime>=end) player.pause();
        else requestAnimationFrame(tick);
      }
      tick();
    } catch(e) { if(id===segment) status(e.message); }
  }
  $('slipPlay').onclick=()=>audition();
  head.onclick=()=>audition('head');
  tail.onclick=()=>audition('tail');
}

function mouthFrame(time=$('trackVideo').currentTime) {
  const range=lip.track?.range;
  return clamp(Math.floor((time||0)*24+1e-6),0,(range?.frames||1)-(range?.pad||0)-1);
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
  refreshSuggestion();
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

// Suggestions never pick a speaker or render a repair. Keep the manual oval
// intact on failure and discard late responses after edits or turn changes.
let suggested=null;
function refreshSuggestion() {
  const active=suggested && lip.track===suggested.track && lip.pins===suggested.pins;
  $('suggestPins').hidden=!!lip.pins.length || jointMode();
  $('undoPins').hidden=!active;
  $('suggestStatus').textContent=active?suggested.status:'';
  if (!active) suggested=null;
}

function bindPathTools() {
  const v=$('trackVideo');
  const button=$('suggestPins');
  button.onclick=async()=>{
    v.pause();
    const track=lip.track, anchor=mouthFrame();
    if (!track?.cropName || track.source!==state.sourceFile || jointMode())
      return lipMsg('Track the speaker again in a lip repair to create a face preview.');
    if (lip.maskDrag || !lip.mask || lip.pins.length)
      return lipMsg('First draw one fixed oval on a clear view of the mouth.');
    const oval={...lip.mask}, frames=track.range.frames-track.range.pad;
    const original=maskFingerprint();
    const current=()=>track===lip.track && track.source===state.sourceFile && !lip.maskDrag &&
      !lip.pins.length && original===maskFingerprint() && !jointMode();
    try {
      if (track.key!==lipKey(lipRange())) throw Error('Track this selection again before requesting pins.');
      button.disabled=true;
      lipMsg('Following mouth corners on the tracked face with local YuNet…');
      const result=await (await api('/studio/suggest-mouth',{method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({crop:track.cropName,oval,anchor,frames})})).json();
      if (!current() || track.key!==lipKey(lipRange())) return;
      const gaps=result.missing.length ? ' Review inferred frames '+result.missing.join(', ')+'.' : '';
      suggested={track,oval,pins:result.pins,status:
        'YuNet · '+result.detected+'/'+frames+' frames detected. '+result.pins.length+
        ' editable pins. Review the mouth before rendering.'+gaps};
      setPins(result.pins);
    } catch (e) { if (current()) lipMsg(e.message); }
    finally { button.disabled=false; }
  };
  $('undoPins').onclick=()=>{
    if (suggested && suggested.track===lip.track && suggested.pins===lip.pins) {
      v.pause();
      lip.mask=suggested.oval;
      setPins([]);
    }
  };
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
