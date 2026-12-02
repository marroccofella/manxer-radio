// Observe the public programme from its normal entry point. YouTube and the
// station both need the browser's real clock throughout the listening session.
const {chromium,devices}=require('playwright');
const assert=require('node:assert/strict');
async function verify(){
  const url=new URL(process.env.MANXER_PUBLIC_URL);
  assert.equal(url.protocol,'https:');
  const browser=await chromium.launch({channel:process.env.MANXER_TEST_BROWSER||'chrome',headless:true});
  try{
    const p=await browser.newPage({...devices['Pixel 7']});
    if(process.env.MANXER_ALLOW_YOUTUBE==='0'){
      await p.route(/https:\/\/[^/]*(?:youtube(?:-nocookie)?\.com|googlevideo\.com|ytimg\.com)\//,route=>route.abort());
    }
    await p.goto(url.href);
    await p.locator('#listen:enabled').click();
    const signal=()=>{const data=new Uint8Array(analyser.frequencyBinCount);analyser.getByteFrequencyData(data);return Math.max(...data)>10;};
    await p.waitForFunction(()=>speechClock?.id===status?.current?.id && status?.next?.kind==='music' && playback?.buffer);
    const [intro,song,news]=await p.evaluate(()=>{
      const i=status.lineup.findIndex(t=>t.id===status.current.id);
      return [status.current,status.next,status.lineup[(i+2)%status.lineup.length]];
    });
    await p.waitForFunction(signal);
    console.log('Single tap; heard presenter segment:',intro.title);
    await p.waitForFunction(id=>status?.current?.id===id,song.id,{timeout:(intro.duration+15)*1000});
    const wall=Date.now();let samples=0,previous=-1,maxPosition=0;
    while(Date.now()-wall<(song.duration+35)*1000){
      const state=await p.evaluate(()=>{
        return {id:status?.current?.id,held,details:studioStatus.textContent,events:[...document.querySelectorAll('#song-log li')].slice(0,4).map(li=>li.textContent),
          pos:masterStartedAt!==null ? context.currentTime-masterStartedAt : studioPlayer?.getCurrentTime?.()??musicPlayer?.currentTime??0,
          fallback:masterStartedAt!==null && !status.current.audioUrl,
          playing:masterStartedAt!==null ? context.state==='running' && gain.gain.value>0 && !!playback?.buffer :
            status.current.video ? studioPlayer?.getVideoData?.().video_id===status.current.video &&
              studioPlayer.getPlayerState()===1 && !studioPlayer.isMuted() && studioPlayer.getVolume()>0 :
              Boolean(musicPlayer&&!musicPlayer.paused)};
      });
      if(state.fallback) throw Error('Foreground switched to station edit: '+song.title+' · '+state.events.join(' | '));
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
