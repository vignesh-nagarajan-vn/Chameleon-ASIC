// Record the browser playground at 1920x1080: the recorded breakpoint run at
// the top of the page (wire.webm), a visitor who stops the bus in the browser
// (stop.webm), then one clip per example.
//   node scripts/video/playground.cjs outdir [url [wire|stop]]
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
  await page.addStyleTag({ content: 'header, .hero, .source, footer { display: none !important } main.wrap { zoom: 1.45; max-width: 1240px }' });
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
  await page.addStyleTag({ content: `header, .hero > h1, .hero > p, #replay, .hero ~ * { display: none !important }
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
  await page.addStyleTag({ content: '.wrap { zoom: 1.45; max-width: 1300px } header, .hero > p { display: none !important } .hero { padding-top: 24px }' });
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

(async () => {
  const only = process.argv[4];
  const browser = await chromium.launch();
  if (only !== 'stop') await wire(browser);
  if (only !== 'wire') await stop(browser);
  if (!only) for (const example of examples) await clip(browser, example);
  await browser.close();
})();
