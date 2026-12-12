'use strict';
// Analysis never modifies a turn, marker, guide or export without a click.
const scanView={version:0, data:null, current:null, busy:false, stop:false};
const reviewProfile=()=>$('reviewMode').value;
const profileHints={
  dialogue:'Detect shot changes and speech. On clear lines, suggest a face and estimate the sound correction. A face suggestion is not a voice identity.',
  singing:'Leave room for breaths and sustained notes. Split tracks first to protect the isolated original Voices. Mark one singer before checking timing.',
  animation:'Mark cuts and suggest passages. Choose the character, mouth and take by eye. Face and timing guesses are off.'
};
const scanFlags={
  cut_in_line:'Cut during line',transition:'Transition',too_short:'Brief sound',split_manually:'Split manually',
  uncertain_edges:'Check edges',mixed_audio:'Music in mix',sustained_voice:'Protect note',manual:'Manual'
};
function scanMatches(line,start,end){
  return !!line && Math.abs(line.start-start)<.001 && Math.abs(line.end-end)<.001;
}
function cutInside(cuts,start,end){return cuts.find(c=>c>start+.001 && c<end-.001);}
function reviewOffset(result){
  return result?.score?.valid && Number.isFinite(result.score.correction_ms)?result.score.correction_ms:null;
}
function issue(line){
  const offset=reviewOffset(line.result);
  return line.flags.length>0 || (!!line.result && (offset===null || Math.abs(offset)>=80));
}
function faceLabel(r){
  return ({left:'Left',right:'Right',single:'One face',manual:'Marked face'})[r?.side] || (r?.point?'Face found':'Unassigned');
}
function correctionLabel(r){
  const ms=reviewOffset(r);
  return ms===null?'Uncertain':(ms>0?'+':'')+ms+' ms';
}
function reviewMessage(s){$('reviewStatus').textContent=s;}
function markRange(layer,kind,t,end=t){
  if(!state.buffer?.duration)return;
  const x=document.createElement('span');
  x.className=kind;
  x.style.left=clamp(t/state.buffer.duration*100,0,100)+'%';
  if(end>t)x.style.width=((end-t)/state.buffer.duration*100)+'%';
  layer.append(x);
}
function focusLine(line){
  if(!state.buffer)return;
  video.pause();
  state.stopAt=null;
  state.start=+line.start.toFixed(3);
  state.end=+line.end.toFixed(3);
  syncSelection();
  video.currentTime=state.start;
  const wrap=$('waveScroll');
  wrap.scrollLeft=state.start/state.buffer.duration*wrap.scrollWidth-wrap.clientWidth*.2;
}
function showReview(){
  const data=scanView.data, layer=$('reviewMarks'), list=$('reviewList');
  layer.replaceChildren();
  $('reviewClear').hidden=!data&&!scanView.current;
  $('reviewResults').hidden=!data;
  if(data){
    for(const c of data.cuts)markRange(layer,'scan-cut',c);
    for(const [a,b] of data.transitions)markRange(layer,'scan-fade',a,b);
    for(const [a,b] of data.protected)markRange(layer,'scan-hold',a,b);
    const top=list.scrollTop, rows=[];
    for(const line of data.lines){
      const alert=issue(line);
      markRange(layer,alert?'scan-issue':'scan-line',line.start,line.end);
      if($('issuesOnly').checked&&!alert)continue;
      const b=document.createElement('button');
      b.type='button';
      b.className=alert?'review-issue':'';
      b.setAttribute('aria-pressed',String(scanMatches(line,state.start,state.end)));
      const info=[fmt(line.start)+' – '+fmt(line.end),...line.flags.map(k=>scanFlags[k]||k)];
      if(line.result)info.push(faceLabel(line.result),correctionLabel(line.result));
      b.textContent=info.join('  ·  ');
      b.title=line.result?.reason||'Select this passage';
      b.onclick=()=>focusLine(line);
      rows.push(b);
    }
    list.replaceChildren(...rows);
    if(!rows.length)list.textContent='No matching lines. You can still select a passage by hand.';
    list.scrollTop=top;
  }
  if(scanView.current)markRange(layer,issue(scanView.current)?'scan-issue':'scan-line',scanView.current.start,scanView.current.end);
  showReviewDetail();
}
function reviewLine(){
  return scanMatches(scanView.current,state.start,state.end)?scanView.current:
    scanView.data?.lines.find(l=>scanMatches(l,state.start,state.end));
}
function showReviewDetail(){
  const line=reviewLine(), r=line?.result;
  const cut=cutInside(scanView.data?.cuts||[],state.start,state.end);
  const text=[];
  if(cut)text.push('Shot change at '+fmt(cut)+'. End here before tracking.');
  if(scanView.data?.protected.some(([a,b])=>(state.start>a&&state.start<b)||(state.end>a&&state.end<b)))
    text.push('A selection edge may trim sustained vocals. Listen before rendering.');
  if(r){
    text.push(faceLabel(r)+'.');
    if(r.reason)text.push(r.reason);
    if(reviewOffset(r)!==null)text.push('Estimated audio correction '+correctionLabel(r)+'. Only shift the whole mix if everything is early or late.');
    else if(r.score?.reason&&r.score.reason!==r.reason)text.push(r.score.reason);
  }
  $('reviewDetail').hidden=!text.length;
  $('reviewSummary').textContent=text.join(' ');
  $('reviewFace').hidden=!!cut||!r?.point||r.side==='manual'||reviewProfile()==='animation';
  $('reviewTime').hidden=!!cut||reviewOffset(r)===null||!reviewOffset(r);
  $('reviewTrim').hidden=!cut;
}
async function reviewRequest(payload){
  return (await api('/studio/review',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})).json();
}
async function reviewWave(buffer,start=0,end=buffer.duration){
  // Use the unshifted audio people will actually hear, never the offset conditioning.
  const length=Math.max(1,Math.round((end-start)*16000));
  const ctx=new OfflineAudioContext(1,length,16000);
  const node=ctx.createBufferSource();
  node.buffer=buffer; node.connect(ctx.destination);node.start(0,start,end-start);
  return uploadStudio(wav(await ctx.startRendering()),'review_'+crypto.randomUUID()+'.wav');
}
function clearReview(){
  scanView.version++;
  Object.assign(scanView,{data:null,current:null,stop:false});
  $('issuesOnly').checked=false;
  $('reviewHelp').textContent=profileHints[reviewProfile()];
  reviewMessage('');
  showReview();
}
function checkPoint(start,end){
  if(!lip.point||lip.pickSource!==state.sourceFile||lip.pickStart!==start||lip.pickEnd!==end)return null;
  return [lip.point.x/video.videoWidth,lip.point.y/video.videoHeight];
}
async function runAnalysis(whole){
  if(scanView.busy)return;
  const mode=reviewProfile(),file=state.sourceFile,version=++scanView.version;
  const stem=mode==='singing'&&tracksOn()?tracks.lanes.voices.base:null;
  const alive=()=>version===scanView.version&&file===state.sourceFile;
  scanView.busy=true;scanView.stop=false;
  $('reviewScan').disabled=$('reviewCheck').disabled=true;
  $('reviewStop').hidden=!whole;
  try{
    if(!file?.type.startsWith('video/')||!video.videoWidth)throw Error('Open a video first.');
    readRange();
    const start=state.start,end=state.end,point=checkPoint(start,end);
    if(!whole){
      if(mode==='animation')throw Error('Animation uses manual review. Scan the video for cuts and passages.');
      if(end<=start || end-start>7.292)throw Error('Select one line of up to about seven seconds.');
      if(cutInside(scanView.data?.cuts||[],start,end))throw Error('Select a single shot to check timing.');
      if(mode==='singing'&&!point)throw Error('In Retake, choose the singer on this selection before measuring.');
    }
    reviewMessage(whole?'Reading the original video and checking shot boundaries…':'Checking the selected face and sound…');
    const source=await uploadStudio(file,'source_'+crypto.randomUUID()+extFor(file.name));
    if(!alive())return;
    if(!whole){
      const audio=stem?await reviewWave(stem,start,end):null;
      const {source:result}=await reviewRequest({action:'measure',source,start,end,mode,point,audio});
      if(!alive())return;
      if(!scanMatches({start,end},state.start,state.end)||JSON.stringify(point)!==JSON.stringify(checkPoint(start,end))){
        reviewMessage('The selection or target changed. Check this passage again.');return;
      }
      scanView.current={start,end,flags:[],result};
      const found=scanView.data?.lines.find(l=>scanMatches(l,start,end));
      if(found)found.result=result;
      showReview();reviewMessage('Selection checked. Times apply to this passage only.');
      return;
    }
    const audio=stem?await reviewWave(stem):null;
    const data=await reviewRequest({action:'scan',source,mode,audio});
    if(!alive())return;
    scanView.data=data;scanView.current=null;
    const info=data.cuts.length+' cuts · '+data.lines.length+' lines · '+data.method;
    const notes=[...data.warnings];
    if(mode!=='animation'){
      if(!data.yunet)notes.push('Install YuNet locally for face suggestions.');
      if(!data.syncnet)notes.push('Add syncnet_v2.model in models/syncnet for timing scores.');
    }
    showReview();
    if(mode==='dialogue'&&data.yunet){
      const todo=data.lines.filter(l=>l.end-l.start<=7.292 && l.end-l.start>=.4 && !l.flags.includes('transition'));
      for(let i=0;i<todo.length&&alive()&&!scanView.stop;i++){
        const l=todo[i];
        reviewMessage(info+' · Checking face and sound '+(i+1)+' / '+todo.length+'…');
        try{
          const answer=await reviewRequest({action:'measure',source,mode,start:l.start,end:l.end});
          if(!alive())return;
          if(!l.manualOverride)l.result=answer.source;
        }catch(e){notes.push('Face checks paused. '+e.message);break;}
        showReview();
      }
    }
    if(alive())reviewMessage([info,scanView.stop?'Stopped. Unchecked lines have no face label.':'',...notes].filter(Boolean).join(' · '));
  }catch(e){if(alive())reviewMessage(e.message);}
  finally{
    scanView.busy=false;
    $('reviewScan').disabled=$('reviewCheck').disabled=false;
    $('reviewStop').hidden=true;
  }
}
function bindReview(){
  $('reviewScan').onclick=()=>runAnalysis(true);
  $('reviewCheck').onclick=()=>runAnalysis(false);
  $('reviewStop').onclick=()=>{scanView.stop=true;reviewMessage('Stopping after the current check…');};
  $('issuesOnly').onchange=showReview;
  $('reviewClear').onclick=clearReview;
  $('reviewMode').onchange=()=>{
    clearReview();
    window.dispatchEvent(new Event('studio-review-profile'));
    window.dispatchEvent(new Event('studio-project-changed'));
  };
  $('reviewTrim').onclick=()=>{
    const cut=cutInside(scanView.data?.cuts||[],state.start,state.end);
    if(cut)focusLine({start:state.start,end:cut});
  };
  $('reviewTime').onclick=()=>{
    const ms=reviewOffset(reviewLine()?.result);
    if(ms===null)return;
    $('slipDrift').checked=false;
    $('slipDrift').dispatchEvent(new Event('change'));
    $('audioSlip').value=ms;
    $('audioSlip').dispatchEvent(new Event('input'));
    const panel=$('audioSlip').closest('details');
    panel.open=true;panel.scrollIntoView({block:'center'});
  };
  $('reviewFace').onclick=async()=>{
    const target=reviewLine(),point=target?.result?.point;
    if(!point)return;
    if(!['lip','source'].includes($('repairMode').value)){
      reviewMessage('Choose a lip repair mode in Retake first.');return;
    }
    try{
      const r=lipRange(),file=state.sourceFile;
      await seekFrame(video,Math.max(r.start,(r.skip+(r.holdFirst?1:0))/24));
      if(target!==reviewLine()||file!==state.sourceFile||jointMode())return;
      window.dispatchEvent(new Event('studio-lip-changed'));
      resetLipView();
      const c=$('speakerCanvas');
      c.width=video.videoWidth;c.height=video.videoHeight;
      lip.pickSource=file;lip.pickStart=r.start;lip.pickEnd=r.end;
      lip.point={x:Math.round(point[0]*c.width),y:Math.round(point[1]*c.height)};
      $('speakerArea').hidden=false;$('lipTrack').disabled=false;drawSpeaker();
      lipMsg('Suggested face marked. Click to correct it, then track the face.');
      c.scrollIntoView({block:'center'});
    }catch(e){reviewMessage(e.message);}
  };
  window.addEventListener('studio-target-changed',()=>{
    const line=scanView.data?.lines.find(l=>scanMatches(l,state.start,state.end));
    if(line){delete line.result;line.manualOverride=true;}
    scanView.current=null;
    showReview();
  });
  window.addEventListener('studio-source-changed',clearReview);
  window.addEventListener('studio-stem-ready',()=>{if(reviewProfile()==='singing')clearReview();});
  window.addEventListener('studio-selection-changed',()=>{
    if(scanView.data&&!state.dragging){
      const lines=scanView.data.lines.filter(l=>!$('issuesOnly').checked||issue(l));
      Array.from($('reviewList').children).forEach((el,i)=>el.setAttribute('aria-pressed',String(scanMatches(lines[i],state.start,state.end))));
    }
    showReviewDetail();
  });
  clearReview();
}
if(typeof module!=='undefined'&&module.exports)module.exports={issue,scanMatches,cutInside,reviewOffset};
else bindReview();
