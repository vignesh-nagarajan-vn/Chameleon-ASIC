// The compiled chip on a stream of inputs: two bytes per clock on
// stdin (ui_in, uio_in), three per clock on stdout (uo_out, uio_out, uio_oe). replay.ml does
// the same with Hardcaml's simulator; test_chip.py compares them.
import {readFileSync, writeSync} from 'node:fs';
import {createChip} from './dist/chip.js';

const pins = readFileSync(0), clocks = pins.length / 2;
const {step} = createChip();
const pads = Buffer.alloc(3 * clocks);
const start = performance.now();
for (let c = 0; c < clocks; c++) pads.writeUIntLE(step(pins[2 * c], pins[2 * c + 1]), 3 * c, 3);
const seconds = (performance.now() - start) / 1000;
for (let at = 0; at < pads.length;) at += writeSync(1, pads, at);
process.stderr.write(String(Math.round(clocks / seconds)));
