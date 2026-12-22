// Render an SVG figure to a 3840x2160 PNG on white, for the video.
//   node scripts/video/still.cjs in.svg out.png
const { chromium } = require('playwright');
const fs = require('fs');
const [src, out] = process.argv.slice(2);
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 2 });
  const svg = fs.readFileSync(src, 'utf8');
  await page.setContent(`<style>body{margin:0;background:#fff;height:1080px;display:flex;align-items:center;justify-content:center}
    svg{width:1720px;height:960px}</style>${svg.replace(/^[\s\S]*?(?=<svg)/, '').replace(/<\/svg>[\s\S]*$/, '</svg>')}`);
  await page.screenshot({ path: out });
  await browser.close();
  console.log(out);
})();
