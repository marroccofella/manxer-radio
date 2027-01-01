import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import assert from 'node:assert/strict';
import test from 'node:test';
const html=readFileSync(new URL('player.html',import.meta.url),'utf8');
function slice(a,b){const i=html.indexOf(a),j=html.indexOf(b,i);assert.ok(i>0&&j>i);return html.slice(i,j);}
const code=slice('let stagedAudio=', 'let updateWatermark')+
  slice('async function introduceRecord(', 'async function streamMusic(')+
  slice('const HEADLINE_INTERVAL','let lastFullEdition=')+
  'Object.assign(globalThis,{playStudio,introduceRecord,resetMusic,endTopic,topicDelay,headlineBreak,setDue:n=>nextHeadlines=n})';
const song={id:'hit',artist:'Band',song:'Single',video:'yt',provider:'Studio',duration:200,
  presenterIntro:{id:'wrong'},following:'News',alternative:{id:'edit',original:true,artist:'Manxer Radio',song:'Harbour Lights',style:'piano pop'},
  alternativeLinks:{background:{id:'behind',lines:['background']},unavailable:{id:'blocked',lines:['unavailable']}}};
const d={current:song,offset:0,lineup:[{title:'News'},song],next:{id:'next'}};
function rig(hidden) {
  const nodes=[],els={},played=[],log=[];
  const elem=()=>({dataset:{},replaceChildren(...args){this.args=args;}});
  const document={hidden,createElement:elem,getElementById:id=>els[id]??=elem(),
    addEventListener:(_,f)=>document.hide=f,removeEventListener:()=>{document.hide=null;}};
  const box={nodes,els,log,played,document,performance:{now:()=>200},canvas:{parentElement:{}},
    stationOutput(body,delay,offset,ended,link){
      if(link)nodes.push({...link,at:delay});
      nodes.push({buffer:body,at:delay+(link?link.buffer.duration+.34:0),onended:ended});
    },
    studioTimer:0,studioSkip:0,studioStartup:0,studioPlayer:null,musicPlayer:null,session:8,listening:true,
    deck:{unMute(){},setVolume(){},pauseVideo(){},getPlaylist:()=>['yt'],playVideoAt:i=>played.push(i),getVideoData:()=>({video_id:'yt'})},
    showDeck(){},parkDeck(){},revealPlayer(){},deckBox:{},deckPriming:false,volume:{value:100},
    status:d,held:false,LOCKED:'background',cancelPrime:null,heardWithin:()=>true,steering:()=>false,
    gain:{},meta:elem(),source:elem(),current:elem(),companionWrap:elem(),musicNote:elem(),navigator:{},
    context:{currentTime:10,createBufferSource:()=>({connect(){},disconnect(){},start(time){nodes.push(this);this.at=time;},stop(){this.stopped=true;}})},
    logSong:(x,msg)=>log.push(msg),bufferFor:async t=>({...t,duration:5}),releaseBuffer(){},
    prepareMusicUpdate:()=>async()=>false,loadStudioAPI:async()=>{},startOf:(_,id)=>id,
    direct:(id,auto)=>box.directed=[id,auto],skipSong:()=>box.skipped=true,clearTimeout,setTimeout:()=>1};
  runInNewContext(code,box);return box;
}
const settle=()=>new Promise(r=>setImmediate(r));
test('hidden before intro uses named station edit and then next report',async()=>{
 const b=rig(true);await b.introduceRecord(d,0,8);await settle();
 assert.deepEqual(b.played,[]);
 assert.deepEqual(b.nodes.map(x=>x.buffer.id),['behind','edit']);
 assert.ok(b.nodes[1].at-b.nodes[0].at>5.3);
 assert.equal(b.current.textContent,'Harbour Lights');
 b.nodes[0].onended();b.nodes[1].onended();await settle();assert.deepEqual(b.directed,['next',true]);
});
test('foreground playlist, then hidden, late callbacks ignored and retry is offered',async()=>{
 const b=rig(false);await b.playStudio(d,0,8);
 assert.deepEqual(b.played,[0]);const h=b.deckHandlers;h.state({data:1});
 b.document.hidden=true;b.document.hide();h.error({data:150});h.state({data:0});await settle();
 assert.deepEqual(b.nodes.map(x=>x.buffer.id),['behind','edit']);
 b.document.hidden=false;const retry=b.els['song-skipped'].args[1];
 assert.equal(retry.textContent,'Try original');retry.onclick();assert.equal(b.directed[0],'hit');
 b.resetMusic();assert.equal(b.document.hide,null);assert.ok(b.els['song-skipped'].hidden);
});
test('visible refusal does not claim screen lock and stale buffers cannot restart playback',async()=>{
 const b=rig(false);await b.playStudio(d,0,8);b.deckHandlers.error({data:101});await settle();
 assert.deepEqual(b.nodes.map(x=>x.buffer.id),['blocked','edit']);
 const c=rig(true);c.playStudio(d,0,8);c.session++;await settle();assert.equal(c.nodes.length,0);
});
test('a half-hour check waits for a safe transition and a manual seek has no delay',()=>{
 const b=rig(false);b.setDue(1800000);
 assert.ok(!b.headlineBreak(d,1799999));assert.ok(b.headlineBreak(d,1800000));
 for(const next of [{kind:'music'},{bulletinHash:'job'}])assert.ok(!b.headlineBreak({next},1800001));
 b.endTopic({});assert.equal(b.topicDelay({}),.85);assert.equal(b.topicDelay({},5),0);
 b.performance.now=()=>1200;assert.equal(b.topicDelay({}),0);
});

test('older playlist or broken handover keeps sound, caption and retry',async()=>{
 for(const legacy of [true,false]) {
   const b=rig(true),t={...song};if(legacy)delete t.alternativeLinks;
   b.bufferFor=async x=>{if(x.id==='behind')throw Error('offline');return {...x,duration:5};};
   await b.playStudio({...d,current:t},0,8);await settle();
   assert.deepEqual(b.nodes.map(n=>n.buffer.id),['edit']);
   assert.equal(b.els['song-skipped'].hidden,false);
   assert.ok(!b.skipped);
 }
});

function nativeRig(){
  const el={currentTime:0,paused:true,ended:false,play(){this.paused=false;return Promise.resolve()},
    pause(){this.paused=true},hasAttribute(){return Boolean(this.src)},removeAttribute(){this.src=''},load(){}};
  let serial=0;
  const blobs=new Map();
  const box={musicPlayer:el,volume:{value:80,isConnected:false},session:1,listening:true,Blob,
    URL:{createObjectURL(blob){blobs.set(++serial,blob);return serial},revokeObjectURL(key){blobs.delete(key)}},
    document:{hidden:true,addEventListener(){}},window:{addEventListener(){}},context:{state:'suspended'},
    clearTimeout,setTimeout,blobs};
  runInNewContext(slice('let stationClip=null;', 'let stagedAudio=')+
    ';Object.assign(globalThis,{stationOutput,releaseStationClip})',box);
  return box;
}
const fixture=(length,n)=>({sampleRate:8000,numberOfChannels:1,length,duration:length/8000,
  getChannelData:()=>new Float32Array(length).fill(n)});
test('native speech clock survives Web Audio suspension, seek and stop invalidate old callbacks',async()=>{
  const b=nativeRig(),log=[],a=b.musicPlayer;
  b.stationOutput(fixture(8000,.125),.25,.5,()=>log.push('wrong'));
  const stale=a.onended;
  assert.equal(b.blobs.get(a.src).size,44+2*6000);
  b.session++;
  b.stationOutput(fixture(8000,.25),0,0,()=>log.push('current'));
  assert.equal(b.blobs.size,1);
  a.ended=true;stale();assert.deepEqual(log,[]);
  a.onended();assert.deepEqual(log,['current']);
  assert.equal(b.blobs.size,0);
  b.stationOutput(fixture(100,.2),0,0,()=>log.push('late'));
  const stopped=a.onended;b.listening=false;b.releaseStationClip();stopped();
  assert.deepEqual(log,['current']);assert.equal(b.blobs.size,0);
});
test('one WAV places the handover, gap and edit in order even with delayed callbacks',async()=>{
  const b=nativeRig(),log=[],a=b.musicPlayer;
  b.stationOutput(fixture(8000,.5),.25,0,()=>log.push('next'),
    {buffer:fixture(4000,.25),onended:()=>log.push('cue')});
  const wav=new DataView(await b.blobs.get(a.src).arrayBuffer());
  const sample=i=>wav.getInt16(44+2*i,true);
  assert.equal(sample(0),0);assert.equal(sample(2000),8192);
  assert.equal(sample(6000),0);assert.equal(sample(8720),16384);
  a.ended=true;a.onended();assert.deepEqual(log,['cue','next']);
  assert.equal(b.blobs.size,0);
});
