// The page's translators for test_translate.py:
//   node playground/translate_check.mjs DIST KEY COUNT RUN
// prints one JSON line for each pair of protocols. The first RUN of them also run on the chip.
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';

const [dist, key, count, runs] = process.argv.slice(2), at = f => pathToFileURL(resolve(dist, f)).href;
const {draw, send, Stream, values} = await import(at('sheet.mjs'));
const {chipsOnWire, DoesNotFit} = await import(at('invent.mjs'));
const {build, carried, run} = await import(at('translate.mjs'));
const {Bench} = await import(at('host.mjs'));
for (let n = 1; n <= count; n++) {
  const a = draw(key, 2 * n - 1), b = draw(key, 2 * n), words = values(a, new Stream(`${key}/${n}/values`));
  const row = {words, said: carried(a, b, words)};
  try {
    row.writes = build(a, b).writes;
    if (n <= runs) {
      const [quickA, quickB] = [a, b].map(s => ({...s, chip_rate: Math.max(s.chip_rate, 400_000)}));
      const wanted = row.said.map(f => send(b, f).chips);
      row.right = chipsOnWire(run(Bench, quickA, quickB, build(quickA, quickB), words), quickB, wanted.map(c => c.length))
        .every((f, i) => f?.chips === wanted[i]);
    }
  } catch (e) {
    if (!(e instanceof DoesNotFit)) throw e;
    row.refused = e.message;
  }
  console.log(JSON.stringify(row));
}
