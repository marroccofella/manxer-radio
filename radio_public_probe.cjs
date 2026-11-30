// Run from an independent network against the deployed site, as an anonymous listener.
const {chromium, devices} = require('playwright');
const assert = require('node:assert/strict');

async function testPlayer() {
  const url = new URL(process.env.MANXER_PUBLIC_URL);
  assert.equal(url.protocol, 'https:');
  const browser = await chromium.launch({headless: true});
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
      const canvas = document.querySelector('#spectrum');
      const pixels = canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data;
      return pixels.some((value, index) => index % 4 === 3 && value > 0);
    }, null, {timeout: 60000});
    assert.ok(downloaded.size, 'No successful audio response observed');
    const title = await page.locator('#current').innerText();
    await page.screenshot({path:'manxer-public-playback.png', fullPage:true});
    await stop.click();
    await listen.waitFor();
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({url:url.href, mobile:'Pixel 7 emulation', station:title,
      audioHosts:[...downloaded], measuredSpectrum:true, stopVerified:true}));
  } finally {
    await browser.close();
  }
}

testPlayer().catch(error => { console.error(error); process.exitCode = 1; });
