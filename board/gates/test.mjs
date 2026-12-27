// The gates against the RTL: every output after every clock.
//   node board/gates/test.mjs CIRCUIT [frames] [stuck NET VALUE | late]
// CIRCUIT is a file of compile.py. The host writes the whole program memory with random
// words, then sends random frames to random registers, which configure and start the
// engines, while the other pins move. Now and then all pins rest
// for some thousand clocks, so that the shortcut of sim.cpp is part of the test. With a stuck
// net, or a counter that is wrong after the shortcut, the two have to differ.
import {createChip} from '../build/chip.mjs';
import {createGates} from './gates.mjs';

const [circuit, frames = '300', ...stuck] = process.argv.slice(2);
const fpga = circuit.includes('fpga');
const rtl = createChip({skip: false}), gates = createGates(new URL('../build/gates', import.meta.url).pathname, circuit, ...stuck);
let seed = 11, total = 0, moved = 0;
const random = n => { seed = Math.imul(seed ^ seed >>> 15, 0x2c1b3c6d) + 0x9e3779b9 | 0; return (seed >>> 0) % n; };
let ui = 128, uio = 0;
function clocks(count) {
  const [a, b] = [rtl, gates].map(c => { const out = []; c.run(count, ui, uio, 1, (k, o) => { out.push(k, o); return false; }); return out; });
  total += count; moved += a.length / 2;
  const at = a.findIndex((v, i) => v !== b[i]);
  if (at < 0 && a.length === b.length) return;
  console.log(`DIFFERENT after ${total} clocks: ${a.slice(at & ~1, at + 4)} and ${b.slice(at & ~1, at + 4)}`);
  process.exit(stuck.length ? 0 : 1);
}
const pin = (n, v) => { ui = ui & ~(1 << n) | v << n; };
function others() { if (random(3) === 0) { if (random(2)) uio ^= 1 << random(8); else ui ^= 1 << random(5); } }
function shift(value, bits) {
  for (let i = bits - 1; i >= 0; i--) { pin(5, value >>> i & 1); others(); clocks(6); pin(6, 1); others(); clocks(6); pin(6, 0); }
}
function frame(command, address, words, bits = 32) {
  pin(7, 0); clocks(6);
  shift(command * 65536 + address, 24);
  if (command === 2) shift(0, 8);
  for (const w of words) shift(w, bits);
  clocks(6); pin(7, 1); clocks(12);
}
const word = () => random(4) ? random(0x10000) * 65536 + random(0x10000) >>> 0 : random(0x10000);

rtl.scramble(() => 0x2aaaaaaa); gates.scramble(() => 5);
rtl.run(400, ui, uio, 0, () => false);
gates.run(400, ui, uio, 0, () => false);
if (fpga) gates.run(1, ui, uio, 1, () => false);         // its reset goes through one more flip-flop
if (rtl.outputs() !== gates.outputs()) { console.log('DIFFERENT after the reset'); process.exit(stuck.length ? 0 : 1); }
frame(1, 0, Array.from({length: 1024}, word));
const start = Date.now(), before = total;
for (let n = 0; n < +frames; n++) {
  const engine = 0x1000 + 64 * random(4), some = f => Array.from({length: 1 + random(4)}, f);
  switch (random(8)) {
    case 0: frame(1, random(1024), some(word)); break;                  // new instructions
    case 1: case 2: frame(1, 0x1100 + random(128), some(() => random(64))); break;   // what a pin shows
    case 3: frame(1, engine + random(64), some(word)); break;           // configuration and queues
    case 4: frame(1, engine + 8, [random(4) ? 1 : random(32)]); break;  // start
    case 5: frame(1, engine + 32, some(word)); break;
    case 6: frame(2, 0x1406, [0, 0]); break;                            // the clock counter
    default: frame(2, random(3) ? engine + random(64) : 0x1000 + random(0x400), some(() => 0));
  }
  for (let k = random(20); k > 0; k--) { others(); clocks(1 + random(random(8) ? 200 : 6000)); }
}
console.log(`${circuit.split('/').at(-1)}: ${total} clocks, ${moved} of them moved an output: the same as the RTL. ${gates.skipped} left out. ${Math.round((total - before) / (Date.now() - start))} thousand clocks a second`);
process.exit(stuck.length ? 1 : 0);
