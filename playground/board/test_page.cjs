// The board's page in a browser: node playground/board/test_page.cjs URL
// BROWSER=firefox or webkit takes another browser. Needs playwright, or playwright-core and a browser in CHROME. A visitor sends Hello, types at the prompt with the keyboard, breaks
// a pin and sends Hello again. Another reads the thermometer, stops its bus and lights the LEDs. A third loads protocols. Wide and narrow, without errors on the page.
const {[process.env.BROWSER || 'chromium']: engine} = require(process.env.CHROME ? 'playwright-core' : 'playwright');
const url = process.argv[2] || 'http://127.0.0.1:8783/board/';

async function visit(browser, width, broken) {
  const page = await browser.newPage({viewport: {width, height: 900}});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('response', r => { if (r.status() >= 400) errors.push(r.status() + ' ' + r.url()); });
  const check = (ok, what) => { if (!ok) errors.push(what); };
  const done = (text) => page.waitForFunction(t => document.querySelector('#state').textContent.includes(t), text, {timeout: 400000});
  await page.goto(url);
  if (broken) await page.selectOption('#broken', broken);
  await page.focus('#uart');
  await page.keyboard.press('Enter');
  await done('UART: done');
  const score = await page.textContent('#score');
  check(score === (broken ? '0 PASS, 2 FAIL' : '2 PASS, 0 FAIL'), 'the score is ' + score);
  const spoken = await page.textContent('#console');
  check(spoken.includes('uart_loop.run(chip)'), 'the commands of bringup/README.md are not in the console');
  await page.focus('#command');
  await page.keyboard.type('print(6 * 7, tt.shuttle.find("chameleon"))');
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => /\n42 \[.*chameleon/.test(document.querySelector('#console').textContent), null, {timeout: 60000})
    .catch(() => errors.push('no answer at the prompt'));
  const high = await page.evaluate(() => [...document.querySelectorAll('.b-pin')].map(p => p.classList.contains('high')));
  check(high.length === 24 && high[7], 'CS (ui 7) should rest high');
  check(await page.evaluate(() => {
    const c = document.querySelector('#wave');
    return new Set(c.getContext('2d').getImageData(0, 0, c.width, c.height).data).size > 3;
  }), 'the picture is empty');
  check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'the page is wider than the screen');
  await page.close();
  console.log(`${width} pixels${broken ? ', ' + broken : ''}: ${errors.join('; ') || 'ok'}`);
  return errors.length;
}
async function devices(browser) {
  const page = await browser.newPage({viewport: {width: 390, height: 900}});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const done = (text) => page.waitForFunction(t => document.querySelector('#state').textContent.includes(t), text, {timeout: 400000});
  await page.goto(url + '#thermometer');       // a link that runs by itself
  await page.waitForSelector('#celsius', {state: 'visible', timeout: 400000});
  await page.focus('#celsius');               // before the script reads
  await page.keyboard.press('End');
  await done('Thermometer: done');
  if (!(await page.textContent('#console')).includes('125.00 degrees')) errors.push('the thermometer does not say 125.00');
  await page.click('#stopbus');
  await done('Breakpoint: done');
  const press = async (command, answer) => {
    await page.click(`.b-type button:text-is("${command}")`);
    await page.waitForFunction(t => document.querySelector('#console').textContent.includes(t), answer, {timeout: 100000})
      .catch(() => errors.push(command + ' did not print ' + answer));
  };
  if (!(await page.textContent('#console')).includes('The bus stands still')) errors.push('the bus did not stop');
  await page.focus('#celsius');
  await page.keyboard.press('Home');
  await press('go(91)', 'The controller reads 91.');
  await press('clear()', '>>> clear()');
  await press('read()', 'The controller reads -40.00');
  await page.click('#strip');
  await done('LEDs: done');
  const lights = await page.getAttribute('#lights', 'aria-label');
  if (!lights.endsWith('40 0 40, 30 20 0, 0 40 0, 0 0 40')) errors.push(lights);
  await page.close();
  console.log(`the devices on the header: ${errors.join('; ') || 'ok'}`);
  return errors.length;
}
// Two protocols that MicroPython loads, one that the compiler refuses, and one with a broken pin.
async function protocols(browser) {
  const page = await browser.newPage({viewport: {width: 390, height: 900}});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const says = text => page.waitForFunction(t => document.querySelector('#state').textContent.includes(t), text, {timeout: 400000});
  const load = async (known, number) => {
    await page.selectOption('#protocol', known);
    if (number) await page.fill('#number', String(number));
    await page.click('#load');
  };
  const read = () => page.$$eval('#reads .pass', rows => rows.length);
  await page.goto(url);
  await load('', 7);
  await says('refuses it');
  await load('', 9);
  await says('Protocol: done');
  if (await read() !== 3) errors.push('protocol 9: the circuit reads ' + await page.textContent('#reads'));
  if (await page.textContent('#score') !== '3 PASS, 0 FAIL') errors.push('protocol 9: ' + await page.textContent('#score'));
  if (!(await page.textContent('#sheet')).includes('whitened')) errors.push('no data sheet');
  await page.selectOption('#broken', 'uio0=0');
  await load('lin');
  await page.waitForFunction(() => !document.querySelector('#state').textContent.includes('done'));
  await says('Protocol: done');
  if (await read() !== 0) errors.push('LIN on a broken pin: the circuit reads ' + await page.textContent('#reads'));
  if (await page.textContent('#score') !== '0 PASS, 3 FAIL') errors.push('LIN on a broken pin: ' + await page.textContent('#score'));
  await page.close();
  console.log(`protocols: ${errors.join('; ') || 'ok'}`);
  return errors.length;
}
(async () => {
  const browser = await engine.launch(process.env.CHROME ? {executablePath: process.env.CHROME} : {});
  const bad = await Promise.all([visit(browser, 1280, ''), visit(browser, 390, 'uio0=0'), devices(browser), protocols(browser)]);
  await browser.close();
  process.exit(bad.some(Boolean) ? 1 : 0);
})();
