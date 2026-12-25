// Node runner for test_replays.py: replays recordings on the compiled chip.
// Arguments: the .rec files. Prints one JSON line for each.
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {basename} from 'node:path';
import {assemble} from './dist/asm.mjs';
import {unpack, loaded, patch, replay} from './dist/replay.mjs';

const NOP = assemble('.program n\nnop')[0].words[0];
for (const file of process.argv.slice(2)) {
  const recording = unpack(gunzipSync(readFileSync(file))), began = performance.now();
  const run = replay(recording), seconds = (performance.now() - began) / 1000;
  // One recorded output bit changed on one clock must be one difference there.
  const place = recording.clocks >> 1, uo = recording.uo.slice();
  uo[place] ^= 1;
  const bent = replay({...recording, uo});
  // An instruction taken out must show on the pins. The first words that do.
  const words = loaded(recording), tried = [];
  for (const address of [...new Set(words.map(w => w.address))].slice(0, 12)) {
    const cut = replay(patch(recording, address, NOP));
    tried.push([address, cut.wrong]);
    if (cut.wrong) break;
  }
  console.log(JSON.stringify({id: basename(file, '.rec'), seconds, clocks: run.clocks, compared: run.compared, masked: run.masked,
    wrong: run.wrong, first: run.first, rows: run.rows.map(r => [r.name, r.edges.length]), bent: [bent.wrong, bent.first, place],
    words: words.map(w => [w.address, w.word]), tried}));
}
