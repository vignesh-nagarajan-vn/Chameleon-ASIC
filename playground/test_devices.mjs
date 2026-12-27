// The recordings of real devices on the chip in JavaScript: the same words as the
// Verilated RTL gave (devices.json), and what the page says about them.
//     node playground/test_devices.mjs [DIST]
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

const dist = pathToFileURL((process.argv[2] ?? 'playground/dist') + '/');
const {Bench} = await import(new URL('host.mjs', dist));
const {play, READ, times} = await import(new URL('devices.mjs', dist));
const devices = JSON.parse(readFileSync(new URL('devices.json', dist)));
const SAYS = {
  charger: ['I have 5 V 3 A, 9 V 3 A, 12 V 3 A, 15 V 3 A, 20 V 2.25 A, 3 to 16 V 3 A',
            'Number 5, please: 20 V 2.25 A', 'Accepted', 'The new voltage is on'],
  caliper: ['123.45 mm', '123.45 mm'],
  fob: ['I am number 3B 00344CE7', 'I am number 3B 00344CE7', 'I am number 3B 00344CE7'],
  remote: ['Device BF40, button 12', 'The button is still down', 'The button is still down'],
  tv: ['Amplifier, are you there?', 'Everybody, switch off', 'Everybody, a private message (A0)'],
};
assert.deepEqual(Object.keys(devices), Object.keys(READ));
for (const [name, device] of Object.entries(devices)) {
  const start = performance.now(), got = play(Bench, device);
  assert.deepEqual(got.map(g => g.word), device.words, name);
  const said = READ[name](got).map(([, what]) => what), at = times(name, got);
  assert.deepEqual(said, SAYS[name], name);
  assert.equal(at.length, said.length);
  assert(at.every((t, k) => t > 0 && t <= 1 && (!k || t > at[k - 1])), name);
  console.log(`${name}: ${device.words.length} words as in the RTL, ${Math.round(performance.now() - start)} ms`);
}
// A wire that is turned over must not give the same words.
for (const name of ['fob', 'caliper']) {
  const wires = devices[name].wires.map(w => ({...w, first: 1 - w.first}));
  assert.notDeepEqual(play(Bench, {...devices[name], wires}).map(g => g.word), devices[name].words);
}
console.log('two inverted recordings are not read');
