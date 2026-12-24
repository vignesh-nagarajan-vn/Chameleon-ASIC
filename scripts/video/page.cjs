// Record a slow scroll over a web page at 1920x1080.
//   node scripts/video/page.cjs url out.webm seconds "text to start at" ["text to stop at"]
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const [url, out, seconds, from, to] = process.argv.slice(2);

(async () => {
  const dir = fs.mkdtempSync(path.join(path.dirname(path.resolve(out)), 'rec-'));
  const browser = await chromium.launch();
  const context = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    recordVideo: { dir, size: { width: 1920, height: 1080 } },
  });
  const page = await context.newPage();
  const opened = Date.now();
  await page.goto(url, { waitUntil: 'networkidle' });
  await page.addStyleTag({ content: `article { zoom: 1.5 }
    [class*="PageLayout-Pane"], [class*="PaneWrapper"], [class*="react-directory"] { display: none !important }` });
  const place = (text) => page.evaluate((text) => {
    const word = new RegExp(`(?<![\\w-])${text}(?![\\w-])`);     // V-36, but not FV-36
    const walk = document.createTreeWalker(document.querySelector('article') || document.body, NodeFilter.SHOW_TEXT);
    while (walk.nextNode()) {
      if (word.test(walk.currentNode.data)) {
        const box = walk.currentNode.parentElement.getBoundingClientRect();
        return box.top + scrollY - 220;
      }
    }
    throw new Error('not on the page: ' + text);
  }, text);
  const a = await place(from), b = to ? await place(to) : a + 900;
  await page.evaluate((y) => scrollTo(0, y), a);
  await page.waitForTimeout(600);
  const lead = (Date.now() - opened) / 1000;
  await page.evaluate(({ a, b, ms }) => new Promise((done) => {
    const start = performance.now();
    const step = (now) => {
      const p = Math.min(Math.max(now - start, 0) / (ms * .8), 1);
      scrollTo(0, a + (b - a) * (p < .5 ? 2 * p * p : 1 - 2 * (1 - p) ** 2));
      if (now - start < ms) requestAnimationFrame(step); else done();
    };
    requestAnimationFrame(step);
  }), { a, b, ms: seconds * 1000 });
  await context.close();
  await browser.close();
  fs.renameSync(path.join(dir, fs.readdirSync(dir)[0]), out);
  fs.rmdirSync(dir);
  // The loading of the page is at the start; assemble.py takes the end.
  console.log(`${out}: scroll of ${seconds} s after ${lead.toFixed(1)} s of loading`);
})();
