// The compiled chip on a stream of inputs: one byte per clock on stdin
// (ui_in), three per clock on stdout (uo_out, uio_out, uio_oe). replay.ml does
// the same with Hardcaml's simulator; test_chip.py compares them.
import {readFileSync, writeSync} from 'node:fs';
import {createChip} from './dist/chip.js';

const ui = readFileSync(0);
const {step} = createChip();
const pads = Buffer.alloc(3 * ui.length);
const start = performance.now();
for (let c = 0; c < ui.length; c++) pads.writeUIntLE(step(ui[c]), 3 * c, 3);
const seconds = (performance.now() - start) / 1000;
for (let at = 0; at < pads.length;) at += writeSync(1, pads, at);
process.stderr.write(String(Math.round(ui.length / seconds)));
