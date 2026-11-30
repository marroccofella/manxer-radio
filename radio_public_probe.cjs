// Run from an independent network against the deployed site, as an anonymous listener.
const {chromium, devices} = require('playwright');
const assert = require('node:assert/strict');

function audibleSpectrum() {
  const canvas = document.querySelector('#spectrum');
  const pixels = canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data;
  return pixels.some((value, index) => index % 4 === 3 && value > 0);
}

async function testPlayer() {
  const url = new URL(process.env.MANXER_PUBLIC_URL);
  assert.equal(url.protocol, 'https:');
  const browser = await chromium.launch({channel:process.env.MANXER_TEST_BROWSER || 'chrome', headless:true});
  try {
    const page = await browser.newPage({...devices['Pixel 7']});
    const errors = [];
    const downloaded = new Set();
    page.on('pageerror', error => errors.push(error.message));
    page.on('response', response => {
      if (response.ok() && /\.(wav|mp3|ogg|m4a)(?:\?|$)/i.test(response.url())) {
        downloaded.add(new URL(response.url()).hostname);
      }
    });
    const response = await page.goto(url.href, {waitUntil: 'domcontentloaded'});
    assert.equal(response.status(), 200);
    const listen = page.getByRole('button', {name: /^listen live$/i});
    await listen.click({timeout: 45000});
    const stop = page.getByRole('button', {name: /^stop listening$/i});
    await stop.waitFor();
    // Bars are drawn only from Web Audio's measured frequency bins.
    await page.waitForFunction(() => {
      const c = document.querySelector('#spectrum');
      return document.querySelector('#studio-status').textContent.startsWith('Playing from') ||
        c.getContext('2d').getImageData(0,0,c.width,c.height).data.some((v,i)=>i%4===3 && v>0);
    }, null, {timeout: 60000});
    assert.ok(downloaded.size, 'No successful audio response observed');
    const title = await page.locator('#current').innerText();
    await page.screenshot({path:'manxer-public-playback.png', fullPage:true});
    await stop.click();
    await listen.waitFor();
    await page.locator('#source-desk summary').click();
    await page.locator('#source-list a').first().waitFor();
    console.log('Public source index:',await page.locator('#source-count').innerText());
    // The first test used real time. Now exercise each concert through the public player
    // with its clock set inside that performance, without changing the broadcast for listeners.
    const manifest = await (await page.request.get(new URL('./radio/manifest.json', url).href)).json();
    let trackStart = manifest.epoch;
    const music = [];
    const providerResults = [];
    await page.clock.install();
    let spokenBulletin;
    for (const track of manifest.tracks) {
      const checkSpeech = !spokenBulletin && track.kind !== 'music' && track.citations?.length;
      if (track.kind === 'music' || checkSpeech) {
        await page.clock.setSystemTime(new Date((trackStart + Math.min(7, track.duration / 2)) * 1000));
        await listen.click();
        await page.waitForFunction(title => document.querySelector('#current').textContent === title, track.title);
        if (track.video) {
          const credit = await page.locator('#metadata').innerText();
          assert.ok(credit.includes(track.provider) && credit.includes(track.album));
          await page.waitForFunction(() => /Playing from|unavailable here/.test(document.querySelector('#studio-status').textContent), null,{timeout:30000});
          const result = await page.locator('#studio-status').innerText();
          if (result.startsWith('Playing from')) {
            const video = page.frameLocator('#studio-video iframe').locator('video');
            assert.ok(await video.evaluate(async el => {const t=el.currentTime;await new Promise(r=>setTimeout(r,1200));return !el.paused && el.currentTime>t;}));
          } else {
            await page.waitForFunction(audibleSpectrum,null,{timeout:10000});
          }
          providerResults.push({recording:track.title,result});
        } else await page.waitForFunction(audibleSpectrum, null, {timeout:60000});
        await stop.click();
        if (checkSpeech) spokenBulletin = track.title;
        else music.push(track.title);
      }
      trackStart += track.duration;
    }
    assert.ok(music.length >= 3, 'Expected a concert from each requested decade');
    assert.ok(spokenBulletin, 'Expected a spoken news report');
    assert.deepEqual(errors, []);
    // Start just before each boundary, then let real playback trigger the handover.
    let boundary = manifest.epoch;
    const handovers = [];
    for (const [index, track] of manifest.tracks.entries()) {
      boundary += track.duration;
      const next = manifest.tracks[(index + 1) % manifest.tracks.length];
      if (track.kind !== 'music' && next.kind !== 'music') continue;
      const direction = track.kind === 'music' ? 'music to speech' : 'speech to music';
      if (handovers.includes(direction)) continue;
      const listener = await browser.newPage({...devices['Pixel 7']});
      await listener.clock.install({time:new Date((boundary - 7) * 1000)});
      await listener.goto(url.href);
      await listener.getByRole('button', {name:/^listen live$/i}).click();
      await listener.waitForFunction(title => document.querySelector('#current').textContent === title, track.title);
      if (!track.video) await listener.waitForFunction(audibleSpectrum);
      await listener.waitForFunction(title => document.querySelector('#current').textContent === title, next.title);
      if (!next.video) await listener.waitForFunction(audibleSpectrum);
      await listener.close();
      handovers.push(direction);
    }
    assert.equal(handovers.length, 2);
    console.log('Verified scheduled handovers:', handovers, 'Official provider results:',JSON.stringify(providerResults));
    const companion = await browser.newPage({...devices['Pixel 7']});
    const companionResponse = await companion.goto(new URL('./classic-gold.html#chapter=3', url).href);
    assert.equal(companionResponse.status(), 200);
    assert.equal(await companion.locator('#queue li').count(), 8);
    assert.match(await companion.locator('#desk-title').innerText(), /85 records/);
    await companion.locator('#toggle').click();
    assert.ok(await companion.evaluate(() => !!document.querySelector('#broadcast-data') && JSON.parse(document.querySelector('#broadcast-data').textContent).chapters.every(c=>c.presenterAudio.startsWith('data:audio/mpeg;base64,') && c.song.releaseUrl.includes('music.apple.com'))));
    await companion.locator('#skip').click();
    let embeddedPlayback = false;
    try {
      const frameVideo = companion.frameLocator('iframe[src*="youtube"]').locator('video');
      await frameVideo.waitFor({state:'attached',timeout:15000});
      embeddedPlayback = await frameVideo.evaluate(async video => {
        const before = video.currentTime;
        for (let attempt = 0; attempt < 15; attempt++) {
          await new Promise(resolve => setTimeout(resolve, 1500));
          if (!video.paused && video.currentTime > before) return true;
        }
        return false;
      });
    } catch {}
    console.log('Official YouTube recording advancing:', embeddedPlayback, await companion.locator('#status').innerText());
    await companion.getByRole('button',{name:'Use Apple Music player'}).click();
    const apple = companion.frameLocator('#alternate-player iframe');
    await apple.getByRole('button',{name:/play|preview/i}).first().click({timeout:25000});
    const sample = await apple.locator('audio,video').first().evaluate(async el => {
      const before=el.currentTime;
      for(let i=0;i<15;i++) {
        await new Promise(r=>setTimeout(r,650));
        if(!el.paused && el.currentTime>before+.4) return {advanced:true,seconds:el.duration};
      }
      return {advanced:false};
    });
    console.log('Official Apple Music player:',sample);
    assert.ok(sample.advanced,'Expected the exact release to play through Apple Music');
    console.log(JSON.stringify({url:url.href, mobile:'Pixel 7 emulation', station:title,
      audioHosts:[...downloaded], measuredSpectrum:true, stopVerified:true, spokenBulletin, concertChecks:music}));
  } finally {
    await browser.close();
  }
}

testPlayer().catch(error => { console.error(error); process.exitCode = 1; });
