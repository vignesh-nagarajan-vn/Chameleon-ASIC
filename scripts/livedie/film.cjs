// The files of the picture at the top of the website: playground/web/die.jpg, which stands there until the data is
// loaded, docs/images/die.gif and docs/images/die.mp4.
//
//   node scripts/livedie/film.cjs FOLDER     after playground/build.sh; the single pictures go to FOLDER
//
// It opens the built page in Chromium and moves it on by 1/30 s for each picture. It needs playwright and ffmpeg.
const {execFileSync} = require('node:child_process'), fs = require('node:fs'), http = require('node:http'), path = require('node:path');
const {chromium} = require('playwright');
const ROOT = path.join(__dirname, '../..'), SITE = process.env.SITE ?? path.join(ROOT, 'playground/dist'), out = process.argv[2], RATE = 30;
const TYPES = {'.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.json': 'application/json'};

(async () => {
  fs.mkdirSync(out, {recursive: true});
  const server = http.createServer((q, r) => {
    const name = path.join(SITE, path.normalize(decodeURIComponent(new URL(q.url, 'http://x').pathname)));
    fs.readFile(name, (e, b) => { r.writeHead(e ? 404 : 200, {'content-type': TYPES[path.extname(name)] ?? 'application/octet-stream'}); r.end(e ? '' : b); });
  });
  await new Promise(done => server.listen(0, '127.0.0.1', done));
  const browser = await chromium.launch({args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist']});
  const page = await browser.newPage({viewport: {width: 1280, height: 900}, deviceScaleFactor: 1.5});
  await page.goto(`http://127.0.0.1:${server.address().port}/index.html?film`);
  await page.waitForFunction(() => document.getElementById('livedie').film, null, {timeout: 60000});
  const box = page.locator('#livedie');
  let n = 0;
  const only = process.argv[3] === 'still' ? 1 : await page.evaluate(() => document.getElementById('livedie').film.scenes);
  for (let k = 0; k < only; k++) {
    await page.evaluate(k => document.getElementById('livedie').film.choose(k), k);
    for (let end = false; !end;) {
      end = await page.evaluate(ms => document.getElementById('livedie').film.step(ms), 1000 / RATE);
      if (k === 0 && n === 60) {
        await page.addStyleTag({content: '#ld-places{visibility:hidden}.livedie .ld-head button{border-color:transparent!important}'}).then(async s => { await page.locator('.ld-die').screenshot({path: path.join(ROOT, 'playground/web/die.jpg'), type: 'jpeg', quality: 72}); await s.evaluate(e => e.remove()); });
        if (only === 1) break;
      }
      if (only > 1) await box.screenshot({path: path.join(out, `${String(n).padStart(4, '0')}.png`)});
      n++;
    }
  }
  await browser.close(); server.close();
  if (only === 1) return;
  const ff = (...a) => execFileSync(process.env.FFMPEG ?? 'ffmpeg', ['-y', '-v', 'error', '-framerate', RATE, '-i', path.join(out, '%04d.png'), ...a]);
  ff('-vf', 'crop=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p', '-c:v', 'libx264', '-crf', '23', '-preset', 'slow', '-movflags', '+faststart', path.join(ROOT, 'docs/images/die.mp4'));
  ff('-vf', 'fps=10,scale=880:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=64:stats_mode=full[p];[b][p]paletteuse=dither=none:diff_mode=rectangle', path.join(ROOT, 'docs/images/die.gif'));
  for (const f of ['docs/images/die.gif', 'docs/images/die.mp4', 'playground/web/die.jpg']) console.log(f, fs.statSync(path.join(ROOT, f)).size);
  console.log(`${n} pictures, ${(n / RATE).toFixed(1)} s`);
})().catch(e => { console.error(e); process.exit(1); });
