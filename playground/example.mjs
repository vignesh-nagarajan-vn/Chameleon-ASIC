// Node runner for the examples: node playground/example.mjs NAME 'SETTINGS'.
// Prints the pin data the Python checks need, as JSON.
import {readFileSync} from 'node:fs';
import {runHex, runI2c, runCapture} from './dist/examples.mjs';

const program = JSON.parse(readFileSync(new URL('./dist/program.json', import.meta.url)));
const [name, settings] = process.argv.slice(2);
const run = {hex: runHex, i2c: runI2c, capture: runCapture}[name];
const start = performance.now();
const r = run(program, JSON.parse(settings), (stage, clock) => process.stderr.write(`\r${stage} ${clock}   `));
const seconds = (performance.now() - start) / 1000;
process.stderr.write(`\n${r.inputs.length} clocks in ${seconds.toFixed(1)} s\n`);
const base64 = a => Buffer.from(a.buffer).toString('base64');
const out = {clocks: r.inputs.length, seconds, inputs: base64(r.inputs), outputs: base64(r.outputs)};
if (name === 'hex') Object.assign(out, {tx: [...r.tx], control: r.control, text: r.text, printed: r.printed});
if (name === 'i2c') Object.assign(out, {scl: [...r.channels[0].samples], sda: [...r.channels[1].samples],
                                        received: r.received, text: r.text});
if (name === 'capture') Object.assign(out, {sent: [...r.sent], replay: [...r.replay], samples: r.samples,
                                            stored: r.stored, sendAt: r.sendAt, replayAt: r.replayAt});
console.log(JSON.stringify(out));
