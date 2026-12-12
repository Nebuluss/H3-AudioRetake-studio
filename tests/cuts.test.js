'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {execFileSync,spawnSync}=require('node:child_process');
const {mkdtempSync,rmSync}=require('node:fs');
const {tmpdir}=require('node:os');
const {join}=require('node:path');
const {lipWindow,padLipVideo}=require('../web/sync.js');

const skip=spawnSync('ffmpeg',['-version']).status!==0 && 'Requires FFmpeg';
const ff=(args)=>execFileSync('ffmpeg',['-nostdin','-v','error',...args],{maxBuffer:4000000});

// Exercise the time seek, rate filter and cap used by VHS_LoadVideoFFmpegPath.
// The only acceptable decoded pictures are from the green middle shot.
function decode(file,start,end,duration) {
  const r=lipWindow(start,end,duration);
  const g={80:{inputs:{start_time:r.clipStart}},81:{inputs:{}}};
  padLipVideo(g,r);
  const {start_time:t,frame_load_cap:n}=g[80].inputs;
  const seek=t>4?['-ss',String(t-4),'-i',file,'-ss','4']:['-i',file,'-ss',String(t)];
  const data=ff([...seek,'-vf','fps=24','-an','-frames:v',String(n),
                 '-pix_fmt','rgb24','-f','rawvideo','-']);
  const bytes=64*64*3;
  assert.equal(data.length,n*bytes);
  for (let k=0;k<data.length;k+=bytes) {
    assert.ok(data[k+1]>200 && data[k]<50 && data[k+2]<50,'An adjacent shot entered the face crop');
  }
}

test('the 24 fps guide stays on one shot at fractional and VFR boundaries',{skip},t=>{
  const dir=mkdtempSync(join(tmpdir(),'retake-boundaries-'));
  t.after(()=>rmSync(dir,{recursive:true,force:true}));
  for (const [fps,a,b,vfr] of [[24,24,48,false],[25,1,24,false],[30,155,181,false],[24,24,48,true]]) {
    const file=join(dir,'shot-'+fps+(vfr?'-vfr':'')+'.mp4');
    const inputs=(colour,frames)=>['-f','lavfi','-i','color='+colour+':s=64x64:r='+fps+':d='+frames/fps];
    const select=vfr?",select='lt(n,24)+gte(n,48)+not(mod(n,2))'":'';
    ff([...inputs('red',a),...inputs('lime',b-a),...inputs('blue',fps),
        '-filter_complex','[0:v][1:v][2:v]concat=n=3:v=1:a=0'+select,
        '-fps_mode','vfr','-c:v','libx264',file]);
    decode(file,a/fps,b/fps,b/fps+1);
  }
});
