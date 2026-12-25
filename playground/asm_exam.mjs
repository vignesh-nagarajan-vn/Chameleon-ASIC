// Runs an assembler module over the cases of asm_exam.py and prints its answers.
// node playground/asm_exam.mjs path/to/asm.mjs < cases.json > answers.json
import {readFileSync, writeSync} from 'node:fs';
import {pathToFileURL} from 'node:url';

const {assemble} = await import(pathToFileURL(process.argv[2]));
const answers = JSON.parse(readFileSync(0, 'utf8')).map(({source, base}) => {
  try {
    return {programs: assemble(source, base).map(p => ({
      name: p.name, base: p.base, words: [...p.words], lines: [...p.srcLines],
      labels: p.labels instanceof Map ? Object.fromEntries(p.labels) : {...p.labels},
      side: p.sideCount, bottom: p.wrapBottom, top: p.wrapTop,
    }))};
  } catch (e) {
    // Only the assembler's own error counts as a rejection. A TypeError does not.
    return e?.name === 'AsmError' ? {error: String(e.message), line: e.line ?? null} : {crash: String(e)};
  }
});
const text = Buffer.from(JSON.stringify(answers));
for (let at = 0; at < text.length;) at += writeSync(1, text, at);
