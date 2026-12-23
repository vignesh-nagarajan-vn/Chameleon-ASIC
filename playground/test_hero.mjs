// The recording on the page must decode to the edit it claims to show.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {decode, layout, SPAN, STOP_WIDTH} from './web/hero.js';
import {Wire} from './dist/wire.mjs';
import {letters, Serial} from './dist/serial.mjs';
import {place} from './dist/serial.js';

const run = JSON.parse(readFileSync(new URL('../scripts/figures/breakpoint.json', import.meta.url)));
const values = side => decode(run, side).bytes.map(b => b.value);
// Address and register, then the address again and two bytes of temperature.
assert.deepEqual(values(0), [0x90, 0, 0x91, 91, 0]);
assert.deepEqual(values(2), [0x90, 0, 0x91, 21, 0]);

const view = layout(run);
assert.equal(view.stops.length, 2);
assert.ok(view.stops.every(s => s.ms > 1));
// The sensor's byte is on its wires before the stop, and on Linux's after it.
const [stop] = view.stops;
assert.ok(view.sensor[1].x < stop.x && view.linux[1].x >= stop.end - 1);
console.log('hero: 21 on the sensor side, 91 on the Linux side, 2 stops');

// The visitor's turn: the compiled chip stops the same read, takes a byte and goes on.
const program = JSON.parse(readFileSync(new URL('./dist/program.json', import.meta.url)));
const wire = new Wire(program);
for (const [sent, set] of [[21, 91], [21, 21], [0, 125], [125, 0]]) {
  const {run: part, value} = wire.begin(sent);
  const {run: whole, got} = wire.go(set);
  assert.equal(value, sent);
  assert.deepEqual(got, [set, 0]);
  assert.deepEqual(decode(whole, 0).bytes.map(b => b.value), [0x90, 0, 0x91, set, 0]);
  assert.deepEqual(decode(whole, 2).bytes.map(b => b.value), [0x90, 0, 0x91, sent, 0]);
  // The page draws the first part before the rest exists. Nothing may move.
  assert.deepEqual(whole.slice(0, part.length), part);
  const all = layout(whole, SPAN);
  assert.equal(all.stops.length, 1);
  const span = layout(whole).span + STOP_WIDTH;
  assert.ok(Math.abs(span / SPAN - 1) < .02, `SPAN should be ${span}`);
}
// One step: the bus stops again at the next byte, and stepping ends with the read.
for (const [sent, set, half] of [[21, 91, 128], [30, 30, 0]]) {
  wire.begin(sent);
  const second = wire.go(set, true);
  assert.equal(second.value, 0);
  assert.equal(second.got, undefined);
  const {run: whole, got} = wire.go(half);
  assert.deepEqual(got, [set, half]);
  assert.deepEqual(decode(whole, 2).bytes.map(b => b.value), [0x90, 0, 0x91, sent, 0]);
  assert.deepEqual(whole.slice(0, second.run.length), second.run);
  assert.equal(layout(whole, SPAN).stops.length, 2);
}
wire.begin(17);
assert.deepEqual(wire.go(18).got, [18, 0]);
console.log('live stop: the byte changes for the controller only, 7 reads, 2 of them stepped');

// The command on the serial line. 7 lines of up to 17 letters go around the ring of 64.
const line = new Serial(program), {bit} = program.examples.serial;
for (const [sent, set] of [['rm -rf /data', 'ls -rl /data'], ['x', 'y'], ["it's 16 letters!", "it's 16 LETTERS!"],
                           ['reboot now', 'uptime    '], ['~ ~', ' ~ '], ['aaaaaaaaaaaaaaaa', 'aaaaaaaaaaaaaaaa'],
                           ['one more line', 'more one line']]) {
  const held = line.send(sent);
  assert.equal(held.waiting, sent + '\n');
  assert.equal(held.run.got.length, 1, 'nothing gets out during the stop');
  const {run: whole, got} = line.go(set);
  assert.equal(got, set + '\n');
  assert.equal(letters(whole.sent, bit).map(l => l.letter).join(''), sent + '\n');
  assert.deepEqual(whole.sent, held.run.sent);
  const before = place(held.run, bit, sent.length + 1), after = place(whole, bit, sent.length + 1);
  assert.ok(Math.abs(before.rest - after.rest) < .01 && Math.abs(before.again - after.again) < .01);
  assert.ok(after.x(after.got.at(-1).from) < 1160 && after.ms > .2);
}
assert.throws(() => { line.send('abc'); line.go('ab'); }, /number of letters/);
console.log('serial line: 7 commands stopped, read and changed before a letter got out');
