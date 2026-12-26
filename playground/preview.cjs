// Draws playground/web/preview.png, the picture for shared links and for readers
// without JavaScript, from the same recording and the same code as the page.
//   node playground/preview.cjs        needs playwright
const {chromium} = require('playwright');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {pathToFileURL} = require('node:url');
const web = join(__dirname, 'web');

(async () => {
  const {busHtml, lineHtml, behind, sentence} = await import(pathToFileURL(join(web, 'code.js')));
  const data = JSON.parse(readFileSync(join(web, 'code.json'))), run = data.runs.bug;
  const at = behind(run, run.who, data.zephyr);
  const html = `<!doctype html><style>${readFileSync(join(web, 'style.css'), 'utf8')}
    body{width:1200px;height:630px;padding:44px 52px 0;overflow:hidden}
    h1{font-size:58px;letter-spacing:-.035em}h1 b{color:var(--hit);font-weight:600}
    .lead{font-size:25px;margin:16px 0 32px}.lines{display:none}.bus{gap:16px;margin-top:34px}
    .what{font-size:18px}.part svg{height:80px}.part b{font-size:31px!important}.part i{display:none}.part small{font-size:15px}.part small span{display:none}
    .part.held b{font-size:19px!important;line-height:39px}.theline{font-size:20px;padding:18px 18px;margin:0}.theline i{padding-right:12px}.theline code{white-space:nowrap}.foot{font-size:20px;margin-top:36px;color:var(--ink)}.foot span{color:var(--muted)}
    button.part{border:none;padding:8px 0 7px;color:var(--ink)}button.part.on{background:var(--hit);color:white}.part.bad{color:var(--hit)}</style>
    <h1>Which line of code wrote the <b>${run.places.at(-1).value}</b>?</h1>
    <p class="lead">It should be ${run.places[0].value}. The chip pauses the bus, and GDB goes back to the byte that did it.</p>
    <div class="theline"><i>${data.file}:${at.line}</i><code>${lineHtml(data.source, at.line).replace(/<i>.*?<\/i>|<\/?code>/g, '')}</code></div>
    <div class="bus">${busHtml(run)}</div>
    <p class="foot"><b>Chameleon</b>, a protocol emulator chip: frozen, then taught 37 protocols its author did not pick.<br><span>A recorded run in simulation. The I2C driver is Zephyr's, unchanged.</span></p>
    <script>document.querySelector('[data-n="${run.who}"]').classList.add('on');document.querySelector('[data-n="${run.places.length}"]').classList.add('bad')</script>`;
  const browser = await chromium.launch(), page = await browser.newPage({viewport: {width: 1200, height: 630}});
  await page.setContent(html);
  await page.screenshot({path: join(web, 'preview.png')});
  await browser.close();
  console.log('preview.png: ' + sentence(run, run.who, {asked: true}));
})();
