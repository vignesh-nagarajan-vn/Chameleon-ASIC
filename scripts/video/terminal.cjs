// Render an asciicast to a 1920x1080 video.
//   node scripts/video/terminal.cjs in.cast out.webm [seconds] [title]
// The whole recording is scaled to the given length (default: at most 20 s)
// and the speed-up is printed in the corner of the picture. A wait of more than
// 10 s becomes 2 s, and a line in the picture says so. Lines of make are left out.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const [cast, out, seconds, title] = process.argv.slice(2);
const lines = fs.readFileSync(cast, 'utf8').trim().split('\n').map(JSON.parse);
const header = lines[0];
const QUIET = 10, SHOWN = 2;
const events = [];
let cut = 0, last = 0;
for (const [at, kind, text] of lines.slice(1)) {
  const kept = text.split('\n').filter((line) => !line.startsWith('make: ')).join('\n');
  if (kind !== 'o' || (text && !kept)) continue;
  if (at - last > QUIET) {
    events.push([last - cut, 'o', `[${Math.round(at - last)} s of waiting, cut]\n`]);
    cut += at - last - SHOWN;
  }
  events.push([at - cut, 'o', kept]);
  last = at;
}
const real = events.length ? events[events.length - 1][0] : 1;
const target = seconds ? Number(seconds) : Math.min(real, 20);
const speed = Math.max(real / target, 1);

const page = `<!doctype html><style>
  body { margin: 0; background: #fff; color: #15181c; font: 26px/1.45 "Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace; }
  header { padding: 28px 48px 20px; margin-bottom: 14px; color: #59616b; border-bottom: 2px solid #15181c; display: flex; justify-content: space-between; }
  pre { margin: 0; padding: 0 48px; height: 904px; overflow: hidden; white-space: pre-wrap; word-break: break-all;
        font: inherit; display: flex; flex-direction: column; justify-content: flex-end; }
</style><header><span id=t></span><span id=s></span></header><pre><code id=o></code></pre>`;

(async () => {
  const dir = fs.mkdtempSync(path.join(path.dirname(path.resolve(out)), 'rec-'));
  const browser = await chromium.launch();
  const context = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    recordVideo: { dir, size: { width: 1920, height: 1080 } },
  });
  const tab = await context.newPage();
  await tab.setContent(page);
  await tab.evaluate(({ events, speed, title }) => new Promise((done) => {
    const clean = (s) => s.replace(/\x1b\[[0-9;?]*[A-Za-z]/g, '').replace(/\r+\n/g, '\n').replace(/\r/g, '\n');
    document.getElementById('t').textContent = title;
    document.getElementById('s').textContent = speed > 1.05 ? `${speed.toFixed(1)}x speed` : 'real time';
    const o = document.getElementById('o');
    const start = performance.now();
    let next = 0;
    const tick = () => {
      const now = (performance.now() - start) / 1000 * speed;
      while (next < events.length && events[next][0] <= now) o.textContent += clean(events[next++][2]);
      if (next < events.length) requestAnimationFrame(tick); else setTimeout(done, 2500);
    };
    tick();
  }), { events, speed, title: title || header.title });
  await context.close();
  await browser.close();
  fs.renameSync(path.join(dir, fs.readdirSync(dir)[0]), out);
  fs.rmdirSync(dir);
  console.log(`${out}: ${real.toFixed(1)} s of terminal at ${speed.toFixed(1)}x`);
})();
