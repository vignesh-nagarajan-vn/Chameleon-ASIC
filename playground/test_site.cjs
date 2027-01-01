// The frame of the website in a real browser: old addresses, sidebar, search, themes, sizes, contrast.
//   python3 playground/site.py && python3 -m http.server 8783 --bind 127.0.0.1 --directory playground/site &
//   node playground/test_site.cjs [URL [PART]]        needs playwright
// BROWSER=firefox or webkit takes another browser. PART runs one part, so that several can run side by side.
// test_site.py checks what needs no browser, and test_page.cjs uses every demo.
const kind = process.env.BROWSER || 'chromium', {[kind]: engine} = require('playwright');
const assert = require('node:assert');
const URL = process.argv[2] ?? 'http://127.0.0.1:8783/';
const DESK = {viewport: {width: 1440, height: 900}};
const PHONE = {viewport: {width: 390, height: 844}, hasTouch: true, ...(kind !== 'firefox' && {isMobile: true})};
const pass = text => console.log('PASS ' + text);
const PAGES = ['', 'getting-started.html', 'writeup.html', 'find-the-line.html', 'who-computed-it.html', 'real-bugs.html', 'on-a-real-wire.html', 'how-it-works.html',
  'pause-a-bus.html', 'invent-a-protocol.html', 'translate.html', 'real-devices.html', 'write-a-program.html', 'run-the-chip.html', 'inside.html', 'board/',
  'architecture.html', 'instruction-set.html', 'host-interface.html', 'protocols.html', 'add-a-protocol.html', 'images/',
  '37-protocols.html', 'real-hardware.html', 'verification.html', 'evidence.html', 'limitations.html', 'questions.html'];
// The addresses of the old site, and what a visitor has to see there. Written here by hand, and not taken from the builder.
const OLD = [
  ['#stop', 'pause-a-bus.html#stop', '#stage'], ['#try', 'write-a-program.html#try', '#editor'], ['#invent', 'invent-a-protocol.html#invent', '#inventform'],
  ['#minute', 'find-the-line.html#minute', '.film'], ['#exam', '37-protocols.html#exam', '#names'], ['#boards', 'real-hardware.html#boards', 'h1'],
  ['#inside', 'architecture.html#inside', 'img'], ['#line', 'pause-a-bus.html#line', '#type'], ['#key', 'pause-a-bus.html#key', '#key img'],
  ['#devices', 'real-devices.html#devices', '#devicelist'], ['#translate', 'translate.html#translate', '#transform'], ['#chip', 'run-the-chip.html#chip', '#tabs'],
  ['#board', 'board/', '#selftest'], ['#code', 'find-the-line.html#code', '#ask'], ['#cases', 'real-bugs.html#cases', '#cases'],
  ['inside.html', 'inside.html', '#in-die'], ['inside.html#pd', 'inside.html#pd', '#in-die'], ['board/', 'board/', '#selftest'],
  ['images/', 'images/', 'img'], ['images/usb.svg', 'images/usb.svg', 'svg'],
];

async function open(browser, options, where) {
  const context = await browser.newContext(options), p = await context.newPage();
  p.faults = [];
  p.away = [];
  // Firefox and WebKit call it an error when a visitor leaves a page that still loads
  const left = text => kind !== 'chromium' && /NS_BINDING_ABORTED|due to access control checks|Importing a module script failed|NetworkError when attempting to fetch resource/.test(text);
  const fault = text => { if (!left(text)) p.faults.push(`${p.url()}: ${text}`); };
  p.on('pageerror', e => fault(e.message));
  p.on('console', m => { if (m.type() === 'error') fault(m.text()); });
  p.on('request', r => { if (!r.url().startsWith(URL) && !/^(data|blob):/.test(r.url())) p.away.push(r.url()); });
  // A page that does not load says what it waits for
  const waits = new Set(), go = p.goto.bind(p);
  p.on('request', r => waits.add(r.url()));
  for (const end of ['requestfinished', 'requestfailed']) p.on(end, r => waits.delete(r.url()));
  p.goto = async (...a) => {
    const others = context.browser().contexts().flatMap(c => c.pages()).filter(q => q !== p).map(q => q.url());
    try { return await go(...a); } catch (e) { throw Error(`${e.message}\nstill open: ${[...waits].join(' ') || 'nothing'}\nother pages: ${others.join(' ')}`); }
  };
  if (where !== undefined) await p.goto(URL + where);
  p.close2 = async () => { assert.deepEqual(p.faults, []); assert.deepEqual(p.away, [], 'a request to another server'); await context.close(); };
  return p;
}
const inView = (p, selector) => p.waitForFunction(s => {
  const box = [...document.querySelectorAll(s)].map(e => e.getBoundingClientRect()).find(b => b.width);
  return box && box.top < innerHeight && box.bottom > 0;
}, selector, {timeout: 15_000});

async function old(browser) {
  const p = await open(browser, DESK);
  for (const [from, to, sees] of OLD) {
    await p.goto('about:blank');
    await p.goto(URL + from);
    await p.waitForURL(URL + to, {timeout: 15_000}).catch(() => assert.fail(`${from} leads to ${p.url()} and not to ${to}`));
    await inView(p, sees).catch(() => assert.fail(`${from}: ${sees} is not in view`));
    await p.waitForLoadState('networkidle');                   // code.js logs a load that is cut off, as an object whose text nobody can read
  }
  // From the open front page, as a link in a chat does it
  await p.goto(URL);
  await p.evaluate(() => { location.hash = '#exam'; });
  await p.waitForURL(URL + '37-protocols.html#exam');
  // An example of the bench
  for (const example of ['i2c', 'capture']) {
    await p.goto(URL + '?example=' + example);
    await p.waitForURL(URL + `run-the-chip.html?example=${example}#chip`);
    await p.waitForFunction(e => document.querySelector(`[data-example=${e}]`).getAttribute('aria-pressed') === 'true', example);
  }
  // A program that somebody shared from the old page
  await p.goto(URL + 'write-a-program.html#try');
  const done = () => p.waitForFunction(() => /^Done/.test(document.getElementById('ed-state')?.textContent ?? ''), null, {timeout: 60_000});
  await done();
  await p.fill('#ed-source', '; from a friend\n' + await p.inputValue('#ed-source'));
  await p.click('#ed-run');
  await p.waitForFunction(() => location.hash.startsWith('#try='));
  const program = await p.evaluate(() => location.hash);
  await p.goto('about:blank');
  await p.goto(URL + program);
  await p.waitForURL(URL + 'write-a-program.html' + program);
  await done();
  assert.match(await p.inputValue('#ed-source'), /^; from a friend\n/);
  await p.close2();
  // Without a place of its own, nobody is sent away
  const q = await open(browser, DESK, '#nothing');
  await q.waitForTimeout(300);
  assert.equal(q.url(), URL + '#nothing');
  await q.close2();
  pass(`${OLD.length} old addresses, two examples and a shared program lead to their new place`);
}

// Every page: nothing wider than the screen, headings in title case after its scripts ran, no errors, nothing from elsewhere.
const SMALL = new Set('a an the and but or nor of on in to at by as for vs'.split(' '));
function wrong(heading) {
  const words = heading.split(/\s+/).filter(w => /[\w\u0001]/.test(w)), letters = words.findIndex(w => /[A-Za-z\u0001]/.test(w));
  return words.filter((w, k) => {
    const core = w.replace(/^\W+|\W+$/g, '');
    if (!core || /[\d_/]|\w\.\w/.test(core) || ['sigrok', 'pymodbus', 'ir-ctl'].includes(core)) return false;
    if (SMALL.has(core.toLowerCase()) && k !== letters && k !== words.length - 1 && !/:$/.test(words[k - 1])) return core !== core.toLowerCase();
    return core === core.toLowerCase();
  });
}
async function sizes(browser) {
  assert.deepEqual(wrong('What is inside'), ['is', 'inside']);
  assert.deepEqual(wrong('Rules And Results'), ['And']);
  assert.deepEqual(wrong('4. The Seal of 37'), []);
  let count = 0, headings = 0;
  const queue = [...PAGES];
  await Promise.all([1, 2, 3, 4].map(async () => {
    const p = await open(browser, {...DESK, reducedMotion: 'reduce'});
    for (let where; (where = queue.shift()) !== undefined;) {
      await p.goto(URL + where);
      await p.waitForTimeout(700);
      for (const width of [320, 390, 768, 1024, 1280, 1920]) {
        await p.setViewportSize({width, height: 900});
        await p.waitForTimeout(60);
        const wide = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth);
        assert.ok(wide <= 0, `${where || 'the Overview'} scrolls ${wide} pixels sideways at ${width}`);
        count++;
      }
      const texts = await p.$$eval('main h2, main h3, .side nav p, .side nav a, .toc a', all => all.map(h => {
        const copy = h.cloneNode(true);
        copy.querySelectorAll('code, .as-is').forEach(c => c.replaceWith(' \u0001 '));
        return copy.textContent.trim();
      }).filter(Boolean));
      for (const text of texts) assert.deepEqual(wrong(text), [], `${where}: "${text}" is not in title case`);
      headings += texts.length;
    }
    await p.close2();
  }));
  // The headings that a script writes
  const p = await open(browser, DESK, 'run-the-chip.html');
  for (const example of ['hex', 'i2c', 'capture']) {
    await p.waitForFunction(() => document.getElementById('status').className === 'done', null, {timeout: 60_000});
    await p.click(`[data-example=${example}]`);
    await p.waitForFunction(() => document.getElementById('status').className === 'done', null, {timeout: 60_000});
    for (const id of ['title', 'decodedtitle']) assert.deepEqual(wrong(await p.textContent('#' + id)), [], id);
  }
  await p.goto(URL + 'inside.html');
  await p.waitForFunction(() => document.getElementById('in-name').textContent || /cannot draw/.test(document.getElementById('in-state').textContent));
  const drawn = await p.textContent('#in-name');
  assert.ok(drawn || kind === 'firefox', 'the layout is not drawn');         // a Firefox without a screen can lack WebGL
  if (drawn) for (const name of await p.$$eval('#in-list button', all => all.map(b => b.dataset.name))) {
    await p.goto(URL + 'inside.html#' + name);
    await p.reload();
    await p.waitForFunction(() => document.getElementById('in-name').textContent);
    assert.deepEqual(wrong(await p.textContent('#in-name')), [], name);
  }
  await p.close2();
  pass(`${PAGES.length} pages fit on ${count / PAGES.length} widths, and ${headings} subheadings are in title case after the scripts ran`);
}

// WCAG AA: every text against what is behind it, in both themes
async function contrast(browser) {
  let texts = 0;
  const poor = [], queue = ['light', 'dark'].flatMap(theme => PAGES.map(where => [theme, where]));
  await Promise.all([1, 2, 3, 4].map(async () => {
    const pages = {};
    for (let next; (next = queue.shift());) {
      const [theme, where] = next, p = pages[theme] ??= await open(browser, {...DESK, colorScheme: theme, reducedMotion: 'reduce'});
      await p.goto(URL + where);
      await p.waitForTimeout(900);
      const [count, bad] = await p.evaluate(() => {
        const canvas = Object.assign(document.createElement('canvas'), {width: 1, height: 1}).getContext('2d', {willReadFrequently: true});
        const known = new Map();
        const color = text => {
          if (!known.has(text)) {
            canvas.clearRect(0, 0, 1, 1); canvas.fillStyle = text; canvas.fillRect(0, 0, 1, 1);
            const [r, g, b, a] = canvas.getImageData(0, 0, 1, 1).data;
            known.set(text, [r, g, b, a / 255]);
          }
          return known.get(text);
        };
        const over = (top, below) => [0, 1, 2].map(k => top[k] * top[3] + below[k] * (1 - top[3])).concat(1);
        const light = c => { const [r, g, b] = c.map(v => (v /= 255) <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * b; };
        const out = [];
        let n = 0;
        for (const e of document.querySelectorAll('body *')) {
          if (e.closest('svg, noscript, option, script, style, [aria-hidden=true], :disabled, [hidden]') || !e.offsetWidth) continue;
          if (![...e.childNodes].some(c => c.nodeType === 3 && c.textContent.trim())) continue;
          const style = getComputedStyle(e);
          if (style.visibility === 'hidden' || e.classList.contains('vh') || e.classList.contains('skip') || e.classList.contains('anchor')) continue;
          const layers = [];
          let opacity = 1;
          for (let q = e; q; q = q.parentElement) { const s = getComputedStyle(q); layers.push(color(s.backgroundColor)); opacity *= Number(s.opacity); }
          const back = layers.reduceRight((below, top) => over(top, below), [255, 255, 255, 1]), ink = color(style.color).slice();
          ink[3] *= opacity;
          const [a, b] = [light(over(ink, back)), light(back)].sort((x, y) => y - x), ratio = (a + .05) / (b + .05);
          const size = parseFloat(style.fontSize), large = size >= 24 || size >= 18.66 && Number(style.fontWeight) >= 700;
          n++;
          if (size && ratio < (large ? 3 : 4.5)) out.push(`${ratio.toFixed(2)} ${e.tagName}${e.id && '#' + e.id}.${e.className} "${e.textContent.trim().slice(0, 30)}"`);
        }
        return [n, out];
      });
      texts += count;
      poor.push(...[...new Set(bad)].slice(0, 5).map(b => `${theme} ${where || 'Overview'}: ${b}`));
    }
    for (const p of Object.values(pages)) await p.close2();
  }));
  assert.deepEqual(poor, []);
  pass(`${texts} texts in two themes have the contrast of WCAG AA`);
}

async function themes(browser) {
  for (const colorScheme of ['light', 'dark']) {
    const p = await open(browser, {...DESK, colorScheme}, 'run-the-chip.html'), now = () => p.evaluate(() => document.documentElement.dataset.theme);
    const other = colorScheme === 'dark' ? 'light' : 'dark';
    assert.equal(await now(), colorScheme, 'the first theme is not that of the system');
    await p.waitForFunction(() => document.getElementById('status').className === 'done', null, {timeout: 60_000});
    // What is drawn on a canvas changes too
    const dot = () => p.evaluate(() => { const c = document.getElementById('trace'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let sum = 0, n = 0; for (let k = 0; k < d.length; k += 4) if (d[k + 3] > 200) { sum += d[k]; n++; } return sum / n; });
    const before = await dot();
    await p.click('#theme');
    await p.waitForTimeout(150);
    assert.ok(Math.abs(await dot() - before) > 60, 'the waveform keeps its old colors');
    assert.equal(await p.getAttribute('#theme', 'aria-pressed'), String(other === 'dark'));
    await p.goto(URL + 'questions.html');
    assert.equal(await now(), other, 'the choice is forgotten on the next page');
    await p.emulateMedia({colorScheme: other});
    await p.emulateMedia({colorScheme});
    assert.equal(await now(), other, 'the system overrules the visitor');
    await p.close2();
    const q = await open(browser, {...DESK, colorScheme}, 'questions.html');
    await q.emulateMedia({colorScheme: other});
    await q.waitForFunction(want => document.documentElement.dataset.theme === want, other);
    await q.close2();
  }
  pass('the theme follows the system until a visitor chooses one, and is remembered; the waveform follows');
}

async function drawer(browser) {
  const p = await open(browser, PHONE, 'limitations.html'), focus = () => p.evaluate(() => document.activeElement.id || document.activeElement.textContent.trim());
  const shown = () => p.evaluate(() => getComputedStyle(document.getElementById('sidebar')).visibility === 'visible');
  assert.equal(await shown(), false);
  await p.focus('#menu');
  await p.keyboard.press('Enter');
  assert.ok(await shown());
  assert.equal(await focus(), 'close');
  assert.equal(await p.getAttribute('#menu', 'aria-expanded'), 'true');
  assert.ok(await p.evaluate(() => document.querySelector('.body').inert), 'the page behind the drawer takes the focus');
  if (kind !== 'webkit') for (const key of ['Shift+Tab', 'Tab', 'Tab', 'Tab', 'Tab', 'Tab']) {
    await p.keyboard.press(key);
    assert.ok(await p.evaluate(() => document.getElementById('sidebar').contains(document.activeElement)), 'the focus leaves the open drawer');
  }
  await p.keyboard.press('Escape');
  await p.waitForFunction(() => getComputedStyle(document.getElementById('sidebar')).visibility === 'hidden');
  assert.equal(await focus(), 'menu');
  assert.equal(await p.getAttribute('#menu', 'aria-expanded'), 'false');
  await p.click('#menu');
  await p.locator('#shade').click({position: {x: 370, y: 500}});
  await p.waitForFunction(() => getComputedStyle(document.getElementById('sidebar')).visibility === 'hidden');
  await p.click('#menu');
  await p.getByRole('link', {name: 'Host Interface'}).click();
  await p.waitForURL(/host-interface/);
  assert.equal(await shown(), false);
  await p.close2();
  // On a large screen it is there from the start, and can be folded away
  const q = await open(browser, DESK, 'inside.html'), wide = () => q.evaluate(() => document.querySelector('main').getBoundingClientRect().width);
  const before = await wide();
  await q.click('#menu');
  assert.ok(await wide() > before + 60);
  await q.goto(URL + 'write-a-program.html');
  assert.equal(await q.getAttribute('#menu', 'aria-expanded'), 'false', 'the folded sidebar is forgotten');
  await q.click('#menu');
  assert.ok(await q.isVisible('#sidebar'));
  // The current page is in view in a long sidebar
  await q.setViewportSize({width: 1280, height: 600});
  await q.goto(URL + 'questions.html');
  assert.ok(await q.$eval('.side [aria-current]', a => a.getBoundingClientRect().bottom < innerHeight && a.getBoundingClientRect().top > 100));
  await q.close2();
  pass('the drawer opens, keeps the focus, closes with Escape and gives the focus back; the sidebar folds');
}

async function search(browser) {
  const p = await open(browser, DESK, 'board/');
  await p.keyboard.press('Control+k');
  await p.waitForSelector('#search[open]');
  const ask = async words => { await p.fill('#search input', words); await p.waitForTimeout(120); return p.$$eval('#search li a', all => all.map(a => a.getAttribute('href'))); };
  await p.waitForFunction(() => !/Loading/.test(document.querySelector('#search p').textContent));
  for (const [words, want] of [['limitations', 'limitations.html'], ['virtual board', 'board/'], ['machine model', 'instruction-set.html#1-machine-model'], ['thermostat', 'find-the-line.html'],
                               ['invent', 'invent-a-protocol.html'], ['PIO', 'architecture.html'], ['oversampled', 'host-interface.html']])
    assert.ok((await ask(words)).slice(0, 5).some(a => a.replace(/^\.\.\//, '').startsWith(want)), `${words}: ${(await ask(words)).slice(0, 5)}`);
  assert.deepEqual(await ask('xyzzyplugh'), []);
  assert.match(await p.textContent('#search p'), /Nothing found/);
  await ask('<img src=x onerror=alert(1)>');
  await ask('machine model');
  await p.keyboard.press('ArrowDown');
  assert.equal(await p.getAttribute('#search input', 'aria-activedescendant'), 'hit-1');
  await p.keyboard.press('ArrowUp');
  await p.keyboard.press('Enter');
  await p.waitForURL(/instruction-set\.html#1-machine-model/);
  await p.focus('.side .find');
  await p.keyboard.press('Enter');
  await p.waitForSelector('#search[open]');
  assert.equal(await p.evaluate(() => document.activeElement.type), 'search');
  await p.keyboard.press('Escape');
  await p.waitForSelector('#search[open]', {state: 'detached'}).catch(() => {});
  assert.equal(await p.evaluate(() => document.getElementById('search').open), false);
  assert.ok(await p.evaluate(() => document.activeElement.classList.contains('find')), 'the focus is lost after the search');
  await p.close2();
  const q = await open(browser, PHONE, '');
  await q.click('.top .find');
  await q.fill('#search input', 'breakpoint');
  await q.waitForSelector('#search li');
  assert.equal(await q.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0);
  await q.close2();
  pass('the search finds documents and demos, by keyboard and on a phone');
}

async function contents(browser) {
  const p = await open(browser, DESK, 'instruction-set.html'), here = () => p.textContent('.toc .here');
  await p.evaluate(() => document.getElementById('4-instructions').scrollIntoView());
  await p.waitForFunction(() => document.querySelector('.toc .here')?.textContent === '4. Instructions');
  await p.getByRole('navigation', {name: 'On This Page'}).getByRole('link', {name: '4.5 Lanes'}).click();
  await p.waitForFunction(() => document.querySelector('.toc .here')?.textContent === '4.5 Lanes');
  assert.ok(await p.evaluate(() => document.getElementById('45-lanes').getBoundingClientRect().top >= 57), 'the bar covers the heading');
  await p.evaluate(() => scrollTo(0, 1e6));
  await p.waitForFunction(() => document.querySelector('.toc li:last-child .here'));
  assert.ok(await here());
  await p.setViewportSize({width: 800, height: 900});
  await p.waitForFunction(() => !document.querySelector('.toc details').open);
  await p.locator('.toc summary').click();
  assert.ok(await p.isVisible('.toc a >> nth=2'));
  // All pages in the order of the sidebar, by Next alone
  await p.goto(URL);
  for (const where of PAGES.slice(1)) {
    await p.press('.turn .next', 'Enter');
    await p.waitForURL(URL + where);
  }
  assert.equal(await p.locator('.turn .next').count(), 0);
  // A table that is too wide or too long scrolls in its own box
  await p.setViewportSize({width: 390, height: 844});
  await p.goto(URL + 'evidence.html');
  assert.ok(await p.$$eval('.table', all => all.some(t => t.scrollWidth > t.clientWidth) && all.every(t => getComputedStyle(t).overflowX === 'auto')));
  await p.close2();
  pass('On This Page follows the text, Next goes through all pages, tables scroll in their boxes');
}

// A page loads the scripts that it needs, and shows its first screen fast.
// Without a graphics card a picture of the layout takes long. The page must not send the next one before it is done,
// or the whole browser waits behind the queue (4 seconds for a click, on 2026-12-31).
async function queue(browser) {
  for (const where of ['', 'inside.html']) {
    const p = await open(browser, DESK);
    await p.addInitScript(() => {
      const gl = WebGL2RenderingContext.prototype, wait = gl.clientWaitSync, send = gl.fenceSync;
      window.sent = 0; window.stuck = false;
      gl.fenceSync = function (...a) { window.sent++; return send.apply(this, a); };
      gl.clientWaitSync = function (...a) { return window.stuck ? this.TIMEOUT_EXPIRED : wait.apply(this, a); };
    });
    await p.goto(URL + where);
    const more = n => p.waitForFunction(n => window.sent > n, n, {timeout: 60_000});
    await more(2);
    await p.evaluate(() => { window.stuck = true; });
    await p.waitForTimeout(300);
    const before = await p.evaluate(() => window.sent);
    for (const width of [1000, 1100, 1200, 1300, 1440]) { await p.setViewportSize({width, height: 900}); await p.waitForTimeout(100); }
    await p.waitForTimeout(1000);
    const sent = await p.evaluate(() => window.sent) - before;
    assert.equal(sent, 0, `${where || 'the Overview'} sends ${sent} pictures while one is still being drawn`);
    await p.evaluate(() => { window.stuck = false; });
    await more(before);
    await p.close2();
  }
  pass('the layout waits for a slow machine, and goes on when it is ready');
}

async function light(browser) {
  const FRAME = ['frame.js'], THEIRS = {
    '': ['livedie.js', 'die.mjs', 'die_decode.mjs', 'dieview.js', 'stage.js'], 'getting-started.html': [], 'writeup.html': [], 'on-a-real-wire.html': [], 'real-hardware.html': [], 'how-it-works.html': [],
    'architecture.html': [], 'instruction-set.html': [], 'evidence.html': [], 'images/': [], 'find-the-line.html': ['code.js'], 'who-computed-it.html': ['who.js', 'code.js', 'bugs.js'], 'real-bugs.html': ['code.js', 'bugs.js'], '37-protocols.html': ['exam.js'],
  };
  const slow = [];
  for (const [where, own] of Object.entries(THEIRS)) {
    const p = await open(browser, DESK), scripts = [];
    p.on('request', r => { if (/\.m?js(\?|$)/.test(r.url())) scripts.push(new globalThis.URL(r.url()).pathname.split('/').at(-1)); });
    await p.goto(URL + where, {waitUntil: 'networkidle'});
    assert.deepEqual([...new Set(scripts)].filter(s => !/worker/.test(s)).sort(), [...FRAME, ...own].sort(), where || 'the Overview');
    const paint = await p.evaluate(() => performance.getEntriesByName('first-contentful-paint')[0]?.startTime);
    if (paint !== undefined) slow.push([Math.round(paint), where || 'the Overview']);
    await p.close2();
  }
  slow.sort((a, b) => b[0] - a[0]);
  if (slow.length) assert.ok(slow[0][0] < 1000, `the first screen of ${slow[0][1]} takes ${slow[0][0]} ms`);
  pass(`${Object.keys(THEIRS).length} pages load their own scripts and no other${slow.length ? `; the slowest first screen took ${slow[0][0]} ms (${slow[0][1]})` : ''}`);
}

(async () => {
  const browser = await engine.launch(kind === 'chromium' ? {args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist']} : kind === 'firefox' ? {firefoxUserPrefs: {'webgl.force-enabled': true, 'webgl.disabled': false}} : {}), only = process.argv[3];
  const all = {old, sizes, contrast, themes, drawer, search, contents, light, queue};
  for (const [name, test] of Object.entries(all)) if (!only || only === name) await test(browser);
  await browser.close();
})().catch(e => { console.error('FAIL', e); process.exit(1); });
