'use strict';
const lip={pins:[],point:null,track:null,mask:null,sourceName:null,range:null,maskDrag:null,repaired:null,refFrame:0,refImage:null,variants:[],upload:null};
const lipStatus=s=>{$('lipStatus').textContent=s;};
const lipMsg=s=>{$('lipStatus').textContent=s;};
function lipRange(){readRange();if(!state.sourceFile||!state.sourceFile.type.startsWith('video/')||!video.videoWidth)throw Error('Open a video file first.');if(state.end<=state.start)throw Error('Select a passage on the waveform first.');if(jointMode())return jointRange();return lipWindow(state.start,state.end,video.duration);}
function lipKey(range){return `pts24:${$('repairMode').value}:${state.sourceFile.name}:${state.sourceFile.size}:${range.start}:${range.end}:${lip.point?.x}:${lip.point?.y}:${$('lipDetector').value}`;}
async function seekFrame(el,time){el.pause();if(el.readyState<1)await new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error('Could not load preview.')),10000);el.addEventListener('loadedmetadata',()=>{clearTimeout(timer);resolve();},{once:true});});if(Math.abs(el.currentTime-time)<0.001&&el.readyState>=2)return;await new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error('Could not seek this video.')),10000);el.addEventListener('seeked',()=>{clearTimeout(timer);resolve();},{once:true});el.currentTime=time;});}
function drawSpeaker(){const c=$('speakerCanvas'),x=c.getContext('2d');x.drawImage(video,0,0,c.width,c.height);if(lip.point){x.strokeStyle='#aeffcb';x.lineWidth=Math.max(3,c.width/300);x.beginPath();x.arc(lip.point.x,lip.point.y,c.width*.014,0,2*Math.PI);x.stroke();}}
$('lipChoose').onclick=async()=>{try{window.dispatchEvent(new Event('studio-target-changed'));window.dispatchEvent(new Event('studio-lip-changed'));const r=lipRange();await seekFrame(video,jointMode()?r.clipStart:Math.max(r.start,(r.skip+(r.holdFirst?1:0))/24));const c=$('speakerCanvas');c.width=video.videoWidth;c.height=video.videoHeight;$('speakerArea').hidden=false;lip.pickSource=state.sourceFile;lip.pickStart=r.start;lip.pickEnd=r.end;lip.point=null;lip.track=null;lip.repaired=null;lip.pins=[];lip.refImage=null;updateFaceReferenceLabel();$('lipTrack').disabled=true;$('trackArea').hidden=true;$('lipCompare').hidden=true;drawSpeaker();lipMsg('Click the face of the person who should speak.');}catch(e){lipMsg(e.message);}};
$('speakerCanvas').onpointerdown=e=>{window.dispatchEvent(new Event('studio-target-changed'));window.dispatchEvent(new Event('studio-lip-changed'));const c=e.currentTarget,r=c.getBoundingClientRect();lip.point={x:Math.round((e.clientX-r.left)*c.width/r.width),y:Math.round((e.clientY-r.top)*c.height/r.height)};drawSpeaker();lip.track=null;lip.repaired=null;$('trackArea').hidden=true;$('lipCompare').hidden=true;$('lipTrack').disabled=false;lipMsg('Speaker marked. Track the face, then review the crop.');};
const videoUploads=new WeakMap();
async function uploadStudio(blob,name){
 if(name.startsWith('source_') && blob.type.startsWith('video/')){
   if(blob.size>512*1024**2)throw Error('Choose a video up to 512 MiB.');
   if(!videoUploads.has(blob)){
     const task=/^\.(mp4|mov|m4v|webm|mkv|avi)$/i.test(extFor(name)) ? api('/studio/source?ext='+extFor(name).slice(1),{method:'POST',body:blob}).then(r=>r.json()).then(o=>o.name) : uploadSmall(blob,name);
     videoUploads.set(blob,task);
     task.catch(()=>videoUploads.delete(blob));
   }
   return videoUploads.get(blob);
 }
 return uploadSmall(blob,name);
}
async function uploadSmall(blob,name){if(blob.size>95000000)throw Error('This file is too large for the current local upload limit (95 MB).');let form=new FormData();form.append('image',blob,name);form.append('type','input');form.append('subfolder','AudioRepairStudio');let o=await(await api('/comfy/upload/image',{method:'POST',body:form})).json();if(!o.name)throw Error('ComfyUI did not accept the file.');return o.name;}
const extFor=name=>{const m=String(name).match(/\.([a-zA-Z0-9]{1,5})$/);return m?'.'+m[1].toLowerCase():'.mp4';};
async function queueLipGraph(graph){const out=await(await api('/comfy/prompt',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({prompt:graph,client_id:crypto.randomUUID()})})).json();if(!out.prompt_id)throw Error('ComfyUI could not start the job.');return waitResult(out.prompt_id);}
function videoFile(outputs,nodeId){for(const n of (nodeId?[outputs[nodeId]]:Object.values(outputs)))for(const list of Object.values(n||{})){if(!Array.isArray(list))continue;for(const f of list)if(f&&/\.(mp4|webm)$/i.test(f.filename||''))return f;}throw Error('ComfyUI returned no video preview.');}
async function fetchComfyFile(f){const q=new URLSearchParams({filename:f.filename,subfolder:f.subfolder||'',type:f.type||'output'});return (await api('/comfy/view?'+q)).blob();}
function trackerNode(r){return {'class_type':'H3FaceTrackCrop','inputs':{'images':['80',0],'detector':$('lipDetector').value,'confidence':0.35,'crop_factor':2.5,'canvas_width':512,'canvas_height':512,'canvas_mode':'manual','smooth_window':21,'size_smooth_window':51,'smooth_method':'gaussian','size_mode':'per_frame','identity_track':false,'select':'closest_to_xy','X':lip.point.x,'Y':lip.point.y,'frame_index':0,'cut_detection':'none'}};}
function sourceNode(path,r) {
  // Sample on the presentation clock. Counting decoded frames with an average
  // frame rate can put a VFR face crop hundreds of milliseconds off the guide.
  return {class_type:'VHS_LoadVideoFFmpegPath',inputs:{
    video:path,force_rate:24,custom_width:0,custom_height:0,
    frame_load_cap:r.frames,start_time:r.clipStart,format:'None'
  }};
}
async function localInputPath(name){const o=await(await api('/studio/info')).json();return o.comfy_input+o.path_separator+'AudioRepairStudio'+o.path_separator+name;}
$('lipTrack').onclick=async()=>{let r;try{r=lipRange();if(!lip.point)throw Error('Choose a speaker first.');if(!jointMode()&&cutInside(scanView.data?.cuts||[],r.start,r.end))throw Error('End the selection at the cut or clear the review to track manually.');if(lip.pickSource!==state.sourceFile||lip.pickStart!==r.start||lip.pickEnd!==r.end)throw Error('The source or passage changed. Choose the speaker again.');const jobKey=lipKey(r),jobSource=state.sourceFile;$('lipTrack').disabled=true;lipMsg('Uploading the source and tracking the face…');const sourceName=await uploadStudio(state.sourceFile,'source_'+crypto.randomUUID()+extFor(state.sourceFile.name));const sourcePath=await localInputPath(sourceName);const g={'80':sourceNode(sourcePath,r),'81':trackerNode(r),'3':{'class_type':'CreateVideo','inputs':{'images':['81',0],'fps':24.0,'bit_depth':8,'color_space':'sRGB','codec':'none'}},'4':{'class_type':'SaveVideo','inputs':{'video':['3',0],'filename_prefix':'AudioRepairStudio/track','format':'auto','codec':'auto'}},'5':{'class_type':'CreateVideo','inputs':{'images':['81',2],'fps':24.0,'bit_depth':8,'color_space':'sRGB','codec':'none'}},'6':{'class_type':'SaveVideo','inputs':{'video':['5',0],'filename_prefix':'AudioRepairStudio/track_selection','format':'auto','codec':'auto'}}};if(!jointMode())padLipVideo(g,r);const result=await queueLipGraph(g),file=videoFile(result,'4'),markedFile=videoFile(result,'6'),blob=await fetchComfyFile(file),markedBlob=await fetchComfyFile(markedFile);if(jobSource!==state.sourceFile||jobKey!==lipKey(lipRange()))throw Error('The selection changed while tracking. Choose and track the speaker again.');if(lip.track?.url)URL.revokeObjectURL(lip.track.url);lip.track={key:lipKey(r),source:jobSource,range:r,sourceName,sourcePath,cropName:file.filename,blob,markedBlob,url:URL.createObjectURL(blob),markedUrl:URL.createObjectURL(markedBlob)};lip.mask=null;lip.pins=[];lip.base=null;lip.repaired=null;lip.refFrame=0;lip.refImage=null;updateFaceReferenceLabel();$('trackVideo').src=lip.track.url;$('speakerTrackVideo').src=lip.track.markedUrl;$('trackArea').hidden=false;$('lipCompare').hidden=true;drawMask();lipMsg('Review the tracked face. Drag an ellipse around the mouth on the preview.');}catch(e){lipMsg(e.message);}finally{$('lipTrack').disabled=false;}};
function drawMask(frame=mouthFrame()){
 $('maskFrame').textContent='FRAME '+frame;
 $('removePin').hidden=!lip.pins.some(k=>k.frame===frame);
 const c=$('maskCanvas'),x=c.getContext('2d');c.width=512;c.height=512;x.clearRect(0,0,512,512);if(!lip.mask)return;const m=lip.pins.length&&!lip.maskDrag?ovalAt(lip.pins,frame):lip.mask;x.fillStyle='rgba(160,255,190,.35)';x.strokeStyle='#a6ffbe';x.lineWidth=3;x.beginPath();x.ellipse((m.x1+m.x2)/2,(m.y1+m.y2)/2,Math.abs(m.x2-m.x1)/2,Math.abs(m.y2-m.y1)/2,0,0,Math.PI*2);x.fill();x.stroke();}
function maskPoint(e){const r=$('maskCanvas').getBoundingClientRect();return {x:clamp((e.clientX-r.left)/r.width*512,0,512),y:clamp((e.clientY-r.top)/r.height*512,0,512)};}
$('maskCanvas').onpointerdown=e=>{$('trackVideo').pause();const p=maskPoint(e);e.currentTarget.setPointerCapture(e.pointerId);lip.maskDrag=p;lip.mask={x1:p.x,y1:p.y,x2:p.x,y2:p.y};drawMask();};
$('maskCanvas').onpointermove=e=>{if(!lip.maskDrag)return;const p=maskPoint(e);lip.mask.x2=p.x;lip.mask.y2=p.y;drawMask();};
$('maskCanvas').onpointercancel=()=>{lip.maskDrag=null;lip.mask=lip.pins.length?{...ovalAt(lip.pins,mouthFrame())}:null;drawMask();};
$('maskCanvas').onpointerup=e=>{if(!lip.maskDrag)return;window.dispatchEvent(new Event('studio-lip-changed'));lip.maskDrag=null;lip.base=null;if(Math.abs(lip.mask.x2-lip.mask.x1)<8||Math.abs(lip.mask.y2-lip.mask.y1)<8){lip.mask=lip.pins.length?{...ovalAt(lip.pins,mouthFrame())}:null;drawMask();return lipMsg('Drag a wider ellipse around the mouth.');}if(lip.pins.length)return setPins(pinOval(lip.pins,mouthFrame(),lip.mask));lip.repaired=null;$('lipCompare').hidden=true;drawMask();lipMsg('Mouth area marked. Play and scrub the preview to make sure it stays inside the mask.');};
document.querySelectorAll('[data-mask-scope]').forEach(b=>b.onclick=()=>{if(!lip.mask)return lipMsg('Draw the mouth oval first.');if(lip.pins.length)return lipMsg('Redraw the oval at this frame, or use a fixed oval before changing its scope.');const m=lip.base||lip.mask,cx=(m.x1+m.x2)/2,cy=(m.y1+m.y2)/2,rx=Math.abs(m.x2-m.x1)/2,ry=Math.abs(m.y2-m.y1)/2;lip.base=m;const shape={mouth:[rx,ry,0,0],lower:[Math.max(rx*1.6,95),Math.max(ry*1.9,95),0,ry*.5],face:[Math.max(rx*2,150),Math.max(ry*3.4,185),0,-ry*1.2]}[b.dataset.maskScope];lip.mask={x1:clamp(cx-shape[0],0,512),y1:clamp(cy+shape[3]-shape[1],0,512),x2:clamp(cx+shape[0],0,512),y2:clamp(cy+shape[3]+shape[1],0,512)};window.dispatchEvent(new Event('studio-lip-changed'));lip.repaired=null;$('lipCompare').hidden=true;drawMask();lipMsg(b.dataset.maskScope==='mouth'?'Mask set to the mouth.':'Larger mask set. It lets the expression change but can alter identity; review the face.');});
$('maskClear').onclick=()=>{window.dispatchEvent(new Event('studio-lip-changed'));lip.mask=null;lip.base=null;lip.pins=[];refreshPins();$('lipCompare').hidden=true;lip.repaired=null;};
$('trackPlay').onclick=()=>{const v=$('trackVideo');if(v.paused)v.play();else v.pause();};$('trackVideo').onplay=()=>$('trackPlay').textContent='❚❚  Pause tracked face';$('trackVideo').onpause=()=>$('trackPlay').textContent='▶  Play tracked face';$('trackVideo').ontimeupdate=()=>{$('trackSeek').value=($('trackVideo').currentTime/($('trackVideo').duration||1)*1000);};$('trackSeek').oninput=e=>{$('trackVideo').currentTime=Number(e.target.value)/1000*($('trackVideo').duration||0);};
function updateFaceReferenceLabel(){$('faceRefStatus').textContent=lip.refFrame===0?'Face reference: first tracked frame':`Face reference: ${(lip.refFrame/24).toFixed(2)} sec into this passage`;const thumb=$('faceRefThumb');thumb.hidden=!lip.refImage;if(lip.refImage)thumb.src=lip.refImage;}
function captureFaceReference(){const v=$('trackVideo');if(!v.videoWidth)return;const c=document.createElement('canvas');c.width=c.height=128;c.getContext('2d').drawImage(v,0,0,128,128);lip.refImage=c.toDataURL('image/jpeg',.85);updateFaceReferenceLabel();window.dispatchEvent(new Event('studio-face-ref'));}
$('trackVideo').addEventListener('loadeddata',()=>{if(lip.track&&!lip.refImage&&lip.refFrame===0)captureFaceReference();});
$('useFaceReference').onclick=()=>{
  if(!lip.track)return;
  const frame=mouthFrame();
  if(frame!==lip.refFrame){
    window.dispatchEvent(new Event('studio-lip-changed'));
    lip.refFrame=frame;
    lip.repaired=null;
    $('lipCompare').hidden=true;
  }
  seekFrame($('trackVideo'),(frame+.5)/24).then(captureFaceReference).catch(e=>lipMsg(e.message));
  lipMsg('Face reference selected. Choose a clear view of the same speaker, then render.');
};
function lipDenoiseValue(){return Number($('lipDenoise').value);}
function updateLipDenoiseLabel(){const v=lipDenoiseValue(),n=6*v,lo=Math.floor(n),steps=Math.abs(n-lo-0.5)<1e-8?(lo%2?lo+1:lo):Math.round(n);$('lipDenoiseValue').textContent=`${v.toFixed(2)} · ${steps} of 6 steps`;}
$('lipDenoise').addEventListener('input',()=>{updateLipDenoiseLabel();window.dispatchEvent(new Event('studio-lip-changed'));lip.repaired=null;$('lipCompare').hidden=true;});
$('faceColorMatch').addEventListener('input',()=>{$('faceColorMatchValue').textContent=Number($('faceColorMatch').value).toFixed(2);window.dispatchEvent(new Event('studio-lip-changed'));lip.repaired=null;$('lipCompare').hidden=true;});
function maskFingerprint(){return JSON.stringify({mask:lip.mask,...(lip.pins.length?{pins:lip.pins}:{}),softness:Number($('maskSoftness').value),denoise:lipDenoiseValue(),colorMatch:Number($('faceColorMatch').value)});}
$('maskSoftness').addEventListener('input',()=>{$('maskSoftnessValue').textContent=$('maskSoftness').value+' px';window.dispatchEvent(new Event('studio-lip-changed'));lip.repaired=null;$('lipCompare').hidden=true;});
async function maskBlob(){const c=document.createElement('canvas');c.width=c.height=512;const x=c.getContext('2d');x.fillStyle='#000';x.fillRect(0,0,512,512);const m=lip.mask;x.filter=`blur(${Number($('maskSoftness').value)}px)`;x.fillStyle='#fff';x.beginPath();x.ellipse((m.x1+m.x2)/2,(m.y1+m.y2)/2,Math.abs(m.x2-m.x1)/2,Math.abs(m.y2-m.y1)/2,0,0,Math.PI*2);x.fill();return new Promise(resolve=>c.toBlob(resolve,'image/png'));}
async function selectedAudio(r,padForH3){if(state.chosen===null||!state.takes[state.chosen])throw Error('Select an audio take first.');const a=await audioContext.decodeAudioData((await state.takes[state.chosen].blob.arrayBuffer()).slice(0)),offset=Math.max(0,Number($('takeOffset').value)||0),dur=r.end-r.start;const sr=audioContext.sampleRate,lead=padForH3?r.start-r.clipStart:0,seconds=padForH3?r.frames/24+.1:dur,out=audioContext.createBuffer(Math.min(2,a.numberOfChannels),Math.ceil(seconds*sr),sr);for(let c=0;c<out.numberOfChannels;c++){let d=out.getChannelData(c),src=a.getChannelData(c);for(let i=Math.ceil(lead*sr);i<Math.min(d.length,Math.ceil((lead+dur)*sr));i++){const pos=(offset+i/sr-lead)*a.sampleRate,j=Math.floor(pos),t=pos-j;d[i]=(src[j]||0)*(1-t)+(src[Math.min(j+1,src.length-1)]||0)*t;}}return out;}
async function fullMixedAudio(r){const take=await selectedAudio(r,false),src=state.buffer,sr=src.sampleRate,out=audioContext.createBuffer(src.numberOfChannels,src.length,sr),start=Math.round(r.start*sr),end=Math.min(src.length,Math.round(r.end*sr)),len=end-start,fade=Math.min(Math.round(clamp(Number($('fade').value)||0,0,1000)/1000*sr),Math.floor(len/2));for(let c=0;c<src.numberOfChannels;c++){const data=src.getChannelData(c),d=out.getChannelData(c),t=take.getChannelData(Math.min(c,take.numberOfChannels-1));d.set(data);for(let j=0;j<len;j++){const pos=j*take.sampleRate/sr,i=Math.floor(pos),f=pos-i,v=(t[i]||0)*(1-f)+(t[Math.min(i+1,t.length-1)]||0)*f,g=fade?Math.min(1,j/fade,(len-1-j)/fade):1;d[start+j]=data[start+j]*(1-g)+v*g;}}return out;}
function lipInputs() {
  const range=lipRange(), track=lip.track;
  if (!track || track.source!==state.sourceFile || track.key!==lipKey(range))
    throw Error('The passage or speaker changed. Track the face again.');
  const visible = range.frames - range.pad;
  if (lip.refFrame>=visible || lip.pins.some(pin=>pin.frame>=visible))
    throw Error('A reference or mouth pin lies outside this passage. Track the face again.');
  if (!lip.mask || lip.maskDrag) throw Error('Finish drawing the mouth mask on the tracked face first.');
  if (tracksOn() && passageClash(range.start,range.end,'voices',turnAtSelection()))
    throw Error('This overlaps a voice passage. Open that passage first.');
  const keepSourceAudio=sourceMode(), guide=keepSourceAudio ? sourceSettings() : null;
  const chosen=keepSourceAudio ? null : state.chosen;
  const takeIdentity=keepSourceAudio ? null : state.takes[chosen];
  if (!keepSourceAudio && !takeIdentity) throw Error('Select an audio take first.');
  return {trackKey:track.key, profile:reviewProfile(), range, keepSourceAudio, guide, chosen, takeIdentity, refFrame:lip.refFrame,
    maskKey:maskFingerprint(), offset:keepSourceAudio?0:Number($('takeOffset').value)||0,
    words:$('prompt').value.trim(),language:$('language').value.trim(),sourceName:track.sourceName};
}

function verifyLipInputs(job) {
  const now=lipInputs();
  const keys=['sourceName','keepSourceAudio','refFrame','maskKey','chosen','takeIdentity','offset','words','language'];
  if (job.range?.start!==now.range.start || job.range?.end!==now.range.end ||
      (job.trackKey && job.trackKey!==lip.track.key) || keys.some(key=>job[key]!==now[key]) || JSON.stringify(job.guide)!==JSON.stringify(now.guide))
    throw Error('The selection, guide or take changed. Render again.');
}

async function makeLipGraph(job) {
  const {range:r, guide, refFrame, words, language}=job;
  const g=await(await api('/audio-retake/lip_preset.json')).json();
  verifyLipInputs(job);
  applyModelSettings(g);
  g['80']=sourceNode(lip.track.sourcePath,r);
  g['81']=trackerNode(r);
  padLipVideo(g,r);
  g['90'].inputs.mask_dilation=2;
  g['90'].inputs.feather=Number($('maskSoftness').value);
  g['90'].inputs.colour_match=Number($('faceColorMatch').value);
  g['94']={class_type:'SplitSigmasDenoise',inputs:{sigmas:['4',2],denoise:lipDenoiseValue()}};
  g['14'].inputs.sigmas=['94',1];
  g['93']={class_type:'ImageFromBatch',inputs:{image:['81',0],batch_index:refFrame,length:1}};
  g['11'].inputs['ref_images.ref_image_0']=['93',0];
  g['11'].inputs.prompt=`subject_definitions:
<Subject 1> is the speaker in <Picture 1>; the image defines their facial identity and appearance.

summary:
[reference generation] <Subject 1> speaks with natural lip movements, retaining the appearance in <Picture 1> and the original shot's movement.

retention_analysis:
<Subject 1> (appears in [Shot 1]): fully_preserved - keep the face, skin tone, facial proportions and distinctive features from <Picture 1>. The mouth moves to articulate the speech.

detailed_description:
[Shot 1] <Subject 1> (S1) speaks with mouth movements synchronized to the supplied speech${words?`: <d>${language?'['+language+'] ':''}${words}</d>`:''}. Preserve the face, pose, lighting, and expression of the original shot.

overall_soundscape:
One speaker talks naturally.

non_diegetic_music:
N/A`;
  if(job.profile==='singing') {
    g['11'].inputs.prompt=g['11'].inputs.prompt.replace('speaks with natural lip movements','sings with natural lip movements')
      .replace('articulate the speech','articulate the lyrics')
      .replace('speaks with mouth movements synchronized to the supplied speech','sings in time with the supplied vocal, sustaining vowels through long notes and breathing between phrases')
      .replace('One speaker talks naturally.','One singer follows the supplied performance.');
  } else if(job.profile==='animation') {
    g['11'].inputs.prompt+='\nPreserve the animated character design, palette, line work and expression. Use clear drawn mouth shapes in time with the voice.';
  }
  g['92'].inputs.filename_prefix='AudioRepairStudio/lip_repair';
  const audio=guide ? sourceAudio(r,guide) : await selectedAudio(r,true);
  async function sendAudio(buffer) {
    return 'AudioRepairStudio/'+await uploadStudio(wav(buffer),'lip_audio_'+crypto.randomUUID()+'.wav');
  }
  g['83'].inputs.audio=await sendAudio(audio);
  if (guide && (guide.ms || guide.voices)) {
    // Listen to the unshifted mix in the repair preview, even if a different
    // guide went to H3. The final export reads the real source stream directly.
    const preview=guideWindow(state.buffer,r,0,(...args)=>audioContext.createBuffer(...args));
    g['96']={class_type:'LoadAudio',inputs:{audio:await sendAudio(preview)}};
    g['91'].inputs.audio=['96',0];
  }
  if (!mouthGraph(g,r)) {
    g['85'].inputs.image='AudioRepairStudio/'+await uploadStudio(await maskBlob(),'lip_mask_'+crypto.randomUUID()+'.png');
  }
  return g;
}

$('lipRender').onclick=async(fromBatch)=>{
  if($('lipRender').disabled || (batch.running && fromBatch!==batch))return;
  try {
    $('lipRender').disabled=true;
    if(jointMode())return await renderJoint();
    const track=lip.track, turn=turnAtSelection(), stem=tracks.stem, job=lipInputs();
    if(cutInside(scanView.data?.cuts||[],job.range.start,job.range.end))
      throw Error('This selection crosses a detected shot change. End at the cut or clear the review after checking.');
    lipMsg('Preparing the audio guide and mouth mask…');
    const graph=await makeLipGraph(job);
    verifyLipInputs(job);
    if(track!==lip.track || turn!==turnAtSelection() || stem!==tracks.stem || job.profile!==reviewProfile())
      throw Error('The active passage, profile or face changed. Render again.');
    await renderLipVariants(job,graph);
  } catch(e) { lipMsg(e.message); }
  finally { $('lipRender').disabled=false; }
};

$('downloadLipGraph').onclick=()=>{if(!lip.repaired?.graph)return;download(new Blob([JSON.stringify(lip.repaired.graph,null,2)],{type:'application/json'}),'lip-repair-api-workflow.json');};
$('comparePlay').onclick=async()=>{if(!lip.repaired)return;const r=lip.repaired.range,a=$('compareOriginal'),b=$('compareRepaired');try{await Promise.all([seekFrame(a,r.start),seekFrame(b,r.start-r.clipStart)]);a.muted=true;b.muted=false;await Promise.all([a.play(),b.play()]);a.ontimeupdate=()=>{if(a.currentTime>=r.end){a.pause();b.pause();}};}catch(e){lipMsg(e.message);}};
$('lipExport').onclick=async()=>{
  try {
    $('lipExport').disabled=true;
    const job=lip.repaired;
    if(!job)throw Error('Render the repair first.');
    if(job.joint)return await exportJoint();
    // Repairs saved by older versions do not have a guide or prompt snapshot.
    if(job.keepSourceAudio===undefined) {
      const current=lipInputs();
      verifyLipInputs({...current,...job});
    } else verifyLipInputs(job);
    if(tracksOn() && !job.keepSourceAudio)return await exportTracks();
    const r=job.range, file=state.sourceFile, fade=$('fade').value, track=lip.track;
    function checkExport() {
      if (file!==state.sourceFile || job!==lip.repaired || track!==lip.track ||
          (!job.keepSourceAudio && fade!==$('fade').value))
        throw Error('The active repair changed. Open the intended passage and export again.');
      if(job.keepSourceAudio!==undefined)verifyLipInputs(job);
    }
    const args={source:lip.track.sourceName,repair:job.file.filename,start:r.start,end:r.end,
      clipStart:r.clipStart,matchColors:$('matchColors').checked};
    if(job.keepSourceAudio) {
      args.keepSourceAudio=true;
      lipMsg('Exporting the picture repair with the original soundtrack…');
    } else {
      lipMsg('Mixing the audio and exporting the full video…');
      const mixed=await fullMixedAudio(r);
      checkExport();
      args.audio=await uploadStudio(wav(mixed),'full_audio_'+crypto.randomUUID()+'.wav');
    }
    checkExport();
    const response=await(await api('/studio/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(args)})).json();
    checkExport();
    const a=document.createElement('a');
    a.href=response.url;
    a.download='lip-sync-repaired.mp4';
    a.click();
    lipMsg('Full video exported. Review the result, especially the mask and transitions.');
  } catch(e) { lipMsg(e.message); }
  finally { $('lipExport').disabled=false; }
};

$('lipDetector').addEventListener('change',()=>{window.dispatchEvent(new Event('studio-lip-changed'));lip.track=null;lip.repaired=null;$('trackArea').hidden=true;$('lipCompare').hidden=true;lipMsg('Detector changed. Track the selected face again.');});
