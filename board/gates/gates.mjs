// A netlist of the chip in place of chip.mjs: the same functions, answered by sim.cpp.
// Only for Node.
import {spawn, execFileSync} from 'child_process';
import fs from 'fs';
import os from 'os';
import path from 'path';

export function createGates(program, ...options) {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'gates-'));
  const [to, from] = ['to', 'from'].map(n => path.join(folder, n));
  execFileSync('mkfifo', [to, from]);
  const child = spawn('sh', ['-c', 'to=$1; from=$2; shift 2; exec "$0" "$@" < "$to" > "$from"', program, to, from, ...options], {stdio: ['ignore', 'ignore', 'inherit']});
  child.unref();
  const w = fs.openSync(to, 'w'), r = fs.openSync(from, 'r');
  fs.rmSync(folder, {recursive: true});
  const ask = new Uint32Array(2), answer = new Uint32Array(3);
  const say = new Uint8Array(ask.buffer), hear = new Uint8Array(answer.buffer);
  function call(a, b) {
    ask[0] = a; ask[1] = b;
    fs.writeSync(w, say);
    for (let n = 0; n < 12;) {
      const more = fs.readSync(r, hear, n, 12 - n, null);
      if (!more) throw new Error('the netlist ended');
      n += more;
    }
    return answer;
  }
  let out = call(0, 1)[1];
  const chip = {
    skipped: 0,
    run(count, ui, uio, rst, changed) {
      let k = 0;
      while (k < count) {
        const [ran, now, left] = call(count - k, ui | uio << 8 | rst << 16);
        k += ran;
        chip.skipped += left;
        if (now !== out) { out = now; if (changed(k, out)) return k; }
      }
      return k;
    },
    scramble(f) { out = call(0, f() >>> 0)[1]; },
    outputs: () => out,
  };
  return chip;
}
