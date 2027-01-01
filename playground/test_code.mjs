// The opening of the page: does it name the right line for every byte?
// The truth is written here by hand, from reading the program. The recording
// (code.json) and what the page makes of it both have to agree with it.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {changes, rows, sentence as said, textOf, wire} from './web/bugs.js';
import {answer, callsHtml, codeOf, fileOf, listing as around, sentence as told, stepsHtml} from './web/who.js';
import {behind, busHtml, device, hex, lineHtml, register, sentence, sourceHtml, stackHtml, transfers, variablesHtml} from './web/code.js';

const read = path => readFileSync(new URL(path, import.meta.url));
const data = JSON.parse(read('./web/code.json'));
const source = String(read('../demos/wire-to-code/zephyr/thermostat.c'));
const STORE = 'i2c_reg_write_byte(bus, EEPROM, LIMIT, 80);', TEMP = 'i2c_reg_read_byte(bus, SENSOR, TEMPERATURE, &degrees);',
      SAVE = 'i2c_burst_write(bus, EEPROM, READING, reading, sizeof(reading));', LIMIT = 'i2c_reg_read_byte(bus, EEPROM, LIMIT, &alarm_at);';
const TRUTH = {
  // kind, device, register, value, function, line of C
  bug: [['write', 'memory', 0x18, 80, 'main', STORE], ['read', 'sensor', 0, 21, 'main', TEMP],
        ['write', 'memory', 0x1D, 25, 'save_reading', SAVE], ['write', 'memory', 0x1E, 9, 'save_reading', SAVE],
        ['write', 'memory', 0x1F, 41, 'save_reading', SAVE], ['write', 'memory', 0x18, 21, 'save_reading', SAVE],
        ['read', 'memory', 0x18, 21, 'update_alarm', LIMIT]],
  fixed: [['write', 'memory', 0x18, 80, 'main', STORE], ['read', 'sensor', 0, 21, 'main', TEMP],
          ['write', 'memory', 0x20, 25, 'save_reading', SAVE], ['write', 'memory', 0x21, 9, 'save_reading', SAVE],
          ['write', 'memory', 0x22, 41, 'save_reading', SAVE], ['write', 'memory', 0x23, 21, 'save_reading', SAVE],
          ['read', 'memory', 0x18, 80, 'update_alarm', LIMIT]],
};
const text = html => html.replace(/<[^>]+>/g, '').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&amp;/g, '&');

// The levels alone, read as I2C by a second decoder: 8 bits at rising SCL, then the ACK.
function levels(edges) {
  const bytes = [];
  let before = 3, bits = [];
  for (const [, now] of edges) {
    if (before & now & 1) { if ((before ^ now) & 2) bits = []; } else if (now & 1) {
      bits.push(now >> 1);
      if (bits.length === 8) bytes.push(parseInt(bits.join(''), 2));
      if (bits.length === 9) bits = [];
    }
    before = now;
  }
  return bytes;
}

assert.equal(data.source, source, 'the program has changed: record it again (demos/wire-to-code/export.py)');
for (const [name, truth] of Object.entries(TRUTH)) {
  const run = data.runs[name], bus = busHtml(run);
  const buttons = [...bus.matchAll(/<button .*?data-n="(\d+)".*?<b>(\d+)<\/b>/g)];
  assert.equal(run.places.length, truth.length);
  assert.deepEqual(buttons.map(m => [Number(m[1]), Number(m[2])]), truth.map((t, k) => [k + 1, t[3]]));
  const onWire = run.parts.filter(p => ['to', 'from', 'pointer', 'data'].includes(p[2]))
    .map(p => p[2] === 'to' ? p[3] << 1 : p[2] === 'from' ? p[3] << 1 | 1 : p[3]);
  assert.deepEqual(levels(run.edges), onWire, 'the levels in the file are not the bytes in the file');
  truth.forEach(([kind, where, reg, value, fn, code], k) => {
    const n = k + 1, page = behind(run, n, data.zephyr), {at} = page;
    assert.deepEqual([at.kind, device(at), register(at), at.value], [kind, where, reg, value], `${name}, byte ${n}`);
    const line = source.split('\n').findIndex(row => row.trim().startsWith(code)) + 1;
    assert.equal(source.split('\n').filter(row => row.trim().startsWith(code)).length, 1);
    // The three places where the page shows the line
    const lit = [...sourceHtml(data.source, page.line).matchAll(/<div class="on"[^>]*><i>(\d+)<\/i><code>(.*?)<\/code>/g)];
    assert.deepEqual(lit.map(m => [Number(m[1]), text(m[2]).trim().startsWith(code)]), [[line, true]], `${name}, byte ${n}`);
    assert.ok(text(lineHtml(data.source, page.line)).startsWith(line + code));
    const on = [...stackHtml(page).matchAll(/<li class="program on"><b>(\w+)<\/b>.*?>thermostat\.c:(\d+)</g)];
    assert.deepEqual(on.map(m => [m[1], Number(m[2])]), [[fn, line]]);
    // main is first, and the byte went through Zephyr's transfer function
    assert.equal(page.stack[0].name, 'main');
    assert.ok(page.stack.some(f => f.name === 'i2c_bitbang_transfer' && f.whose === 'Zephyr' &&
      f.link === `https://github.com/zephyrproject-rtos/zephyr/blob/${data.zephyr}/drivers/i2c/i2c_bitbang.c#L${f.line}`));
    assert.match(sentence(run, n, {repaired: name === 'fixed', source}), new RegExp(`\\b${value}\\b`));
  });
}
// The answer to the button, and the variables of that moment
const {bug, fixed} = data.runs;
assert.equal(bug.who, 6);
assert.match(sentence(bug, bug.who, {asked: true}), /^save_reading\(\) did\. .* from 0x1D .* ends at 0x1F, .* back to its start, 0x18\./);
assert.match(text(variablesHtml(behind(bug, bug.who))), /reading\{25, 9, 41, 21\}/);
assert.match(sentence(fixed, 7, {repaired: true, source}), /0x20 on, see line 15\. .* 80/);
assert.match(source.split('\n')[14], /#define READING +0x20/);
// The waveform: each piece ends at the level where the next one begins
for (const run of [bug, fixed]) {
  const pieces = transfers(run).map(t => t.parts);
  assert.deepEqual(pieces.map(p => p.length), [3, 4, 6, 5]);
  for (const parts of pieces) for (const line of ['sda', 'scl'])
    for (let k = 1; k < parts.length; k++) {
      const end = parts[k - 1][line].match(/[V ](\d+)(?=H[\d.]+$)/)[1], begin = parts[k][line].match(/^M0 (\d+)/)[1];
      assert.equal(end, begin, `${line} jumps between two pieces`);
    }
}
// Bugs that others made: the page against the recording of demos/real-bugs, which GDB, sigrok and a script judged
const names = [...String(read('./pages/real-bugs.html')).matchAll(/data-case="(\w+)"/g)].map(m => m[1]);
assert.equal(names.length, 3);
for (const name of names) {
  const bug = JSON.parse(read(`./web/bug-${name}.json`)), raw = JSON.parse(read(`../demos/real-bugs/web/${name}.json`));
  for (const key of ['driver', 'file', 'line', 'register', 'right', 'wrong', 'score', 'best', 'up']) assert.deepEqual(bug[key], raw[key], `${name}: ${key}`);
  assert.deepEqual(bug.stack, raw.runs.bug.places[0].stack.map(frame => frame.slice(0, 4)));
  assert.deepEqual([bug.fix.url, bug.fix.diff], [raw.fix.url, raw.fix.diff]);
  const shown = new Map(rows(bug).map(row => [row.n, row.text]));
  raw.source.split('\n').forEach((text, k) => { if (shown.has(raw.first + k)) assert.equal(shown.get(raw.first + k), text, `${name}: line ${raw.first + k}`); });
  for (const [, path, line, whose] of bug.stack) if (whose === 'driver' && path === bug.file) assert.ok(textOf(bug, line), `${name}: line ${line} is not on the page`);
  for (const row of changes(bug.fix.diff)) if (row.sign === '-' && shown.has(row.n)) assert.equal(shown.get(row.n), row.text);
  for (const [side, value] of [['bug', bug.wrong], ['fixed', bug.right]]) {
    const {run, names: who} = wire(bug, side), at = run.places[bug.runs[side].at - 1];
    assert.deepEqual([at.kind, at.address >> 16, at.value], ['write', bug.device.address, value], `${name}, ${side}`);
    assert.deepEqual(levels(run.edges), run.parts.filter(p => ['to', 'from', 'pointer', 'data'].includes(p[2]))
      .map(p => p[2] === 'to' ? p[3] << 1 : p[2] === 'from' ? p[3] << 1 | 1 : p[3]), `${name}: the levels are not the bytes`);
    assert.equal([...busHtml(run, who, a => a.address & 255).matchAll(/part held/g)].length, side === 'bug' ? 1 : 0);
  }
  assert.ok(said(bug, 'guess').includes(hex(bug.wrong)) && said(bug, 'guess').includes(hex(bug.right)));
  assert.match(said(bug, 'named', bug.line), /^Right\. /);
  assert.equal(/miss/.test(said(bug, 'fix')), bug.score === 'Elsewhere' && bug.best !== 'Elsewhere');
}
// A shared link shows the picture, and so does a page without JavaScript
const front = String(read('./pages/index.html')), html = String(read('./pages/find-the-line.html')), png = read('./web/preview.png');
assert.deepEqual([png.readUInt32BE(16), png.readUInt32BE(20)], [1200, 630]);
assert.match(front, /property="og:image" content="https:\/\/vigneshnagarajan\.me\/Chameleon-ASIC\/preview\.png"/);
assert.match(html, /<noscript><style>#codepicture\{display:block!important\}/);
assert.match(html, /<img id="codepicture"[^>]* src="preview\.png"[^>]* alt="[^"]{40,}/);
for (const text of [html, String(read('./pages/real-bugs.html'))]) {
  assert.match(text.replace(/<[^>]+>/g, ' '), /Recorded .*in simulation/);
  // code.js fills elements by their id
  const ids = [...text.matchAll(/\bid="([^"]+)"/g)].map(m => m[1]);
  assert.deepEqual(ids.filter((id, k) => ids.indexOf(id) !== k), [], 'an id twice');
}
// The film without sound: nothing moves or loads before the visitor presses play
const film = html.match(/<video [^>]*>/)?.[0] ?? '';
for (const word of ['controls', 'muted', 'playsinline', 'preload="none"', 'poster="minute.png"']) assert.ok(film.includes(` ${word}`), `the film: ${word}`);
assert.doesNotMatch(film, /autoplay|loop/);
console.log(`opening: ${TRUTH.bug.length + TRUTH.fixed.length} bytes of 2 recorded runs, each with its line of C in the file and on the page, and ${names.length} bugs of others`);

// "Who Computed It?": the recordings against the saved answers and scores of the exam
// in demos/author, and the steps against a truth written by hand from reading the drivers.
const EXAM = '../demos/author/exam/', scores = JSON.parse(read(EXAM + 'results.json')).bugs, list = String(read(EXAM + 'bugs.toml'));
const MADE = {ads1119: [1, 'config |= ADS1119_CONFIG_DR(dr);'], bmi160: [1, 'static const struct bmi160_range bmi160_gyr_range_map[] = {'],
              nx_mpu60x0: [1, 'uint8_t val = TO_BITFIELD(GYRO_CONFIG__FS_SEL, fs_sel);']};
for (const [name, [at, code]] of Object.entries(MADE)) {
  const bug = JSON.parse(read(`./web/who-${name}.json`)), saved = JSON.parse(read(`${EXAM}answers/${name}.json`));
  assert.deepEqual(bug.steps.map((s, k) => [fileOf(bug, k).file, s.line, `${s.did} at ${fileOf(bug, k).file}:${s.line}, in ${s.function}${s.stack ? '   (on the call stack)' : ''}`]), saved.chain);
  assert.deepEqual(bug.stack.map(f => [f[1], f[2]]), saved.stack);
  assert.deepEqual(bug.steps.map(s => s.result), scores[name].chain);
  assert.ok(!scores[name].numbers.stack && scores[name].numbers.chain, 'the page says that the call stack does not show the repaired line');
  const entry = list.split('[[bug]]').find(e => e.includes(`name = "${name}"`)), number = key => Number(new RegExp(`^${key} = (\\S+)`, 'm').exec(entry)[1]);
  assert.deepEqual([bug.right, bug.wrong], [number('right'), number('wrong')]);
  assert.deepEqual([bug.device.address, bug.register, bug.index], /^at = \[(.*)\]/m.exec(entry)[1].split(', ').map(Number));
  assert.ok(bug.fix.url.endsWith(/^commit = "(\w+)"/m.exec(entry)[1]));
  // The wrong byte is on the wire, in the levels too, and after the fix the right one
  for (const [side, value] of [['bug', bug.wrong], ['fixed', bug.right]]) {
    const {run} = wire(bug, side), place = run.places[bug.runs[side].at - 1];
    assert.deepEqual([place.value, place.kind, place.address], [value, 'write', bug.device.address << 16 | bug.register + bug.index], `${name} ${side}`);
    const sent = run.parts.filter(p => ['to', 'from', 'pointer', 'data'].includes(p[2])).map(p => p[2] === 'to' ? p[3] << 1 : p[2] === 'from' ? p[3] << 1 | 1 : p[3]);
    assert.deepEqual(levels(run.edges).slice(0, sent.length), sent);
  }
  // The steps: one line lit in each, and the step that the fix changed
  assert.equal(answer(bug), at);
  assert.equal(codeOf(bug, at), code);
  for (const k of bug.steps.keys()) {
    const lit = [...around(bug, k).matchAll(/<div class="on"[^>]*><i>(\d+)<\/i><code>(.*?)<\/code>/g)];
    assert.deepEqual(lit.map(m => [Number(m[1]), text(m[2]).trim()]), [[bug.steps[k].line, codeOf(bug, k)]]);
    assert.match(told(bug, k, bug.steps.length), new RegExp(`^Step ${k + 1} of ${bug.steps.length}\\. `));
  }
  assert.equal(stepsHtml(bug, 0, 1).match(/<li>/g).length, 1);
  assert.equal(stepsHtml(bug, 0, bug.steps.length).match(/<li>/g).length, bug.steps.length);
  assert.ok(text(callsHtml(bug)).startsWith('main') || text(callsHtml(bug)).startsWith('call') || text(callsHtml(bug)).startsWith('prepare'));
  assert.match(told(bug, at, bug.steps.length, true), new RegExp(`^It was step ${at + 1}, line ${bug.steps[at].line}\\.`));
  assert.ok(changes(bug.fix.diff).some(row => row.sign === '-'));
}
console.log('who: 3 bugs, every step equals the saved answer');
