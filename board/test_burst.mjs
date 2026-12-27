// burst.mjs against rp2040js: the same firmware on two emulators, one with bursts and one
// without. After every burst: registers, flags and cycles. At the end: all of the memory.
//   node board/test_burst.mjs [flash image] [seconds of board time] [--fault]
// With --fault one burst instruction is wrong, and the comparison has to find it.
import fs from 'fs';
import {Board} from './board.mjs';
import {createChip} from './build/chip.mjs';
import * as rp2040js from './build/rp2040js.mjs';

const args = process.argv.slice(2).filter(a => a !== '--fault'), fault = process.argv.includes('--fault');
const file = name => fs.readFileSync(new URL('build/' + name, import.meta.url));
const make = () => {
  const board = new Board({rp2040js, bootrom: file('rom.bin'), firmware: new Uint8Array(file('firmware.uf2')), chip: createChip(), random: () => .3});
  if (args[0]) board.mcu.flash.set(fs.readFileSync(args[0]));
  return board;
};
const seconds = +(args[1] || 3);
const a = make(), b = make();
// rp2040js can leave bit 0 set in the PC, and ignores it.
const state = ({core}) => [...core.registers.subarray(0, 15), core.registers[15] & ~1, core.N, core.Z, core.C, core.V, core.cycles].join(' ');
let bursts = 0, inside = 0, alone = 0;
const check = where => {
  if (state(a.mcu) === state(b.mcu)) return;
  console.log(`${fault ? 'found' : 'DIFFERENT'} after ${where}, cycle ${a.mcu.core.cycles}\n  ${state(a.mcu)}\n  ${state(b.mcu)}`);
  process.exit(fault ? 0 : 1);
};
const burst = a.burst;
a.burst = limit => {
  const cycles = burst(limit);
  if (fault && bursts === 100000) a.mcu.core.registers[3] ^= 1;
  if (!cycles) { alone++; return 0; }
  bursts++;
  // The other one, an instruction at a time. No alarm falls into a burst before its last instruction.
  const end = b.mcu.core.cycles + cycles;
  let done = 0;
  while (b.mcu.core.cycles < end) { done += b.mcu.core.executeInstruction(); inside++; }
  b.clock.tick(cycles * b.cycle);
  check('a burst');
  return cycles;
};
const single = a.mcu.core.executeInstruction.bind(a.mcu.core);
a.mcu.core.executeInstruction = () => {
  const cycles = single();
  b.clock.tick(b.mcu.core.executeInstruction() * b.cycle);
  check('one instruction');
  return cycles;
};
// Waiting moves only the clock.
const tick = a.clock.tick.bind(a.clock);
a.clock.tick = nanos => { if (a.mcu.core.waiting && b.mcu.core.waiting) b.clock.tick(nanos); tick(nanos); };
while (a.now < seconds * 1e9) a.run(1e7);
const same = ['sram', 'flash', 'usbDPRAM'].every(m => Buffer.compare(Buffer.from(a.mcu[m]), Buffer.from(b.mcu[m])) === 0);
console.log(`${seconds} s of the board: ${inside} instructions in ${bursts} bursts and ${alone} alone, ${same ? 'the same registers, flags, cycles and memory' : 'DIFFERENT MEMORY'}`);
process.exit(same && !fault ? 0 : 1);
