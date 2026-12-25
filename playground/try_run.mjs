// Runs states of the page's editor under Node, for test_try.py. Reads a JSON
// list on stdin and prints one result a line. A state can name `edits` of the
// start it came from.
import {readFileSync} from 'node:fs';
import {assemble, configWords} from './dist/asm.mjs';
import {tidy, makeJob, toFragment, fromFragment} from './dist/job.mjs';
import {toggle} from './dist/edits.mjs';
import {runJob, explain} from './dist/try.mjs';
import * as signals from './dist/signals.mjs';

for (const {start, edits = [], ...rest} of JSON.parse(readFileSync(0, 'utf8'))) {
  if (rest.edges) {                      // only a decoder, on a line that test_try.py made
    const {kind, ...options} = rest.decode;
    const found = kind === 'uart' ? signals.uart(rest.edges[0], rest.end, options)
      : signals.spi(...rest.edges, rest.end, options);
    console.log(JSON.stringify(found));
    continue;
  }
  let state = tidy({...start, ...rest}), result;
  try {
    for (const id of edits) state = toggle(start.edits.find(e => e.id === id), state);
    // Every case also goes through a link.
    const link = await toFragment(state), back = await fromFragment(link);
    if (JSON.stringify(back) !== JSON.stringify(state)) throw Error('the link changed the state');
    const programs = assemble(state.source), job = {...makeJob(state, programs, configWords), record: true};
    const began = performance.now(), run = runJob(job), seconds = (performance.now() - began) / 1000;
    const {kind, pin, baud, parity, msb, sck, data, cs, mode, unit} = state.decode;
    const levels = run.pins.map(e => e.map(([t, v]) => [t, v & 1])), end = run.clocks;
    const decoded = kind === 'uart' ? signals.uart(levels[pin], end, {bit: run.hz / baud, parity, msb})
      : kind === 'spi' ? signals.spi(levels[sck], levels[data], levels[cs], end, {mode, msb})
      : kind === 'pulses' ? signals.pulses(levels[pin], end, unit * state.settings.div / 64) : [];
    const {inputs, uios, outputs, ...more} = run;
    result = {...more, form: state, decoded, seconds, link: link.length, notes: explain(run, job), words: job.words,
              inputs: Buffer.from(Uint8Array.from(inputs.flatMap((u, k) => [u, uios[k]]))).toString('base64'),
              outputs: Buffer.from(Uint32Array.from(outputs).buffer).toString('base64')};
  } catch (e) { result = {error: e.message, line: e.near ?? e.line ?? null, form: state}; }
  process.stdout.write(JSON.stringify(result) + '\n');
}
