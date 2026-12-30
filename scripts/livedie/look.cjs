// Opens the page with the layout and "Look inside" in a browser, uses every control, and takes pictures to look at.
//
//   node scripts/livedie/look.cjs SITE FOLDER BROWSER     SITE is a built site, BROWSER chromium, firefox or webkit
//
// It fails if a control does not do what it says, if the still picture stays although the browser has WebGL 2, or
// if the page puts something wider than the screen.
const fs = require('node:fs'), http = require('node:http'), path = require('node:path');
const pw = require('playwright');
const [, , SITE, OUT, NAME] = process.argv;
const TYPES = {'.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.json': 'application/json', '.jpg': 'image/jpeg', '.png': 'image/png'};
const failed = [], say = (what, good, got = '') => { console.log(`${good ? 'ok    ' : 'FAILED'} ${what}${got ? `: ${got}` : ''}`); if (!good) failed.push(what); };
const number = text => +text.match(/clock ([\d,]+)/)[1].replaceAll(',', '');

(async () => {
  fs.mkdirSync(OUT, {recursive: true});
  const server = http.createServer((q, r) => {
    let name = path.join(SITE, path.normalize(decodeURIComponent(new URL(q.url, 'http://x').pathname)));
    if (name.endsWith('/')) name += 'index.html';
    fs.readFile(name, (e, b) => { r.writeHead(e ? 404 : 200, {'content-type': TYPES[path.extname(name)] ?? 'application/octet-stream'}); r.end(e ? '' : b); });
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  const at = `http://127.0.0.1:${server.address().port}/`;
  const args = NAME === 'chromium' ? ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] : [];
  const browser = await pw[NAME].launch({args, ...(NAME === 'firefox' ? {firefoxUserPrefs: {'webgl.force-enabled': true, 'webgl.disabled': false}} : {})});
  const open = async (width, height, more = {}) => { const page = await browser.newPage({viewport: {width, height}, ...more}); page.on('pageerror', e => say('no error on the page', false, e.message)); return page; };
  const ready = page => page.waitForSelector('#livedie.live, #livedie.still', {timeout: 90000});

  for (const [width, height] of [[390, 844], [768, 1024], [1280, 720], [1920, 1080]]) for (const colorScheme of ['light', 'dark']) {
    const page = await open(width, height, {colorScheme});
    await page.goto(at + 'index.html'); await ready(page);
    const label = `${NAME}_${width}_${colorScheme}`;
    say(`${label}: the layout is drawn`, await page.locator('#livedie').evaluate(e => e.classList.contains('live')));
    say(`${label}: nothing is wider than the screen`, await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    for (const k of colorScheme === 'light' ? [0, 1, 2, 3] : [1]) {
      await page.locator('#livedie [data-scene]').nth(k).click(); await page.waitForTimeout(3000);
      await page.screenshot({path: path.join(OUT, `${label}_${k}.png`)});
    }
    await page.goto(at + 'inside.html#pd');
    await page.waitForFunction(() => document.getElementById('in-name').textContent, null, {timeout: 90000}); await page.waitForTimeout(3000);
    say(`${label}: nothing on "Look inside" is wider than the screen`, await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    if (colorScheme === 'light') await page.screenshot({path: path.join(OUT, `${label}_inside.png`), fullPage: true});
    await page.close();
  }

  // A visitor who asked for less motion gets a still picture and a button that plays it.
  let page = await open(1280, 720, {reducedMotion: 'reduce'});
  await page.goto(at + 'index.html'); await ready(page); await page.waitForTimeout(500);
  const wave = page.locator('#ld-wave'), a = await wave.screenshot(); await page.waitForTimeout(700);
  say('reduced motion: nothing moves', a.equals(await wave.screenshot()));
  say('reduced motion: the button says Play', await page.locator('#ld-pause').innerText() === 'Play');
  await page.locator('#ld-pause').click(); await page.waitForTimeout(900);
  const b = await wave.screenshot(); say('Play makes it move', !a.equals(b));
  await page.locator('#ld-pause').click(); await page.waitForTimeout(200);
  const c = await wave.screenshot(); await page.waitForTimeout(700); say('Pause stops it', c.equals(await wave.screenshot()));
  await page.close();

  page = await open(1280, 1000);
  await page.goto(at + 'inside.html#break'); await page.waitForFunction(() => document.getElementById('in-name').textContent, null, {timeout: 90000});
  const text = id => page.locator('#in-' + id).innerText();
  await page.locator('#in-speed').fill('100');
  await page.locator('#in-release').waitFor({timeout: 90000}); await page.waitForTimeout(3000);
  const held = number(await text('clock')); say('the chip holds the wire until the visitor lets go', await page.locator('#in-hold').isVisible() && held < 3400, `clock ${held}`);
  await page.locator('#in-release').click();             // slow drawing: up to 20 s until the clock has passed the wait
  await page.waitForFunction(() => +document.getElementById('in-clock').innerText.match(/clock ([\d,]+)/)[1].replaceAll(',', '') > 3400, null, {timeout: 20000}).catch(() => {});
  say('Release lets the wire go on', !await page.locator('#in-hold').isVisible() && number(await text('clock')) > 3400);
  await page.locator('#in-run').click(); await page.locator('#in-back').click(); await page.locator('#in-back').click();
  const one = number(await text('clock')); await page.locator('#in-next').click(); const two = number(await text('clock'));
  await page.locator('#in-back').click(); say('one clock on, one clock back', two === one + 1 && number(await text('clock')) === one, `${one}, ${two}`);
  await page.locator('#in-wave').scrollIntoViewIfNeeded();         // the mouse clicks in the window, not on the page
  const w = await page.locator('#in-wave').boundingBox();
  await page.mouse.click(w.x + w.width * .5, w.y + 30); const middle = number(await text('clock'));
  say('a click on the waveform goes to that clock', middle > 2500 && middle < 3300, `${middle}`);
  for (let i = 0; i < 4; i++) await page.locator('#in-in').click();
  await page.locator('#in-die').scrollIntoViewIfNeeded();
  const d = await page.locator('#in-die').boundingBox();
  for (let k = 0; k < 6 && !/Length/.test(await text('wire')); k++) { await page.mouse.click(d.x + 500 + 37 * k, d.y + 250); await page.waitForTimeout(700); }
  const wire = (await text('wire')).replace(/\s+/g, ' ');
  say('a click on a wire gives its name, block and length', /Name \S+ Block .+ Length [\d,.]+ µm/.test(wire), wire);
  await page.screenshot({path: path.join(OUT, `${NAME}_wire.png`)});
  await page.locator('#in-all').click();
  for (const button of await page.locator('#in-list button').all()) {
    await button.click();
    const name = await button.innerText();
    await page.waitForFunction(n => document.querySelector(`#in-list [aria-pressed=true]`)?.textContent === n && !document.getElementById('in-state').textContent, name, {timeout: 60000}).then(() => say(`${name} loads`, true), () => say(`${name} loads`, false));
  }
  await browser.close(); server.close();
  if (failed.length) { console.error(`FAILED: ${failed.length}`); process.exit(1); }
})().catch(e => { console.error(e); process.exit(1); });
