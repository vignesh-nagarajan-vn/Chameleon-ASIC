// Record the browser playground at 1920x1080: the recorded breakpoint run at
// the top of the page (wire.webm), a visitor who stops the bus in the browser
// (stop.webm), one who stops a command on a serial line (line.webm), the sealed
// list (exam.webm), then one clip per example.
//   node scripts/video/playground.cjs outdir [url [wire|stop|line|exam]]
// Default url: the deployed playground. Use a local build with
//   python3 -m http.server -d playground/dist 8000
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const out = path.resolve(process.argv[2]);
const url = process.argv[3] || 'https://vigneshnagarajan.me/Chameleon-ASIC/';
const examples = ['uart', 'hex', 'i2c', 'capture'];
fs.mkdirSync(out, { recursive: true });

async function clip(browser, example) {
  const dir = fs.mkdtempSync(path.join(out, 'rec-'));
  const context = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    recordVideo: { dir, size: { width: 1920, height: 1080 } },
  });
  const page = await context.newPage();
  await page.goto(url);
  const ready = () => page.waitForSelector('button.run:enabled', { timeout: 120000 });
  await ready();
  // Only the bench, large.
  await page.addStyleTag({ content: 'header, .hero, #line, #key, #exam, .source, footer { display: none !important } main.wrap { zoom: 1.45; max-width: 1240px }' });
  await page.click(`[data-example=${example}]`);
  await page.waitForTimeout(1200);
  await ready();
  await page.click('button.run');
  await page.waitForTimeout(500);
  await ready();                       // enabled again when the run is done
  const decoded = (await page.textContent('#decoded')).trim();
  if (!decoded) throw new Error(`${example}: nothing decoded`);
  await page.waitForTimeout(4000);
  await context.close();
  const file = path.join(out, `playground-${example}.webm`);
  fs.renameSync(path.join(dir, fs.readdirSync(dir)[0]), file);
  fs.rmdirSync(dir);
  console.log(`${file}: decoded ${decoded.slice(0, 60)}`);
}

// The two sides of the chip, larger than on the page.
async function wire(browser) {
  const dir = fs.mkdtempSync(path.join(out, 'rec-'));
  const context = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    recordVideo: { dir, size: { width: 1920, height: 1080 } },
  });
  const page = await context.newPage();
  await page.goto(url);
  await page.addStyleTag({ content: `header, .hero > h1, .hero > h2, .hero > p, .hero > a, .turns, .hero ~ * { display: none !important }
    .wrap { max-width: 1800px } .hero { padding-top: 60px } .wires { padding: 50px 0 }
    .screen { height: auto !important } .screen, .stagehead { font-size: 24px } .screens h2 { font-size: 24px } .screens small { display: none }` });
  await page.evaluate(() => document.getElementById('replay').click());
  await page.waitForFunction(() => document.getElementById('answer').textContent, null, { timeout: 60000 });
  await page.waitForTimeout(3000);
  await context.close();
  const file = path.join(out, 'wire.webm');
  fs.renameSync(path.join(dir, fs.readdirSync(dir)[0]), file);
  fs.rmdirSync(dir);
  console.log(file);
}

// A visitor's turn on the live chip: stop the bus, type 42, let it go on.
async function stop(browser) {
  const dir = fs.mkdtempSync(path.join(out, 'rec-'));
  const context = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    recordVideo: { dir, size: { width: 1920, height: 1080 } },
  });
  const page = await context.newPage();
  await page.goto(url);
  await page.addStyleTag({ content: '.wrap { zoom: 1.45; max-width: 1300px } header, .hero > h1, .hero > p, .hero > a, #line { display: none !important } .hero { padding-top: 24px }' });
  await page.waitForSelector('#mine:not([hidden])');
  await page.click('#mine');
  await page.waitForSelector('#edit:not([hidden])', { timeout: 60000 });
  await page.waitForTimeout(700);
  await page.locator('#value').pressSequentially('42', { delay: 250 });
  await page.waitForTimeout(500);
  await page.click('#edit button');
  await page.waitForFunction(() => document.getElementById('answer').textContent === '42', null, { timeout: 60000 });
  await page.waitForTimeout(2500);
  await context.close();
  const file = path.join(out, 'stop.webm');
  fs.renameSync(path.join(dir, fs.readdirSync(dir)[0]), file);
  fs.rmdirSync(dir);
  console.log(file);
}

// `rm -rf /data` on the serial line, three letters changed on the way.
async function line(browser) {
  const dir = fs.mkdtempSync(path.join(out, 'rec-'));
  const context = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    recordVideo: { dir, size: { width: 1920, height: 1080 } },
  });
  const page = await context.newPage();
  await page.goto(url);
  await page.addStyleTag({ content: `.wrap { zoom: 1.5; max-width: 1240px } header, .hero, #key, #exam, .intro, .tabs, .bench, .source, footer, #line > p { display: none !important }
    #line { margin-top: 28px }` });
  const says = text => page.waitForFunction(t => document.getElementById('linestate').textContent.includes(t), text, { timeout: 60000 });
  await says('your turn');
  await page.waitForTimeout(1500);
  const field = page.locator('#changed');
  await field.evaluate(e => { e.value = 'rm -rf /data'; e.focus(); });
  for (const [k, c] of [[0, 'l'], [1, 's'], [5, 'l']]) {
    await field.evaluate((e, k) => e.setSelectionRange(k, k + 1), k);
    await page.waitForTimeout(450);
    await page.keyboard.type(c);
    await page.waitForTimeout(250);
  }
  await page.waitForTimeout(600);
  await page.click('#change button');
  await says('idle');
  if (await page.textContent('#got') !== 'ls -rl /data') throw new Error('line: wrong command');
  await page.waitForTimeout(3000);
  await context.close();
  const file = path.join(out, 'line.webm');
  fs.renameSync(path.join(dir, fs.readdirSync(dir)[0]), file);
  fs.rmdirSync(dir);
  console.log(file);
}

// How 130 decoders become 37 protocols, and how those pass.
async function exam(browser) {
  const dir = fs.mkdtempSync(path.join(out, 'rec-'));
  const context = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    recordVideo: { dir, size: { width: 1920, height: 1080 } },
  });
  const page = await context.newPage();
  await page.goto(url);
  await page.addStyleTag({ content: `.wrap { zoom: 1.5; max-width: 1240px } header, .hero, #line, #key, .intro, .tabs, .bench, .source, footer, #exam > p, #examplay { display: none !important }
    #exam { margin-top: 28px } .names { font-size: 14px }` });
  const says = text => page.waitForFunction(t => document.getElementById('examstate').textContent === t, text, { timeout: 60000 });
  await says('130 decoders');
  await says('37 of 37 passed');
  await page.waitForTimeout(3000);
  await context.close();
  const file = path.join(out, 'exam.webm');
  fs.renameSync(path.join(dir, fs.readdirSync(dir)[0]), file);
  fs.rmdirSync(dir);
  console.log(file);
}

(async () => {
  const only = process.argv[4];
  const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL });   // chrome: the installed one
  for (const [name, record] of Object.entries({ wire, stop, line, exam })) {
    if (!only || only === name) await record(browser);
  }
  if (!only) for (const example of examples) await clip(browser, example);
  await browser.close();
})();
