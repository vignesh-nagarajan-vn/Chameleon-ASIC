// The virtual board in a terminal: node board/run.mjs [options]
//   --flash FILE       start from a saved flash, not from the firmware as downloaded
//   --save FILE        save the flash at the end, with the files that were copied
//   --stuck uio3=0     a pin that nobody can move, or project.uo2=1 for the wire behind the pin
//                      (more than one: separate with commas)
//   --header NAME      thermometer, behind (the chip) or strip: a device of header.mjs
//   --reader FILE,...  circuits that each read one protocol on uio0: files of protocols.py
//   --wires FILE       every change of uio[7:0] at the end: the time in ns and the levels, one per line
//   --report FILE      times, clocks and pin conflicts as JSON, at the end
//   --gates CIRCUIT    a netlist of the chip in place of the RTL, from gates/compile.py
//   --net 1234=0       one net of that netlist that never moves
//   --limit 200        end after so many seconds of the board
//   --exact            compute every clock of the chip, also those in which nothing happens
// Standard input and output are the USB serial port of the board. The end of the
// input, or SIGTERM, ends the run.
import fs from 'fs';
import {pathToFileURL} from 'url';
import {parseArgs} from 'util';
import {Board, SHUTTLE, SHUTTLE_JSON, uioOf} from './board.mjs';
import {createGates} from './gates/gates.mjs';
import {DEVICES, Readers} from './header.mjs';
import * as rp2040js from './build/rp2040js.mjs';

const {values: o} = parseArgs({options: {
  flash: {type: 'string'}, save: {type: 'string'}, stuck: {type: 'string'}, report: {type: 'string'},
  exact: {type: 'boolean'}, limit: {type: 'string', default: 'Infinity'}, gates: {type: 'string'}, net: {type: 'string'}, header: {type: 'string'}, wires: {type: 'string'}, reader: {type: 'string'}, celsius: {type: 'string'}, seed: {type: 'string', default: '1'},
}});
const file = name => fs.readFileSync(new URL('build/' + name, import.meta.url));
let seed = +o.seed;
const random = () => { seed = Math.imul(seed ^ seed >>> 15, 0x2c1b3c6d) + 0x9e3779b9 | 0; return (seed >>> 0) / 0x100000000; };
const wires = [];
let uio = -1;
const record = (when, levels) => { if (uioOf(levels) !== uio) wires.push(`${when} ${uio = uioOf(levels)}`); };
const board = new Board({
  moved: o.wires ? record : null,
  rp2040js, random,
  bootrom: file('rom.bin'),
  firmware: new Uint8Array(file('firmware.uf2')),
  chip: o.gates ? createGates(new URL('build/gates', import.meta.url).pathname, o.gates, ...(o.net ? ['stuck', ...o.net.split('=')] : [])) : (await import('./build/chip.mjs')).createChip({skip: !o.exact}),
  stuck: Object.fromEntries((o.stuck || '').split(',').filter(Boolean).map(s => s.split('=')).map(([k, v]) => [k, +v])),
  serial: bytes => fs.writeSync(1, bytes),
});
const device = o.header ? new DEVICES[o.header]() : o.reader ? new Readers(await Promise.all(o.reader.split(',').map(f => import(pathToFileURL(f))))) : null;
if (device) board.attach(device);
if (o.celsius) device.celsius = +o.celsius;
if (o.flash) board.mcu.flash.set(fs.readFileSync(o.flash));

let ending = false;
process.stdin.on('data', bytes => board.type(bytes));
process.stdin.on('end', () => { ending = true; });
process.on('SIGTERM', () => { ending = true; });
const started = process.hrtime.bigint();
(function turn() {
  if (ending) {
    const real = Number(process.hrtime.bigint() - started) / 1e9;
    if (o.save) fs.writeFileSync(o.save, board.mcu.flash.subarray(0, 4 << 20));
    if (o.wires) fs.writeFileSync(o.wires, wires.join('\n') + '\n');
    if (o.report) fs.writeFileSync(o.report, JSON.stringify({
      simulated: board.now / 1e9, real, project_clocks: board.projectClocks, skipped: board.chip.skipped,
      contention: board.contention, flash_writes: board.flashWrites,
      header: device && {reads: device.reads, frames: device.frames, odd: device.odd, lights: device.lights, readers: device.readers}}));
    process.exit(0);
  }
  board.run(2e6);
  ending ||= board.now > o.limit * 1e9;
  setImmediate(turn);
})();
