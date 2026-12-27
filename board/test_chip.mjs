// The chip of the board with its shortcut against the same chip without it: every register
// after every stretch of clocks. The board runs uart_loop until its first byte is on the
// wire. What the microcontroller did to the pins is repeated on both chips, without its long
// pauses. Then both run on, two engines and a lane at work, with random pins and bit rates.
//   node board/test_chip.mjs FOLDER [million clocks] [--fault]
// FOLDER has flash.gz and steps.json (board/image.py). --fault breaks the shortcut.
import fs from 'fs';
import zlib from 'zlib';
import {Board} from './board.mjs';
import {createChip} from './build/chip.mjs';
import * as rp2040js from './build/rp2040js.mjs';

const args = process.argv.slice(2).filter(a => a !== '--fault'), fault = process.argv.includes('--fault');
const folder = args[0] + '/', most = (+args[1] || 2) * 1e6;
const chip = createChip(), calls = [];
let log = '', edges = 0, pad = 0;
const run = chip.run;
chip.run = (count, ui, uio, rst, changed) => { const k = run(count, ui, uio, rst, (j, o) => { if ((o >> 8 ^ pad) & 1) { pad = o >> 8; edges++; } return changed(j, o); });
  if (edges < 12) calls.push([k, ui, uio, rst]);
  return k;
};
const board = new Board({rp2040js, chip, bootrom: fs.readFileSync(folder + 'rom.bin'), firmware: new Uint8Array(0), random: () => .4,
  serial: bytes => { log += Buffer.from(bytes); }});
board.mcu.flash.set(zlib.gunzipSync(fs.readFileSync(folder + 'flash.gz')));
while (!log.includes('>>> ')) board.run(1e7);
board.type('\x05' + JSON.parse(fs.readFileSync(folder + 'steps.json')).uart.replaceAll('\n', '\r') + '\x04');
while (edges < 12) board.run(1e7);

const plain = createChip({skip: false}), quick = createChip();
for (const c of [plain, quick]) c.scramble(() => 0x2aaaaaaa);
let seed = 7;
const random = n => { seed = Math.imul(seed ^ seed >>> 15, 0x2c1b3c6d) + 0x9e3779b9 | 0; return (seed >>> 0) % n; };
function both(count, ui, uio, rst) {
  const out = [[], []];
  [plain, quick].forEach((c, k) => { for (let at = 0; at < count;) at += c.run(count - at, ui, uio, rst, (j, o) => { out[k].push(at + j, o); return j % 3 === 0; }); });
  const a = plain.registers(), b = quick.registers();
  const wrong = a.findIndex((v, i) => v !== b[i] && !(fault && quick.periods.includes(i)));
  if (wrong >= 0 || out[0].join() !== out[1].join()) {
    console.log(`${fault ? 'found' : 'DIFFERENT'}: register ${wrong} ${a[wrong]} ${b[wrong]} after ${total} clocks`);
    process.exit(fault ? 0 : 1);
  }
}
let total = 0;
for (const [count, ui, uio, rst] of calls) { const n = Math.min(count, 40 + random(20)); both(n, ui, uio, rst); total += n; }
const first = total;
// One chip with a bit rate that is 1/256 of a clock too long.
if (fault) for (const p of quick.periods) quick.poke(p, quick.registers()[p] + 1);
// Then anything: pins that move in bursts and rest, other bit rates in the lanes.
const uiIdle = calls.at(-1)[1];
let uio = 1;
while (total < first + most) {
  if (!fault && random(12) === 0) for (const p of quick.periods) { const v = 256 * (1 + random(random(2) ? 9 : 200)) + random(256); plain.poke(p, v); quick.poke(p, v); }
  for (let k = random(30); k >= 0; k--) { uio ^= 1 << random(random(3) ? 1 : 8); const n = 1 + random(60); both(n, uiIdle, uio, 1); total += n; }
  const n = random(20000); both(n, uiIdle, uio, 1); total += n;
}
console.log(`${total} clocks, ${first} of them from the script: the same in every register. The shortcut left out ${quick.skipped} (${Math.round(100 * quick.skipped / total)}%).`);
process.exit(fault ? 1 : 0);
