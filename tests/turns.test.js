'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const vm=require('node:vm');
const {randomUUID}=require('node:crypto');

// Load the real UI handlers. Only the DOM, browser media and ComfyUI are stubs.
function studio(){
  const noop=()=>{},ui=new Map(),window=new EventTarget();
  function element(){
    return Object.assign(new EventTarget(),{
      value:'',children:[],files:[],style:{setProperty:noop},classList:{toggle:noop,remove:noop},
      append(...nodes){this.children.push(...nodes);},
      replaceChildren(...nodes){this.children=nodes;},
      querySelector:element,querySelectorAll:()=>[element(),element(),element()],setAttribute:noop
    });
  }
  const $=id=>{if(!ui.has(id))ui.set(id,element());return ui.get(id);};
  const state={sourceFile:{name:'same.mp4'},sourceUrl:'blob:source',buffer:{duration:12},takes:[],chosen:null,start:1,end:2};
  const lip={variants:[],pins:[],refFrame:0,track:null};
  const ctx=vm.createContext({
    $,state,lip,window,Event,structuredClone,crypto:{randomUUID},URL,Blob,retakeModelDefs:[{id:'retakeUnet'}],
    document:{createElement:element,querySelectorAll:()=>[]},video:element(),
    audioContext:{createGain:()=>({connect:noop})},DataTransfer:class{files=[]},
    clamp:(x,a,b)=>Math.max(a,Math.min(x,b)),fmt:String,
    updateFaceReferenceLabel:noop,renderTakes:noop,updateVoiceRefPreview:noop,
    refreshPrompt:noop,updateLipDenoiseLabel:noop,syncSourcePanel:noop,readRange:noop,
    syncSelection:()=>window.dispatchEvent(new Event('studio-selection-changed')),
    sourceMode:()=>$('repairMode').value==='source',lipDenoiseValue:()=>Number($('lipDenoise').value),
    drawMask:noop,maskFingerprint:()=>'fixed',lipMsg:s=>{$('lipStatus').textContent=s;},
    lipRange:()=>({start:state.start,end:state.end,clipStart:state.start,frames:124}),
    queueLipGraph:async()=>({97:{audio:[{filename:'take.flac'}]}}),
    videoFile:()=>({filename:'take.mp4'}),fetchComfyFile:async()=>new Blob(['dummy']),
    setTimeout:noop,clearTimeout:noop
  });
  for(const name of ['joint.js','turns.js']){
    vm.runInContext(readFileSync(join(__dirname,'..','web',name),'utf8'),ctx,{filename:name});
  }
  vm.runInContext('Object.assign(globalThis,{dialogue,tracks,batch})',ctx);
  ctx.jointGraph=async()=>({graph:{13:{inputs:{}}},sourceName:'same.mp4'});
  $('repairMode').value='voice';
  $('prompt').value='hello';
  $('jointCount').value='2';
  $('lipRender').onclick=async()=>{try{await ctx.renderJoint();}catch(e){ctx.lipMsg(e.message);}};
  ctx.turn=(id,start)=>({id,start,end:start+1,source:state.sourceFile,mode:'voice',speaker:id,fields:{prompt:'hello'}});
  return ctx;
}

test('opening another completed turn cannot assign the previous variations to it',async()=>{
  const s=studio(),a=s.turn('A',1),b=s.turn('B',5);
  s.dialogue.turns.push(a,b);
  s.openTurn(b);await s.renderJoint();
  const saved=b.repaired;
  s.openTurn(a);await s.renderJoint();
  const oldRadio=s.$('jointVariants').children[1].children[0];
  s.openTurn(b);
  assert.equal(s.$('jointVariants').hidden,true);
  assert.equal(s.$('jointVariants').children.length,0);
  oldRadio.onchange();
  assert.equal(b.repaired,saved);
  assert.equal(s.lip.repaired.range.start,5);
});

test('source, mode, selection and turn changes reject late results at every async step',async()=>{
  for(const operation of ['jointGraph','queueLipGraph','fetchComfyFile']){
    for(const action of ['source','mode','selection','turn']){
      const s=studio(),a=s.turn('A',1),b=s.turn('B',5);
      s.dialogue.turns.push(a,b);s.openTurn(a);
      const original=s[operation];
      let once=true;
      s[operation]=async(...args)=>{
        const result=await original(...args);
        if(once){
          once=false;
          if(action==='source'){s.state.sourceFile={name:'same.mp4'};s.window.dispatchEvent(new Event('studio-source-changed'));}
          if(action==='mode')s.setRepairMode('offscreen');
          if(action==='selection'){s.state.end=3;s.syncSelection();}
          if(action==='turn'){s.openTurn(b);s.openTurn(a);}
        }
        return result;
      };
      await assert.rejects(s.renderJoint(),/changed/,operation+' '+action);
      assert.equal(s.lip.variants.length,0);
      assert.ok(!a.repaired&&!b.repaired);
    }
  }
});

test('a late source upload is never cached against another file',async()=>{
  const s=studio();
  s.extFor=()=>'.mp4';
  s.uploadStudio=async()=>{s.state.sourceFile={name:'new.mp4'};return 'old.mp4';};
  s.localInputPath=async name=>name;
  await assert.rejects(s.jointSource(),/source changed/);
  assert.ok(!s.lip.upload);
});

test('auto-creating a track passage still accepts the second variation',async()=>{
  const s=studio();
  s.tracks.stem=new Blob(['voices']);
  await s.renderJoint();
  assert.equal(s.dialogue.turns.length,1);
  assert.equal(s.lip.variants.length,2);
  s.$('jointVariants').children[1].children[0].onchange();
  assert.equal(s.dialogue.turns[0].repaired,s.lip.variants[1]);
});

test('a later word match wins only until the user picks a variation',async()=>{
  for(const manual of ['none','current','other']){
    const s=studio(),turn=s.turn('A',1);
    s.dialogue.turns.push(turn);s.openTurn(turn);
    s.$('jointCount').value='3';
    const queue=s.queueLipGraph;
    let calls=0;
    s.queueLipGraph=async()=>{
      const last=++calls===3;
      if(last){
        const rows=s.$('jointVariants').children;
        if(manual==='current')rows[0].children[0].onclick();
        if(manual==='other')rows[1].children[0].onchange();
      }
      const transcript=[JSON.stringify([{word:last?'hello':'different'}])];
      return {...await queue(),t2:{transcript}};
    };
    await s.renderJoint();
    assert.equal(s.lip.variants[0].seed,2);
    assert.equal(s.lip.repaired.seed,{none:2,current:0,other:1}[manual]);
    assert.equal(turn.repaired,s.lip.repaired);
    assert.equal(s.$('jointVariants').children.filter(row=>row.children[0].checked).length,1);
  }
});

test('an edit during a queued variation disarms previously offered choices',async()=>{
  for(const id of ['prompt','language','acting','jointVoice','voiceRef','referenceUse',
    'jointFeather','freeActing','keepBed','retakeUnet']){
    const s=studio(),turn=s.turn('A',1);
    s.dialogue.turns.push(turn);s.openTurn(turn);
    s.$('voiceRef').files=[new Blob(['A'])];
    s.$('jointCount').value='5';
    const queue=s.queueLipGraph;
    let calls=0,stale;
    s.queueLipGraph=async()=>{
      if(++calls===3){
        stale=s.$('jointVariants').children[0].children[0];
        const control=s.$(id);
        if(id==='voiceRef')control.files=[new Blob(['B'])];
        else if(['freeActing','keepBed'].includes(id))control.checked=true;
        else control.value='42';
        // Check a programmatic edit as well as a browser input event.
        if(id!=='language')control.dispatchEvent(new Event('input'));
      }
      return queue();
    };
    await assert.rejects(s.renderJoint(),/changed/,id);
    assert.equal(calls,3);
    stale.onchange();
    assert.equal(s.lip.variants.length,0,id);
    assert.equal(turn.repaired,null,id);
    assert.equal(s.lip.repaired,null,id);
  }
});

test('mix controls and unrelated text leave the selected sound effect intact',async()=>{
  const s=studio();
  s.$('repairMode').value='sfx';
  await s.renderJoint();
  const chosen=s.lip.repaired;
  for(const id of ['prompt','language','jointGainDb','matchLevel']){
    s.$(id).value='3';
    s.$(id).dispatchEvent(new Event('input'));
  }
  assert.equal(s.lip.repaired,chosen);
  assert.equal(s.lip.variants.length,2);
  s.$('sfxPrompt').value='rain';
  s.$('sfxPrompt').dispatchEvent(new Event('input'));
  assert.equal(s.lip.repaired,null);
  assert.equal(s.lip.variants.length,0);
});

test('batch rendering continues past a failed turn, stops on a source switch',async()=>{
  for(const swap of [false,true]){
    const s=studio(),a=s.turn('A',1),b=s.turn('B',5);
    s.dialogue.turns.push(a,b);
    const original=s.queueLipGraph;
    let calls=0;
    s.queueLipGraph=async()=>{
      if(++calls===1){
        if(!swap)throw Error('Failed to render A');
        s.state.sourceFile={name:'different.mp4'};
        s.window.dispatchEvent(new Event('studio-source-changed'));
      }
      return original();
    };
    await s.$('renderTurns').onclick();
    assert.ok(!a.repaired);
    assert.equal(calls,swap?1:3);
    assert.equal(b.repaired?.range.start,swap?undefined:5);
    assert.equal(s.batch.running,false);
  }
});

test('mouth controls survive an unrendered turn switch and the project save path',async()=>{
  const s=studio(),a=s.turn('A',1),b=s.turn('B',5);
  a.mode='source';
  s.dialogue.turns.push(a,b);
  s.openTurn(a);
  s.lip.track=a.track={blob:new Blob(),markedBlob:new Blob()};
  s.lip.mask={x1:80,y1:90,x2:110,y2:115};
  s.$('lipDenoise').value='.85';
  s.$('maskSoftness').value='0';
  s.$('faceColorMatch').value='0';
  s.openTurn(b);
  assert.equal(s.$('lipDenoise').value,.6);
  s.openTurn(a);
  assert.equal(s.$('lipDenoise').value,.85);
  assert.equal(s.$('maskSoftness').value,0);
  assert.equal(s.$('faceColorMatch').value,0);
  s.$('maskSoftness').value='17';
  s.transcript={words:[]};
  s.indexedDB={open:()=>({})};
  vm.runInContext(readFileSync(join(__dirname,'..','web','project.js'),'utf8'),s);
  let saved;
  s.projectAccess=async(mode,f)=>f({put:data=>{saved=structuredClone(data);}});
  await s.saveProject();
  const restored=s.reviveTurn(saved.turns[0],s.state.sourceFile);
  assert.equal(restored.denoise,.85);
  assert.equal(restored.softness,17);
  assert.equal(restored.colorMatch,0);
  assert.equal(restored.mask.x1,80);
  assert.equal(restored.repaired,null);
});

function exportStudio(){
  const s=studio();
  for(const [name,start] of [['A',1],['B',5]]){
    const t=s.turn(name,start);
    t.repaired={sourceName:name+'.mp4',joint:new Blob(),file:{filename:name+'-repair.mp4'},
      range:{start,end:start+1,clipStart:start,frames:124,feather:0}};
    s.dialogue.turns.push(t);
  }
  s.openTurn(s.dialogue.turns[0]);
  s.copyBuffer=()=>({});
  s.jointMixInto=async()=>{};
  s.wav=()=>new Blob();
  s.uploadStudio=async()=>'mix.wav';
  s.requests=[];
  s.downloads=[];
  const element=s.document.createElement;
  s.document.createElement=name=>name==='a'?{click(){s.downloads.push(this.download);}}:element();
  s.api=async(path,args)=>{
    s.requests.push(JSON.parse(args.body));
    return {json:async()=>({url:'/result'})};
  };
  return s;
}

test('opening B while exporting A cannot combine B’s picture with A’s retake',async()=>{
  const s=exportStudio();
  s.uploadStudio=async()=>{s.openTurn(s.dialogue.turns[1]);return 'A.wav';};
  await s.exportJoint();
  assert.equal(s.requests[0].source,'A.mp4');
  assert.equal(s.requests[0].repair,'A-repair.mp4');
  assert.equal(s.requests[0].audio,'A.wav');
  assert.equal(s.requests[0].start,1);
  assert.equal(s.downloads.length,1);
});

test('switching files while exporting a single turn, dialogue or track mix stops delivery',async()=>{
  for(const method of ['single','dialogue','tracks']){
    const s=exportStudio();
    const swap=async()=>{s.state.sourceFile={name:'same.mp4'};return 'mix.wav';};
    s.uploadStudio=swap;
    if(method==='single')await assert.rejects(s.exportJoint(),/source changed/);
    if(method==='dialogue'){
      await s.$('exportTurns').onclick();
      assert.match(s.$('turnStatus').textContent,/source changed/);
    }
    if(method==='tracks'){
      s.tracks.stem=new Blob();
      s.placeTurns=swap;
      await s.exportTracks();
      assert.match(s.$('tracksStatus').textContent,/source changed/);
    }
    assert.equal(s.requests.length,0);
    assert.equal(s.downloads.length,0);
  }
});

test('completed turns export together, and a modified repair cannot replace a queued picture',async()=>{
  for(const change of [false,true]){
    const s=exportStudio();
    s.uploadStudio=async()=>{
      if(change)s.dialogue.turns[0].repaired=null;
      return 'mix.wav';
    };
    await s.$('exportTurns').onclick();
    if(change){
      assert.match(s.$('turnStatus').textContent,/repairs changed/);
      assert.equal(s.requests.length,0);
    }else{
      assert.deepEqual(s.requests[0].turns.map(t=>t.repair),['A-repair.mp4','B-repair.mp4']);
      assert.equal(s.downloads.length,1);
    }
  }
});

test('a picture-only dialogue keeps original audio without uploading a replacement',async()=>{
  const s=exportStudio();
  for(const t of s.dialogue.turns){
    t.mode='source';
    t.track={sourceName:'same.mp4'};
    t.repaired={sourceName:'same.mp4',file:t.repaired.file,range:t.repaired.range,keepSourceAudio:true};
  }
  s.uploadStudio=async()=>assert.fail('Unnecessary audio upload');
  await s.$('exportTurns').onclick();
  assert.equal(s.requests[0].keepSourceAudio,true);
  assert.equal(s.requests[0].audio,undefined);
  assert.equal(s.downloads.length,1);
});
