// Assembles a list of [source, base, settings] for test_asm.py:
//   node asm_check.mjs ASM.mjs CASES.json   prints one result for each case.
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

const {assemble, configWords} = await import(pathToFileURL(process.argv[2]).href);
const out = JSON.parse(readFileSync(process.argv[3], 'utf8')).map(([source, base, settings]) => {
  try {
    return assemble(source, base).map(p => ({
      name: p.name, base: p.base, words: p.words, lines: p.lines, labels: Object.fromEntries(p.labels),
      side: p.sideCount, bottom: p.wrapBottom, top: p.wrapTop, config: configWords(p, settings),
    }));
  } catch (e) {
    return {error: e.message, line: e.line ?? null, kind: e.constructor.name};
  }
});
process.stdout.write(JSON.stringify(out));
