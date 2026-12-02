// Independent public-player acceptance. Only the initial scheduling time is controlled.
// After Listen Live, real media playback alone must carry this listener through the song.
const {chromium,devices}=require('playwright');
const assert=require('node:assert/strict');
async function verify(){
  const url=new URL(process.env.MANXER_PUBLIC_URL);
  assert.equal(url.protocol,'https:');
  const browser=await chromium.launch({channel:process.env.MANXER_TEST_BROWSER||'chrome',headless:true});
  try{
    const p=await browser.newPage({...devices['Pixel 7']});
    const manifest=await (await p.request.get(new URL('./radio/manifest.json?acceptance='+Date.now(),url).href)).json();
    const i=manifest.tracks.findIndex(t=>t.kind==='music');
    assert.ok(i>0);
    const [intro,song,news]=manifest.tracks.slice(i-1,i+2);
    assert.ok(!news.kind || news.kind==='news','Song must lead back to news');
    const start=manifest.epoch+manifest.tracks.slice(0,i-1).reduce((s,t)=>s+t.duration,0);
    if(process.env.MANXER_ALLOW_YOUTUBE==='0'){
      await p.route(/https:\/\/[^/]*(?:youtube(?:-nocookie)?\.com|googlevideo\.com|ytimg\.com)\//,route=>route.abort());
    }
    await p.clock.install({time:new Date(start*1000)});
    await p.goto(url.href);
    await p.locator('#listen:enabled').click();
    const signal=()=>{const data=new Uint8Array(analyser.frequencyBinCount);analyser.getByteFrequencyData(data);return Math.max(...data)>10;};
    await p.waitForFunction(id=>status?.current?.id===id,intro.id);
    await p.waitForFunction(signal);
    console.log('Single tap; heard presenter segment:',intro.title);
    await p.waitForFunction(id=>status?.current?.id===id,song.id,{timeout:(intro.duration+15)*1000});
    const wall=Date.now();let samples=0,previous=-1,maxPosition=0;
    while(Date.now()-wall<(song.duration+35)*1000){
      const state=await p.evaluate(()=>{
        return {id:status?.current?.id,held,details:studioStatus.textContent,
          pos:masterStartedAt!==null ? context.currentTime-masterStartedAt : studioPlayer?.getCurrentTime?.()??musicPlayer?.currentTime??0,
          fallback:masterStartedAt!==null && !status.current.audioUrl,
          playing:masterStartedAt!==null ? context.state==='running' && gain.gain.value>0 && !!playback?.buffer :
            status.current.video ? studioPlayer?.getVideoData?.().video_id===status.current.video &&
              studioPlayer.getPlayerState()===1 && !studioPlayer.isMuted() && studioPlayer.getVolume()>0 :
              Boolean(musicPlayer&&!musicPlayer.paused)};
      });
      if(state.fallback) throw Error('Foreground switched to station edit: '+song.title+' · '+state.details);
      if(state.held){assert.equal(state.id,song.id);throw Error('Full recording did not start: '+song.title+'. Player held the selection. '+state.details);}
      if(state.id!==song.id){assert.equal(state.id,news.id);break;}
      if(state.playing && state.pos>previous+.1){samples++;maxPosition=Math.max(maxPosition,state.pos);previous=state.pos;}
      await new Promise(r=>setTimeout(r,1200));
    }
    assert.ok(maxPosition>=song.duration-4 && samples>song.duration/2,'Complete original recording was not observed');
    await p.waitForFunction(id=>status?.current?.id===id,news.id);
    await p.waitForFunction(async id=>status.current.id===id && playback && playback.buffer===await bufferFor(status.current),news.id);
    await p.waitForFunction(signal);
    console.log('Full recording and return to news:',song.title,samples,maxPosition,news.title);
    await p.screenshot({path:'manxer-public-playback.png'});
  }finally{await browser.close();}
}
verify().catch(e=>{console.error(e.message);process.exitCode=1;});
