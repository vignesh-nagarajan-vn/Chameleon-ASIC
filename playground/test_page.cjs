// Every demo of the website in a real browser. Not part of test.sh, which needs no browser: the workflow runs it.
//   python3 playground/site.py && python3 -m http.server 8783 --bind 127.0.0.1 --directory playground/site &
//   node playground/test_page.cjs [URL [PART]]        needs playwright
// BROWSER=firefox or webkit takes another browser. PART runs one part, so that several can run side by side.
const kind = process.env.BROWSER || 'chromium', {[kind]: engine} = require('playwright');
const assert = require('node:assert');
const URL = process.argv[2] ?? 'http://127.0.0.1:8783/';
const DESK = {viewport: {width: 1440, height: 900}};
const PHONE = {viewport: {width: 390, height: 844}, hasTouch: true, ...(kind !== 'firefox' && {isMobile: true})};      // Firefox has no mobile mode
const LONG = kind === 'chromium' ? 60_000 : 180_000;     // the chip runs several times slower in the others
const TOO_FAST = 'bullet train';                      // words whose protocol the compiler refuses
const pass = text => console.log('PASS ' + text);

// `where` is a page of the site, with what comes after it
async function page(browser, options, where) {
  const context = await browser.newContext(options);
  const p = await context.newPage();
  p.faults = [];
  // Firefox and WebKit call it an error when a visitor leaves a page that still loads
  const left = text => kind !== 'chromium' && /NS_BINDING_ABORTED|due to access control checks|Importing a module script failed|NetworkError when attempting to fetch resource/.test(text);
  const fault = text => { if (!left(text)) p.faults.push(text); };
  p.on('pageerror', e => fault(e.message));
  p.on('console', m => { if (m.type() === 'error' && !/404/.test(m.text())) fault(m.text()); });
  await p.goto(URL + where);
  p.close2 = async () => { assert.deepEqual(p.faults, []); await context.close(); };
  p.state = () => p.textContent('#ed-state');
  p.done = () => p.waitForFunction(() => /^(Done|Not run|Stopped|This link)/.test(document.getElementById('ed-state')?.textContent ?? ''), null, {timeout: LONG});
  // The run that an action starts, and not the one before it.
  p.after = async action => {
    await p.evaluate(() => { document.getElementById('ed-state').textContent = '-'; });
    await action();
    await p.done();
    return p.state();
  };
  p.read = () => p.$$eval('#ed-decoded button', all => all.map(b => b.textContent));
  p.notes = () => p.textContent('#ed-notes');
  p.fits = async () => assert.equal(await p.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0, 'the page scrolls sideways');
  return p;
}
// What the editor says about late edges, and the verdict of formal/ontime/gate.py for the five starts.
const checked = p => p.textContent('#ed-checked');
const VERDICT = {UART: /^Checked: no pin edge/, SPI: /^Checked, and an edge can come late\. Line 13 of spi_controller\.cham .* waits for the host/,
  'UART receiver': /^Checked: no pin edge/, 'Race, made up': /^Checked, and an edge can come late\. Line 11 of race\.cham .* waits for the host/,
  'Square wave': /^Checked: no pin edge/};
const button = (p, name) => p.locator('#editor').getByRole('button', {name, exact: true});

async function load(browser) {
  const count = [];
  for (const [where, ready] of [['', () => document.querySelector('#livedie.live, #livedie.still')], ['run-the-chip.html', () => document.getElementById('status').className === 'done']]) {
    const context = await browser.newContext(DESK), p = await context.newPage(), files = [];
    p.on('response', r => files.push(r.url()));
    await p.goto(URL + where);
    await p.waitForFunction(ready, null, {timeout: LONG});
    const early = files.filter(f => /editor|asm|starts|try\.mjs|waves|replay/.test(f));
    assert.deepEqual(early, [], 'the first load fetches the editor or a recording');
    count.push(files.length);
    await context.close();
  }
  pass(`the first load fetches ${count.join(' and ')} files and nothing of the editor or the recordings`);
}

// The bar on top: its parts next to each other, and never into each other or out of the page.
async function header(browser) {
  const context = await browser.newContext(DESK), p = await context.newPage();
  await p.goto(URL + 'getting-started.html');
  for (const width of [320, 390, 600, 601, 760, 800, 900, 960, 1000, 1023, 1024, 1060, 1100, 1239, 1240, 1280, 1440]) {
    await p.setViewportSize({width, height: 800});
    const [side, gaps] = await p.evaluate(() => {
      const all = [...document.querySelector('.top').children].filter(e => e.offsetWidth).map(e => e.getBoundingClientRect());
      return [document.documentElement.scrollWidth - innerWidth, all.slice(1).map((b, k) => Math.round(b.left - all[k].right))];
    });
    assert.ok(side <= 0, `${width}: the page scrolls sideways`);
    assert.ok(gaps.length >= 3 && gaps.every(g => g >= 0), `${width}: the parts of the bar are ${gaps} pixels apart`);
  }
  await context.close();
  pass('the parts of the bar keep their distance at 17 widths');
}

async function everyStart(browser, name, options) {
  const p = await page(browser, options, 'write-a-program.html#try');
  await p.done();
  const want = {UART: "'H' 0x48,'i' 0x69,'!' 0x21", SPI: '0x9F,0x12,\'4\' 0x34', 'UART receiver': "'H' 0x48,'e' 0x65,'l' 0x6C,'l' 0x6C,'o' 0x6F",
                'Race, made up': '13,11,16,15,3,1,3,7', 'Square wave': '5,5,5,5'};
  for (const [start, read] of Object.entries(want)) {
    const said = await p.after(() => button(p, start).click());
    assert.match(said, /^Done/);
    assert.equal((await p.read()).join(), read, start);
    assert.match(await checked(p), VERDICT[start]);
    assert.match(await checked(p), /The chip cannot refuse a program/);
    await p.fits();
  }
  await p.after(() => button(p, 'UART').click());
  const plain = await p.inputValue('#ed-source');
  await p.after(() => button(p, 'Add a parity bit').click());
  assert.match(await p.inputValue('#ed-source'), /even parity bit/);
  assert.match(await checked(p), /^Changed, so not checked/);
  assert.equal(await p.inputValue('#ed-parity'), 'even');
  assert.equal((await p.read()).join(), want.UART);
  await p.after(() => button(p, 'Send the highest bit first').click());
  assert.equal((await p.read()).join(), '0x12,0x96,0x84');
  await p.after(() => button(p, 'Wait for a ready line').click());
  assert.equal((await p.$$('.ed-signal')).length, 1);
  for (const edit of ['Add a parity bit', 'Send the highest bit first', 'Wait for a ready line']) await p.after(() => button(p, edit).click());
  assert.equal(await p.inputValue('#ed-source'), plain, 'taking the edits back restores the source');
  assert.match(await checked(p), VERDICT.UART);
  await p.evaluate(() => { document.querySelector('.ed-set').open = true; });      // closed on a phone
  await p.fill('#ed-tx', '0x12');
  assert.match(await checked(p), VERDICT.UART, 'the gate does not look at the words of the host');
  await p.fill('#ed-div', '31');
  assert.match(await checked(p), /^Changed, so not checked/);
  await p.click('#ed-reset');
  assert.match(await checked(p), VERDICT.UART);
  await p.fits();
  await p.close2();
  pass(`${name}: 5 starts and 3 edits, made and taken back, and if an edge can be late`);
}

async function mistakes(browser) {
  const p = await page(browser, DESK, 'write-a-program.html#try');
  await p.done();
  const source = async text => { await p.fill('#ed-source', text); await p.waitForTimeout(260); };
  await source('.program p\n    set pindirs, 1, 1\n    sett x, 3\n');
  assert.equal(await p.textContent('#ed-problem'), "Line 3: unknown instruction 'sett'");
  assert.equal(await p.getAttribute('#ed-source', 'aria-invalid'), 'true');
  await p.click('#ed-goto');
  assert.equal(await p.evaluate(() => { const s = document.getElementById('ed-source'); return s.value.slice(s.selectionStart, s.selectionEnd); }), '    sett x, 3');
  assert.match(await p.after(() => p.click('#ed-run')), /^Not run. Line 3/);
  const big = '.program p\n' + 'nop\n'.repeat(1025);
  await source(big);
  assert.match(await p.after(() => p.click('#ed-run')), /Line 1026: program memory full \(1024 words\)/);
  await source('.program p\n    set pindirs, 1, 1\nloop:\n    jmp loop\n');
  await p.after(() => p.click('#ed-run'));
  assert.match(await p.notes(), /endless loop/);
  await source('.program p\n    set pindirs, 1, 1\n    pull block\n');
  await p.fill('#ed-tx', '');
  await p.after(() => p.click('#ed-run'));
  assert.match(await p.notes(), /waits for a TX word at line 3, and there are none/);
  await p.fill('#ed-us', '9999999');
  assert.match(await p.after(() => p.click('#ed-run')), /^Not run. The run time is from 1 to 5,000/);
  await source('');
  assert.match(await p.after(() => p.click('#ed-run')), /There is no program yet/);
  assert.equal(await p.evaluate(() => document.querySelector('#ed-notes').children.length), 0);
  await p.after(() => button(p, 'Start over').click());
  assert.deepEqual(await p.read(), ["'H' 0x48", "'i' 0x69", "'!' 0x21"]);
  assert.match(await p.after(() => button(p, 'Bring my version back').click()), /^Not run/);
  assert.equal(await p.inputValue('#ed-source'), '');
  // The longest run: the page has to answer meanwhile, and Stop has to work.
  await source('.program p\n    set pindirs, 1, 1\nl:  set pins, 1, 1\n    set pins, 1, 0\n    jmp l\n' + '    .word 0\n'.repeat(1019));
  await p.fill('#ed-us', '5000');
  await p.fill('#ed-div', '1');
  await p.evaluate(() => {
    window.late = 0;
    let last = performance.now();
    window.beat = setInterval(() => { const now = performance.now(); window.late = Math.max(window.late, now - last - 10); last = now; }, 10);
  });
  const said = await p.after(() => p.click('#ed-run'));
  const late = await p.evaluate(() => { clearInterval(window.beat); return Math.round(window.late); });
  assert.match(said, /^Done. 5,000 µs/);
  assert.ok(late < 400, `the page froze for ${late} ms`);
  await p.click('#ed-run');
  await p.waitForTimeout(150);
  await p.click('#ed-stop');
  assert.match(await p.state(), /^Stopped/);
  assert.ok(await p.isVisible('#ed-run'));
  assert.match(await p.after(() => button(p, 'Square wave').click()), /^Done/);
  await p.close2();
  pass(`mistakes are named, the longest run (${said}) blocked the page for ${late} ms at most, Stop works`);
}

async function links(browser) {
  const p = await page(browser, {...DESK, ...(kind === 'chromium' && {permissions: ['clipboard-read', 'clipboard-write']})}, 'write-a-program.html#try');
  // The other two let no script read the clipboard, so the test keeps what the page writes
  if (kind !== 'chromium') await p.evaluate(() => {
    let kept = '';
    Object.defineProperty(navigator, 'clipboard', {value: {writeText: async text => { kept = text; }, readText: async () => kept}});
  });
  await p.done();
  await p.after(() => button(p, 'Race, made up').click());
  await p.fill('#ed-source', (await p.inputValue('#ed-source')).replace('.program race', '.program <img src=x onerror=alert(1)>'));
  await p.fill('#ed-source', (await p.inputValue('#ed-source')).replace('.program <img src=x onerror=alert(1)>', '; <img src=x onerror=alert(1)> é\n.program race'));
  await p.fill('#ed-tx', '0x1234');
  await p.click('#ed-link');
  await p.waitForFunction(() => document.getElementById('ed-link').textContent === 'Link copied');
  const link = await p.evaluate(() => navigator.clipboard.readText());
  assert.match(link, /\/write-a-program\.html#try=/);
  const source = await p.inputValue('#ed-source');
  const q = await page(browser, PHONE, 'write-a-program.html' + new globalThis.URL(link).hash);
  await q.waitForSelector('#ed-state', {state: 'attached'});
  await q.done();
  assert.equal(await q.inputValue('#ed-source'), source);
  assert.equal((await q.read()).join(), '2,3,4,5');
  assert.equal(await button(q, 'From the link').getAttribute('aria-pressed'), 'true');
  assert.ok(await q.evaluate(() => Math.abs(document.getElementById('try').getBoundingClientRect().top) < 80), 'the link does not lead to the editor');
  // A damaged link, pasted into an open page, says so and changes nothing.
  await q.evaluate(() => { document.getElementById('ed-state').textContent = '-'; location.hash = location.hash.slice(0, -9); });
  await q.done();
  assert.match(await q.state(), /^This link is damaged/);
  assert.equal(await q.inputValue('#ed-source'), source);
  await q.close2();
  const r = await page(browser, DESK, 'write-a-program.html#try=1.AAAA');
  await r.waitForSelector('#ed-state');
  await r.done();
  assert.match(await r.state(), /^This link/);
  assert.match(await r.inputValue('#ed-source'), /uart_tx/);
  await r.close2();
  await p.close2();
  pass(`a link of ${link.length} characters opens the same program, a damaged one is refused`);
}

// From the top of the page, with nothing but the keyboard.
async function keyboard(browser) {
  const p = await page(browser, {...DESK, reducedMotion: 'reduce'}, '');
  const tab = async (id, most) => {
    for (let k = 0; k < most; k++) {
      if (await p.evaluate(want => document.activeElement?.id === want || document.activeElement?.textContent === want, id)) return;
      await p.keyboard.press('Tab');
    }
    throw Error(`Tab does not reach ${id}`);
  };
  if (kind === 'webkit') await p.getByRole('link', {name: 'Write a Program', exact: true}).first().focus();     // Safari's Tab skips links, unless a setting is on
  else await tab('Write a Program', 20);
  await p.keyboard.press('Enter');
  await p.waitForURL(/write-a-program\.html/);
  await p.done();
  await tab('ed-source', 200);
  await p.keyboard.press('Control+End');
  await p.keyboard.type('nonsense');
  await p.waitForTimeout(260);
  assert.match(await p.textContent('#ed-problem'), /unknown instruction 'nonsense'/);
  for (let k = 0; k < 8; k++) await p.keyboard.press('Backspace');
  await p.after(() => p.keyboard.press('Control+Enter'));
  await tab('ed-run', 3);
  await p.after(() => p.keyboard.press('Enter'));
  assert.ok(['ed-run', 'ed-stop'].includes(await p.evaluate(() => document.activeElement.id)), 'the focus is lost after a run');
  await tab('ed-tx', 8);
  await p.keyboard.press('Control+A');
  await p.keyboard.type("'Ok'");
  await tab('Add a signal', 3);
  await p.keyboard.press('Enter');
  assert.equal(await p.evaluate(() => document.activeElement.className), 'pin');
  await tab('Add a parity bit', 60);
  await p.after(() => p.keyboard.press('Space'));
  assert.deepEqual(await p.read(), ["'O' 0x4F", "'k' 0x6B"]);
  await tab('ed-waves', 12);
  const outline = await p.$eval('#ed-waves', c => getComputedStyle(c).outlineStyle);
  assert.equal(outline, 'solid', 'the waveform shows no focus');
  const before = await p.textContent('#ed-cursor');
  await p.keyboard.press('+');
  await p.keyboard.press('ArrowRight');
  assert.match(await p.textContent('#ed-cursor'), /tick \d+ · pin 0 [01]/);
  assert.notEqual(await p.textContent('#ed-cursor'), before);
  await p.close2();
  pass('keyboard only, with reduced motion: write, run, a setting, a signal, an edit, the waveform');
}

// The sealed protocols: every one of them, or a few and then with a line out.
async function sealed(browser, name, options, some) {
  const p = await page(browser, options, '37-protocols.html'), names = some ?? await p.$$eval('#names a', all => all.map(a => a.textContent));
  const after = async action => {
    await p.evaluate(() => { const s = document.getElementById('rp-state'); if (s) s.textContent = '-'; });
    await action();
    await p.waitForFunction(() => /recording on|are equal on|did not|loads nothing/.test(document.getElementById('rp-state')?.textContent), null, {timeout: LONG});
    return p.textContent('#rp-state');
  };
  const times = [];
  for (const id of names) {
    const link = p.locator('#names').getByRole('link', {name: id, exact: true});
    assert.match(await after(() => link.click()), /^The chip sends what its test recorded: all 24 output pins are equal on [\d,]+ clocks\.$/, id);
    assert.equal(await link.getAttribute('aria-current'), 'true');
    times.push([Number(/([\d.]+) s here/.exec(await p.textContent('#rp-note'))[1]), id]);
    await p.fits();
  }
  if (some) {
    await p.selectOption('#rp-line', {index: 3});
    const said = await after(() => p.click('#rp-run'));
    assert.match(said, /^Without line \d+ of \w+\.cham, the chip differs from the recording on [\d,]+ clocks?, first at/);
    await p.click('#rp-first');
    await p.fits();
    await p.click('#rp-close');
    assert.equal(await p.isVisible('#sealed'), false);
    assert.equal(await p.evaluate(() => document.activeElement.textContent), names.at(-1));
    await p.keyboard.press('Enter');
    await p.waitForSelector('#sealed:not([hidden])');
  }
  await p.close2();
  times.sort((a, b) => b[0] - a[0]);
  pass(`${name}: ${names.length} recorded protocols equal their recordings${some ? ', a line taken out does not' : ''}; the slowest ran ${times[0][0]} s (${times[0][1]}), the middle one ${times[times.length >> 1][0]} s`);
}

// "Who Computed It?": three bugs, each step by tap and by keyboard, and the fix
async function who(browser, name, options) {
  const p = await page(browser, options, 'who-computed-it.html');
  const cases = await p.$$eval('#cases button', all => all.map(b => b.dataset.case));
  for (const bug of cases) {
    await p.click(`#cases [data-case="${bug}"]`);
    await p.waitForFunction(() => document.querySelectorAll('#steps button').length === 1 && document.getElementById('ask').textContent === 'Who computed it?');
    assert.equal(await p.$$eval('#cases [aria-pressed=true]', all => all.map(b => b.dataset.case).join()), bug);
    assert.equal(await p.locator('#bus .bad').count(), 1);
    const sender = await p.textContent('#theline i');
    await p.click('#ask');
    const steps = await p.locator('#steps button').count();
    assert.ok(steps > 3);
    assert.notEqual(await p.textContent('#theline i'), sender);
    for (let k = 0; k < steps; k++) {
      await p.click(`#steps [data-step="${k}"]`);
      const line = await p.textContent('#theline i');
      assert.equal(await p.textContent('#listing-c .on i'), line);
      assert.match(await p.textContent(`#steps [data-step="${k}"]`), new RegExp(`:${line}, in `));
      await p.waitForFunction(() => {
        const pane = document.getElementById('listing-c').getBoundingClientRect(), row = document.querySelector('#listing-c .on').getBoundingClientRect();
        return row.top >= pane.top - 1 && row.bottom <= pane.bottom + 1;
      }, null, {timeout: 5_000});
    }
    await p.fits();
    await p.focus('#steps [data-step="0"]');
    for (let k = 1; k < steps + 2; k++) await p.keyboard.press('ArrowDown');
    assert.equal(await p.evaluate(() => document.activeElement.dataset.step), String(steps - 1));
    assert.equal(await p.$$eval('#steps [aria-pressed=true]', all => all.map(b => b.dataset.step).join()), String(steps - 1));
    await p.click('#ask');
    assert.match(await p.textContent('#says'), /^It was step \d, line \d+\./);
    assert.equal(await p.locator('#steps .answer-step').count(), 1);
    assert.ok(await p.locator('#listing-c .gone').count() && await p.locator('#listing-c .new').count());
    assert.equal(await p.locator('#bus .bad').count(), 0);
    await p.fits();
    await p.focus('#ask');
    await p.keyboard.press('Enter');
    assert.equal(await p.locator('#steps button').count(), 1);
  }
  await p.close2();
  pass(`${name}: ${cases.length} bugs, every step back from the byte by tap and by keyboard, and the fix`);
}

// The opening: every byte, the button, the keyboard, and a page without JavaScript.
async function opening(browser, name, options) {
  const p = await page(browser, options, 'find-the-line.html');
  await p.waitForSelector('#bus button');
  const source = (await p.textContent('#listing-c')).length, line = () => p.$eval('#theline i', i => Number(i.textContent));
  assert.ok(source > 500);
  // Who wrote the 21? One tap, and the answer is on the screen without scrolling.
  const top = await p.$eval('#ask', b => b.getBoundingClientRect().bottom);
  assert.ok(top < options.viewport.height, 'the button is below the first screen');
  assert.equal(await p.textContent('#ask'), 'Who wrote the 21?');
  assert.equal(await line(), 36);
  await p.click('#ask');
  assert.equal(await line(), 30);
  assert.match(await p.textContent('#says'), /^save_reading\(\) did/);
  assert.match(await p.textContent('#gdbdid'), /^reverse-continue$/);
  if (options.viewport.width > 700) assert.ok(await p.$eval('#theline', d => d.getBoundingClientRect().bottom < innerHeight));
  await p.fits();
  await p.click('#ask');
  assert.match(await p.textContent('#says'), /the memory answers 80/);
  await p.click('#ask');
  assert.equal(await p.textContent('#ask'), 'Who wrote the 21?');
  // Every byte: the callout, the listing and the call stack name one line, and it is on view
  for (const [k, want] of [44, 47, 30, 30, 30, 30, 36].entries()) {
    await p.click(`#bus [data-n="${k + 1}"]`);
    assert.equal(await line(), want, `byte ${k + 1}`);
    assert.equal(await p.textContent('#listing-c .on i'), String(want));
    assert.equal(await p.textContent('#stack .on a'), `thermostat.c:${want}`);
    assert.equal(await p.$$eval('#bus [aria-pressed=true]', all => all.map(b => b.dataset.n).join()), String(k + 1));
    await p.waitForFunction(() => {
      const pane = document.getElementById('listing-c').getBoundingClientRect(), row = document.querySelector('#listing-c .on').getBoundingClientRect();
      return row.top >= pane.top - 1 && row.bottom <= pane.bottom + 1;
    }, null, {timeout: 5_000});
  }
  // Keyboard only
  await p.focus('#ask');
  await p.keyboard.press('Enter');
  assert.equal(await line(), 30);
  await p.keyboard.press('Tab');
  assert.equal(await p.evaluate(() => document.activeElement.dataset.n), '1');
  await p.keyboard.press('ArrowRight');
  assert.equal(await line(), 47);
  assert.equal(await p.evaluate(() => document.activeElement.dataset.n), '2');
  for (let k = 0; k < 9; k++) await p.keyboard.press('ArrowRight');
  assert.equal(await line(), 36);
  await p.close2();
  // Without JavaScript, and when the recording does not load
  for (const kind of ['off', 'missing']) {
    const context = await browser.newContext({...options, javaScriptEnabled: kind !== 'off'}), q = await context.newPage();
    await q.route('**/code.json*', r => r.abort());
    await q.goto(URL + 'find-the-line.html');
    await q.locator('#codepicture').scrollIntoViewIfNeeded();
    await q.waitForFunction(() => document.getElementById('codepicture').naturalWidth === 1200).catch(() => {});
    assert.ok(await q.isVisible('#codepicture') && !await q.isVisible('#code'), `JavaScript ${kind}: no picture`);
    await context.close();
  }
  pass(`${name}: the opening names the right line for 7 bytes, by tap and by keyboard, and shows a picture without JavaScript`);
}

// The bugs of others: the wrong byte first, then a guess, the line, the fix, and back to the thermostat.
async function bugs(browser, name, options) {
  const p = await page(browser, options, 'find-the-line.html'), files = [];
  await p.waitForSelector('#bus button');                    // a load that is cut off is an error in Firefox and WebKit
  p.on('request', r => files.push(r.url()));
  await p.reload();
  await p.waitForSelector('#bus button');
  assert.deepEqual(files.filter(f => /bugs?[.-]/.test(f)), [], 'a visitor of the thermostat loads no other bug');
  await p.goto(URL + 'real-bugs.html');
  await p.waitForSelector('#code.real #bus .bad');
  const cases = await p.$$eval('#cases [data-case]', all => all.map(b => b.dataset.case).filter(Boolean));
  assert.deepEqual(files.filter(f => /bug-/.test(f)).map(f => /bug-(\w+)\.json/.exec(f)[1]), [cases[0]], 'only the first bug loads before a visitor asks');
  for (const [k, bug] of cases.entries()) {
    const button = p.locator(`#cases [data-case="${bug}"]`);
    await p.evaluate(() => { document.querySelector('#bus *').dataset.before = ''; });
    if (k) await button.click();
    else { await button.focus(); await p.keyboard.press('Enter'); }
    // Also the bug that is on the page loads again, so wait until the old bus is gone: an answer before that is taken away.
    await p.waitForFunction(() => document.querySelector('#code.real #bus .bad') && !document.querySelector('#bus [data-before]')
      && document.getElementById('ask').textContent === 'Ask Chameleon');
    assert.equal(await p.locator('#cases [aria-pressed=true]').count(), 1);
    assert.match(await p.textContent('#bus .bad b'), /^0x[0-9A-F]{2}$/);
    assert.equal(await p.locator('#listing-c .on').count(), 0, 'the answer is on the page before the question');
    await p.fits();
    if (k === 1) await p.click('#ask');
    else {                                                    // a guess: two lines down
      await p.focus('#listing-c [tabindex="0"]');
      await p.keyboard.press('ArrowDown');
      await p.keyboard.press('ArrowDown');
      await p.keyboard.press('Enter');
      assert.match(await p.textContent('#says'), /^You chose line \d+\. /);
      assert.equal(await p.evaluate(() => document.activeElement.id), 'ask');
    }
    const line = await p.textContent('#listing-c .on i');
    assert.equal(await p.textContent('#theline i'), line);
    assert.ok((await p.textContent('#stack .on a')).endsWith(':' + line));
    await p.fits();
    await p.click('#ask');
    assert.ok(await p.locator('#listing-c .new').count());
    assert.match(await p.getAttribute('#theline a', 'href'), /^https:\/\/github\.com\/zephyrproject-rtos\/zephyr\/commit\/[0-9a-f]{40}$/);
    assert.equal(await p.locator('#bus .bad, #bus .held').count(), 0);
    await p.fits();
  }
  await p.click('#cases [data-case=""]');
  assert.equal(await p.textContent('#ask'), 'Who wrote the 21?');
  await p.click('#ask');
  assert.match(await p.textContent('#says'), /^save_reading\(\) did/);
  await p.close2();
  pass(`${name}: ${cases.length} bugs of others, a guess, the line and the fix, and back`);
}

// The sections that were there before.
async function others(browser, name, options) {
  const p = await page(browser, options, 'run-the-chip.html');
  await p.waitForFunction(() => document.getElementById('status').className === 'done');
  for (const example of ['hex', 'i2c', 'capture', 'uart']) {
    await p.click(`#tabs [data-example=${example}]`);
    await p.waitForFunction(() => document.getElementById('status').className === 'done');
  }
  await p.fits();
  await p.goto(URL + 'pause-a-bus.html');
  await p.locator('#mine').click();
  await p.waitForSelector('#edit:not([hidden])', {timeout: LONG});
  await p.fill('#value', '77');
  await p.click('#edit button:not(#step)');
  await p.waitForFunction(() => document.getElementById('answer').textContent.startsWith('77'), null, {timeout: LONG});
  await p.locator('#type').scrollIntoViewIfNeeded();
  await p.waitForSelector('#change:not([hidden])', {timeout: LONG});
  await p.fill('#changed', 'ls -rl /data');
  await p.click('#change button');
  await p.waitForFunction(() => document.getElementById('got').textContent === 'ls -rl /data', null, {timeout: LONG});
  await p.locator('#key img').scrollIntoViewIfNeeded();
  await p.waitForFunction(() => document.querySelector('#key img').naturalWidth > 0 || document.querySelector('#key img').complete);
  await p.fits();
  await p.close2();
  pass(`${name}: the breakpoint, the serial line, the USB section and the four examples still work`);
}

// Invented protocols: the words in the box, two of the thousand, one that does not fit.
async function invented(browser, name, options) {
  const p = await page(browser, options, 'invent-a-protocol.html');
  await p.locator('#inventform').scrollIntoViewIfNeeded();
  const state = () => p.textContent('#inventstate');
  const done = () => p.waitForFunction(() => /twice|fit|wrong|failed|not start/.test(document.getElementById('inventstate').textContent), null, {timeout: LONG});
  await done();
  const seen = {};
  for (const words of [null, 'quiet comet', '8', '7', TOO_FAST]) {
    if (words) {
      await p.evaluate(() => { document.getElementById('inventstate').textContent = '-'; });
      await p.fill('#inventwords', words);
      await p.click('#inventform button[type=submit]');
      await done();
    }
    const fits = words !== TOO_FAST && words !== '7';       // 7 and 8 as in docs/random-protocols/results.json
    assert.equal(await state(), fits ? 'Sent and heard, twice' : 'Does not fit this chip', words);
    const facts = await p.textContent('#inventresult');
    assert.match(facts, fits ? /every level as the data sheet wants it/ : /^Reasonspeed: /);
    seen[await p.textContent('#inventsheet')] = true;
    await p.fits();
  }
  assert.equal(Object.keys(seen).length, 5, 'other words, another protocol');
  await p.close2();
  pass(`${name}: three invented protocols, sent and heard, and two that are refused`);
}

// The five recordings of real devices, and a choice while another one still plays.
async function real(browser, name, options) {
  const p = await page(browser, options, 'real-devices.html');
  await p.locator('#devicelist').scrollIntoViewIfNeeded();
  const done = () => p.waitForFunction(() => /Every|wrong|failed|not start/.test(document.getElementById('devicestate').textContent), null, {timeout: LONG});
  await p.waitForSelector('[data-device=caliper]');
  for (const [device, last, messages] of [['caliper', '123.45 mm', 2], ['charger', 'The new voltage is on', 4], ['fob', '3B 00344CE7', 3],
                                          ['remote', 'still down', 3], ['tv', 'private message', 3]]) {
    await p.click(`[data-device=${device}]`);
    await done();
    assert.equal(await p.textContent('#devicestate'), 'Every message heard', device);
    assert.equal(await p.locator('#devicesaid li').count(), messages, device);
    assert(( await p.textContent('#devicesaid li:last-child')).includes(last), device);
    assert.equal(await p.locator('#devicelist [aria-pressed=true]').count(), 1);
    await p.fits();
  }
  await p.close2();
  pass(`${name}: five recordings of real devices`);
}

// Two invented protocols and the chip between them, then a first one that is too fast.
async function translated(browser, name, options) {
  const p = await page(browser, options, 'translate.html');
  await p.locator('#transform').scrollIntoViewIfNeeded();
  const done = () => p.waitForFunction(() => /^Translated|fit|wrong|failed|not start/.test(document.getElementById('transstate').textContent), null, {timeout: LONG});
  await done();
  const said = new Set();
  for (const [from, to] of [[], ['quiet comet', 'amber kettle'], [TOO_FAST, 'amber kettle']]) {
    if (from) {
      await p.evaluate(() => { document.getElementById('transstate').textContent = '-'; });
      await p.fill('#transfrom', from);
      await p.fill('#transto', to);
      await p.click('#transform button[type=submit]');
      await done();
    }
    const fits = from !== TOO_FAST;
    assert.equal(await p.textContent('#transstate'), fits ? 'Translated' : 'Does not fit this chip', from);
    assert.match(await p.textContent('#transresult'), fits ? /every level as the second data sheet wants it/ : /Reasonspeed: /);
    said.add(await p.getAttribute('#transout path', 'd'));
    await p.fits();
  }
  assert.equal(said.size, 3, 'other words, another wire');
  await p.close2();
  pass(`${name}: two translations between invented protocols, and one that is refused`);
}

(async () => {
  const browser = await engine.launch(), only = process.argv[3];
  const all = {
    load: () => load(browser), header: () => header(browser), opening: () => opening(browser, 'desktop', DESK),
    who: () => who(browser, 'desktop', DESK), whoPhone: () => who(browser, 'phone', PHONE),
    openingPhone: () => opening(browser, 'phone, reduced motion', {...PHONE, reducedMotion: 'reduce'}),
    bugs: () => bugs(browser, 'desktop', DESK), bugsPhone: () => bugs(browser, 'phone, reduced motion', {...PHONE, reducedMotion: 'reduce'}),
    desk: () => everyStart(browser, 'desktop', DESK), phone: () => everyStart(browser, 'phone', PHONE),
    mistakes: () => mistakes(browser), links: () => links(browser), keyboard: () => keyboard(browser),
    sealed: () => sealed(browser, 'desktop', DESK),
    sealedPhone: () => sealed(browser, 'phone, reduced motion', {...PHONE, reducedMotion: 'reduce'}, ['tlc5620', 'tdm_audio', 'i2s']),
    invented: () => invented(browser, 'desktop', DESK), inventedPhone: () => invented(browser, 'phone', PHONE),
    real: () => real(browser, 'desktop', DESK), realPhone: () => real(browser, 'phone', PHONE),
    translated: () => translated(browser, 'desktop', DESK), translatedPhone: () => translated(browser, 'phone', PHONE),
    others: () => others(browser, 'desktop', DESK),
    othersPhone: () => others(browser, 'phone, reduced motion', {...PHONE, reducedMotion: 'reduce'}),
  };
  for (const [name, test] of Object.entries(all)) if (!only || only === name) await test();
  await browser.close();
})().catch(e => { console.error('FAIL', e); process.exit(1); });
