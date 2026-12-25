// Runs the compiled chip on the recorded input pins of an RTL chip test and
// compares every output pin with the recording, on every clock. The recording
// is described in recording.py. Shared by the browser worker and Node.
import {createChip} from './chip.js';

const MISO = 128, HOST = 0xE0;       // uo_out[7], and ui_in[7:5]: CS_N, SCK, MOSI

// The bytes after gunzip as one array a value, one element a clock.
export function unpack(data) {
  let at = 0, clocks = 0;
  const entries = [];
  while (at < data.length) {
    for (let shift = 0; ; shift += 7) {
      const byte = data[at++];
      clocks += (byte & 127) << shift;
      if (byte < 128) break;
    }
    const mask = data[at++], values = [];
    for (let i = 0; i < 6; i++) if (mask >> i & 1) values.push([i, data[at++]]);
    entries.push([clocks, values]);
  }
  const lanes = Array.from({length: 6}, () => new Uint8Array(clocks));
  lanes[0].fill(128);
  for (const [clock, values] of entries) for (const [i, v] of values) lanes[i].fill(v, clock);
  const [ui, uio, uo, drive, oe, unknown] = lanes;
  return {clocks, ui, uio, uo, drive, oe, unknown};
}

// The host's words for program memory, with the clocks at which MOSI carries
// them: [{address, word, bits: [[from, to]]}].
export function loaded({ui, clocks}) {
  const out = [];
  let bits = [], fall = 0;
  const value = list => list.reduce((v, b) => v * 2 + b[2], 0);
  for (let k = 1; k < clocks; k++) {
    const now = ui[k], last = ui[k - 1];
    if (now & 128) {
      if (!(last & 128) && bits.length >= 56 && value(bits.slice(0, 8)) === 1) {
        const base = value(bits.slice(8, 24));
        for (let n = 0; 56 + 32 * n <= bits.length; n++) {
          const part = bits.slice(24 + 32 * n, 56 + 32 * n);
          if (base + n < 1024) out.push({address: base + n, word: value(part), bits: part.map(([a, b]) => [a, b])});
        }
      }
      bits = [];
      continue;
    }
    if (last & 128 || (last & 64 && !(now & 64))) {
      if (bits.length && bits.at(-1)[1] === null) bits.at(-1)[1] = k;
      fall = k;
    }
    if (now & 64 && !(last & 64)) bits.push([fall, null, now >> 5 & 1]);
  }
  return out;
}

// The recording with another word at an address of program memory.
export function patch(recording, address, word) {
  const ui = recording.ui.slice();
  let places = 0;
  for (const found of loaded(recording)) {
    if (found.address !== address) continue;
    places++;
    found.bits.forEach(([from, to], k) => {
      const high = word >>> (31 - k) & 1;
      for (let c = from; c < to; c++) ui[c] = ui[c] & ~32 | high << 5;
    });
  }
  if (!places) throw Error(`The recording loads nothing at address ${address}.`);
  return {...recording, ui};
}

// One waveform row for each pin that changes. The host's own pins are left out,
// but for MISO if it differs. An
// edge is [clock, level | 2 if the chip drives | 4 if the recording does].
export function replay(recording, progress = () => {}) {
  const {clocks, ui, uio, uo, drive, oe, unknown} = recording, {step} = createChip();
  // Time 0 of the picture: the first change of the chip's own pins, or of an
  // input after the programs are loaded. MISO, IRQ and the host's pins are out.
  const ready = Math.max(0, ...loaded(recording).map(w => w.bits.at(-1)[1]));
  let begin = 1;
  while (begin < clocks - 1 && !((uo[begin] ^ uo[begin - 1]) & 0x3F || drive[begin] !== drive[begin - 1] || oe[begin] !== oe[begin - 1]
    || begin > ready && ((ui[begin] ^ ui[begin - 1]) & ~HOST || uio[begin] !== uio[begin - 1]))) begin++;
  begin = Math.max(1, begin - Math.ceil((clocks - begin) / 100));
  const names = [...Array.from({length: 8}, (_, k) => `uio[${k}]`), ...Array.from({length: 7}, (_, k) => `uo_out[${k}]`),
                 ...Array.from({length: 5}, (_, k) => `ui_in[${k}]`), 'MISO'];
  const rows = names.map(name => ({name, edges: [], bad: []})), before = new Array(rows.length).fill(-1);
  let compared = 0, masked = 0, wrong = 0, first = null;
  for (let k = 0; k + 1 < clocks; k++) {
    const out = step(ui[k], uio[k]), blank = unknown[k + 1] & MISO;
    // Only MISO may be unknown. An unknown bit anywhere else counts as wrong.
    const differs = ((out & 255 ^ uo[k + 1]) & ~blank | unknown[k + 1] & ~MISO)
      | ((out >> 8 & 255) ^ drive[k + 1]) << 8 | ((out >> 16 & 255) ^ oe[k + 1]) << 16;
    compared++;
    if (blank) masked++;
    if (differs) { wrong++; first ??= k + 1; }
    const chip = out >> 16 & 255, levels = out >> 8 & chip | uio[k + 1] & ~chip;
    for (let r = 0; r < rows.length; r++) {
      const now = r < 8 ? levels >> r & 1 | (chip >> r & 1 ? 2 : 4)
        : r < 15 ? out >> (r - 8) & 1 | 2 : r < 20 ? ui[k + 1] >> (r - 15) & 1 | 4 : out >> 7 & 1 | 2;
      if (now !== before[r]) { rows[r].edges.push([k + 1, now]); before[r] = now; }
      const off = r < 8 ? (differs >> (8 + r) | differs >> (16 + r)) & 1 : r < 15 ? differs >> (r - 8) & 1 : r < 20 ? 0 : differs >> 7 & 1;
      if (off) {
        const last = rows[r].bad.at(-1);
        if (last && last[1] >= k - 200) last[1] = k + 2; else rows[r].bad.push([k + 1, k + 2]);
      }
    }
    if (k % 4000 === 0) progress(k, clocks);
  }
  // A pin that never changes says nothing, and the reset map shows the pins of
  // engine 0 a second time.
  const moving = rows.filter(r => r.bad.length || (r.name !== 'MISO' && level(r).length));
  const shown = moving.filter((r, k) => r.bad.length || !moving.slice(0, k).some(o => same(o, r)));
  return {clocks, begin, compared, masked, wrong, first, rows: shown.map(({name, edges, bad}) => ({name, edges, bad}))};
}
const level = ({edges}) => edges.filter(([, v], k) => k && (v ^ edges[k - 1][1]) & 1).map(([t, v]) => t * 2 + (v & 1));
const same = (a, b) => level(a).join() === level(b).join();
