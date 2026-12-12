'use strict';
// A preview never changes a turn. Only Use this variant (or a single render)
// sets lip.repaired, the object used for graph download, project save and export.
let comparison=null;
function rankedRepairs(items){
  const rank=item=>item.measure?.score?.valid && Number.isFinite(item.measure.score.distance)
    && Number.isFinite(item.measure.score.correction_ms)?item.measure.score:null;
  return items.slice().sort((a,b)=>{
    const x=rank(a),y=rank(b);
    if(!x||!y)return Number(!!y)-Number(!!x);
    return Math.abs(x.correction_ms)-Math.abs(y.correction_ms)||x.distance-y.distance;
  });
}
function videoVariantGraph(graph,index){
  const seed=graph['13']?.inputs?.noise_seed;
  if(!Number.isSafeInteger(seed)||!Number.isInteger(index)||index<0||index>3)
    throw Error('Use the Studio lip preset with a numeric noise seed.');
  const copy=structuredClone(graph);
  copy['13'].inputs.noise_seed=seed+index;
  return copy;
}
function clearComparison(){
  const group=comparison;
  comparison=null;
  if(!group)return;
  const player=$('reviewPlayer');
  player.pause();
  player.removeAttribute('src');player.load();
  for(const item of group.items){
    if(item.url!==lip.repaired?.url && !dialogue.turns.some(t=>t.repaired?.url===item.url))URL.revokeObjectURL(item.url);
  }
  $('takeReview').hidden=true;
  $('reviewRows').replaceChildren();
  $('stopVariants').hidden=true;
}
function verifyGroup(group){
  if(group!==comparison||group.track!==lip.track||group.source!==state.sourceFile ||
      group.job.profile!==reviewProfile() ||
      group.turn!==turnAtSelection() || group.stem!==tracks.stem)
    throw Error('The active passage or voice track changed. Render again.');
  verifyLipInputs(group.job);
}
function displayFrame(){
  if(!comparison)return;
  const c=comparison,player=$('reviewPlayer');
  const end=c.job.range.end-c.job.range.start;
  const t=player.currentTime-c.lead;
  if(t>=end&&!player.paused){player.pause();player.currentTime=c.lead;return;}
  const i=clamp(Math.floor(t*24+.0001),0,Number($('reviewSeek').max));
  $('reviewSeek').value=i;
  $('reviewFrame').textContent=(i+1)+' / '+(Number($('reviewSeek').max)+1);
}
// Sampling is at 25 Hz. Navigate on the Studio's 24 fps repair timeline.
function visualCues(item,seconds){
  const checks=item?.measure?.visual_checks;
  if(!Array.isArray(checks))return [];
  const cues=new Map();
  for(const sample of checks){
    if(!sample||![sample.time,sample.x,sample.y].every(Number.isFinite)||
       sample.time<0||sample.time>=seconds||sample.x<0||sample.y<0||sample.x>1||sample.y>1)continue;
    const frame=Math.min(Math.round(sample.time*24),Math.ceil(seconds*24-.0001)-1);
    if(!cues.has(frame))cues.set(frame,{...sample,frame});
    if(cues.size===3)break;
  }
  return [...cues.values()].sort((a,b)=>a.frame-b.frame);
}
function faceZoom(c){
  const player=$('reviewPlayer');
  $('reviewZoom').setAttribute('aria-pressed',String(!!c.zoom));
  if(!player.style)return;
  if(!c.zoom){player.style.transform='';return;}
  const w=player.clientWidth,h=player.clientHeight;
  if(!w||!h||!video.videoWidth||!video.videoHeight)return;
  const scale=Math.min(w/video.videoWidth,h/video.videoHeight);
  const x=c.focus?.x??lip.point.x/video.videoWidth;
  const y=c.focus?.y??lip.point.y/video.videoHeight;
  const tx=clamp(2*(.5-x)*scale*video.videoWidth,-w/2,w/2);
  const ty=clamp(2*(.5-y)*scale*video.videoHeight,-h/2,h/2);
  player.style.transform='translate('+tx+'px,'+ty+'px) scale(2)';
}
function seekReview(i){
  if(!comparison)return;
  const p=$('reviewPlayer'),r=comparison.job.range;
  p.pause();
  const sec=Math.min(r.end-r.start-.0001,(clamp(i,0,+$('reviewSeek').max)+.05)/24);
  p.currentTime=comparison.lead+sec;
  displayFrame();
}
function showCues(c){
  const r=c.job.range,cues=visualCues(c.current,r.end-r.start);
  const jumps=$('visualJumps');
  jumps.replaceChildren();
  $('visualReview').hidden=!cues.length;
  if(!cues.length)return;
  const jaw=cues.some(p=>p.jaw_static);
  $('visualWarning').textContent=c.current.label+(jaw?
    ' · Check jaw motion. The mouth changed while the chin stayed close to the source.':
    ' · Inspect the largest mouth changes against Original.');
  for(const cue of cues){
    const jump=document.createElement('button');
    jump.type='button';jump.className='subtle';
    jump.textContent='Frame '+(cue.frame+1);
    jump.title=cue.jaw_static?'Check lip and chin movement together':'Inspect the mouth and expression';
    jump.onclick=()=>{
      if(c!==comparison)return;
      c.zoom=true;c.focus=cue;
      faceZoom(c);seekReview(cue.frame);
    };
    jumps.append(jump);
  }
}
function previewItem(item){
  const c=comparison;
  if(!c)return;
  const r=c.job.range, player=$('reviewPlayer');
  const time=clamp(player.currentTime-c.lead,0,Math.max(0,r.end-r.start-.01));
  const playing=!player.paused,rate=player.playbackRate;
  c.lead=item?r.start-r.clipStart:r.start;
  c.preview=item;
  if(item)c.current=item;
  player.pause();
  player.src=item?item.url:state.sourceUrl;
  player.currentTime=c.lead+time;
  player.playbackRate=rate;
  $('reviewSeek').max=Math.max(0,Math.ceil((r.end-r.start)*24-.0001)-1);
  if(playing)player.play().catch(()=>{});
  displayFrame();showChoices();
}
function showChoices(){
  const c=comparison;
  if(!c)return;
  faceZoom(c);
  showCues(c);
  const list=$('reviewRows');
  list.replaceChildren();
  $('reviewPicked').textContent=c.items.includes(lip.repaired)?'Chosen · '+lip.repaired.label:
    lip.repaired?'Previous repair still selected':'No variant chosen';
  $('reviewOriginal').setAttribute('aria-pressed',String(!c.preview));
  $('reviewCurrent').setAttribute('aria-pressed',String(!!c.preview));
  $('useRepair').disabled=!c.preview||c.preview===lip.repaired||c.rendering;
  $('rankAgain').hidden=c.job.profile==='animation'||c.rendering;
  $('rankAgain').disabled=!!c.measuring;
  for(const item of rankedRepairs(c.items)){
    const row=document.createElement('button');
    row.type='button';
    row.setAttribute('aria-pressed',String(c.preview===item));
    const title=document.createElement('strong'), sub=document.createElement('span');
    title.textContent=item.label+(item===lip.repaired?' · Chosen':'');
    const score=item.measure?.score;
    sub.textContent=score?.valid?'Residual '+Math.abs(score.correction_ms)+' ms · Distance '+score.distance.toFixed(2):
      score?.reason||item.measure?.reason||'Seed '+item.graph['13'].inputs.noise_seed;
    row.title=score?.valid?'Estimated sound correction '+correctionLabel(item.measure)+' · Confidence '+score.confidence.toFixed(2):sub.textContent;
    row.append(title,sub);row.onclick=()=>previewItem(item);list.append(row);
  }
}
function chooseRepair(c,item){
  verifyGroup(c);
  if(!c.items.includes(item))throw Error('Choose a rendered variant.');
  const old=lip.repaired;
  if(old?.url&&!c.items.includes(old)&&!dialogue.turns.some(t=>t.repaired?.url===old.url))URL.revokeObjectURL(old.url);
  lip.repaired=item;
  $('compareOriginal').src=state.sourceUrl;
  $('compareRepaired').src=item.url;
  $('lipCompare').hidden=false;
  window.dispatchEvent(new Event('studio-lip-rendered'));
  c.turn=turnAtSelection();
  showChoices();
  lipMsg(item.label+' chosen. Review the picture and sound before export.');
}
async function measureRepairs(c){
  if(!c||c.measuring||!c.items.length)return;
  const job=c.job,r=job.range;
  if(job.profile==='animation'){
    $('rankingNote').textContent='Animation · compare shapes and timing by eye. No automatic ranking.';return;
  }
  c.measuring=true;
  try{
    verifyGroup(c);
    showChoices();
    $('rankingNote').textContent='Measuring every version against the same sound and face…';
    if(!job.keepSourceAudio&&!c.audio)c.audio=await reviewWave(await selectedAudio(r,false));
    verifyGroup(c);
    const response=await reviewRequest({action:'measure',source:job.sourceName,mode:job.profile,
      start:r.start,end:r.end,lead:r.start-r.clipStart,audio:c.audio,originalAudio:job.keepSourceAudio,
      point:[lip.point.x/video.videoWidth,lip.point.y/video.videoHeight],
      repairs:c.items.map(item=>item.file.filename)});
    verifyGroup(c);
    c.items.forEach((v,i)=>{v.measure=response.repairs[i];});
    const ordered=rankedRepairs(c.items).filter(v=>v.measure?.score?.valid);
    let note=job.keepSourceAudio?'Original':'Source image against this take';
    note+=' · '+correctionLabel(response.source)+'. ';
    if(!ordered.length)note+=(response.source.score?.reason||response.source.reason||'Timing unclear.')+' Compare manually.';
    else if(ordered.length===1&&c.items.length>1)note+='Only one measurable take. Compare manually.';
    else if(ordered.length>1){
      const [a,b]=ordered.map(x=>x.measure.score);
      const close=Math.abs(a.correction_ms)===Math.abs(b.correction_ms)&&Math.abs(a.distance-b.distance)<.2;
      const jaw=visualCues(ordered[0],r.end-r.start).some(p=>p.jaw_static);
      note+=jaw?'Timing only. Inspect lip and jaw movement before choosing.':
        close?'Too close to call.':'Review '+ordered[0].label+' first.';
      if(ordered.length<c.items.length)note+=' Uncertain variants are shown last.';
    }
    if(job.profile==='singing')note+=' Check sustained notes and breaths by ear.';
    $('rankingNote').textContent=note;
  }catch(e){if(comparison===c)$('rankingNote').textContent='Manual comparison available. '+e.message;}
  finally{c.measuring=false;if(comparison===c)showChoices();}
}
async function renderLipVariants(job,graph){
  const count=batch.running?1:clamp(parseInt($('reviewCount').value,10)||1,1,4);
  clearComparison();
  const c=comparison={items:[],lead:0,turn:turnAtSelection(),track:lip.track,source:state.sourceFile,
    job,stem:tracks.stem,rendering:true,stopped:false};
  $('rankingNote').textContent='';
  $('stopVariants').hidden=count===1;
  $('stopVariants').disabled=false;
  $('reviewCount').disabled=true;
  let failure=null;
  try{
    for(let i=0;i<count&&!c.stopped;i++){
      verifyGroup(c);
      const g=videoVariantGraph(graph,i);
      lipMsg('Rendering lip variant '+(i+1)+' of '+count+' in ComfyUI…');
      const outputs=await queueLipGraph(g),file=videoFile(outputs,'92'),blob=await fetchComfyFile(file);
      verifyGroup(c);
      const item={...job,file,blob,url:URL.createObjectURL(blob),graph:g,label:'Variant '+(i+1)};
      c.items.push(item);
      if(!batch.running){
        $('takeReview').hidden=false;
        if(!i)previewItem(item);else showChoices();
      }
    }
  }catch(e){failure=e;}
  finally{
    c.rendering=false;$('stopVariants').hidden=true;$('reviewCount').disabled=false;
  }
  if(comparison!==c||!c.items.length)throw failure||Error('This selection changed. Render again.');
  verifyGroup(c);
  showChoices();
  if(count===1)chooseRepair(c,c.items[0]);
  else lipMsg((failure?'Stopped. '+failure.message+' ':'')+c.items.length+' variants ready. Preview and choose one to use.');
  if(!batch.running)await measureRepairs(c);
}
function bindComparison(){
  const p=$('reviewPlayer');
  $('reviewPlay').onclick=()=>{
    if(!comparison)return;
    if(!p.paused){p.pause();return;}
    const r=comparison.job.range;
    if(p.ended||p.currentTime<comparison.lead||p.currentTime-comparison.lead>=r.end-r.start-.01)p.currentTime=comparison.lead;
    for(const a of [video,$('compareOriginal'),$('compareRepaired'),$('trackVideo')])a.pause();
    p.play().catch(e=>lipMsg(e.message));
  };
  p.onplay=()=>{
    $('reviewPlay').textContent='Pause';
    const tick=()=>{if(!p.paused){displayFrame();requestAnimationFrame(tick);}};tick();
  };
  p.onpause=()=>{$('reviewPlay').textContent='Play';};
  p.onseeked=displayFrame;
  $('reviewOriginal').onclick=()=>previewItem(null);
  $('reviewCurrent').onclick=()=>previewItem(comparison?.current);
  $('reviewSlow').onclick=()=>{
    p.playbackRate=p.playbackRate===1 ? .5 : 1;
    $('reviewSlow').setAttribute('aria-pressed',String(p.playbackRate===.5));
  };
  $('reviewZoom').onclick=()=>{
    if(!comparison)return;
    comparison.zoom=!comparison.zoom;
    faceZoom(comparison);
  };
  new ResizeObserver(()=>{if(comparison?.zoom)faceZoom(comparison);}).observe(p);
  $('reviewSeek').oninput=e=>seekReview(+e.target.value);
  $('reviewPrev').onclick=()=>seekReview(+$('reviewSeek').value-1);
  $('reviewNext').onclick=()=>seekReview(+$('reviewSeek').value+1);
  $('stopVariants').onclick=()=>{
    if(comparison)comparison.stopped=true;
    $('stopVariants').disabled=true;
    lipMsg('Finishing the current render. Submitted jobs stay in ComfyUI.');
  };
  $('rankAgain').onclick=()=>measureRepairs(comparison);
  $('useRepair').onclick=()=>{
    try{if(comparison?.preview)chooseRepair(comparison,comparison.preview);}
    catch(e){lipMsg(e.message);}
  };
  for(const evt of ['studio-reset-lip-view','studio-lip-changed','studio-source-changed','studio-review-profile','studio-stem-ready'])
    window.addEventListener(evt,clearComparison);
  for(const def of retakeModelDefs)$(def.id).addEventListener('change',clearComparison);
  document.addEventListener('play',e=>{
    if(comparison && e.target!==p && !p.paused)p.pause();
  },true);
  window.addEventListener('studio-selection-changed',()=>{
    if(comparison&&!scanMatches(comparison.job.range,state.start,state.end))clearComparison();
  });
  window.addEventListener('studio-take-changed',()=>{if(!sourceMode())clearComparison();});
  for(const id of ['sourceGuide','mouthOffset','takeOffset','prompt','language','maskSoftness','faceColorMatch','lipDenoise']){
    $(id).addEventListener('input',()=>{
      if(!comparison)return;
      if(id==='takeOffset'&&sourceMode())return;
      if(['sourceGuide','mouthOffset'].includes(id)&&!sourceMode())return;
      clearComparison();
    });
  }
}
if(typeof module!=='undefined'&&module.exports)module.exports={rankedRepairs,videoVariantGraph,visualCues};
else bindComparison();
