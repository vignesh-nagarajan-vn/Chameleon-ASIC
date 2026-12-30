// Reads the waveform under the picture of the chip: from the levels of the pins alone to what they say.
// Each reader gives [{from, to, text}] in clocks of the scene. The check compares the texts with the caption,
// and the page writes them over the waveform.

const ascii = v => v > 32 && v < 127 ? String.fromCharCode(v) : '0x' + v.toString(16).padStart(2, '0');

// The level of each pin in each clock.
export function levels(scene) {
  const out = scene.pins.map(() => new Uint8Array(scene.clocks)), now = scene.pins.map(p => p[2]);
  for (let k = 0; k < scene.clocks; k++) {
    for (let j = scene.pinFirst[k]; j < scene.pinFirst[k + 1]; j++) now[scene.pinChange[j]] ^= 1;
    now.forEach((v, p) => { out[p][k] = v; });
  }
  return out;
}

function uart([tx], bit = 60) {
  const out = [];
  for (let k = 1; k < tx.length; k++) {
    if (tx[k] || !tx[k - 1] || k + 9.5 * bit >= tx.length) continue;
    const bits = Array.from({length: 10}, (_, i) => tx[Math.round(k + (i + .5) * bit)]);
    if (bits[0] || !bits[9]) { out.push({from: k, to: k + 10 * bit, text: 'framing error'}); break; }
    out.push({from: k, to: k + 10 * bit, text: ascii(bits.slice(1, 9).reduce((v, b, i) => v | b << i, 0))});
    k += Math.round(9.5 * bit);
  }
  return out;
}

const crc16 = bytes => { let c = 0xffff; for (const b of bytes) { c ^= b; for (let k = 0; k < 8; k++) c = c & 1 ? c >> 1 ^ 0xa001 : c >> 1; } return c ^ 0xffff; };
function usb([dp, dm], bit = 40) {
  let k = 1;
  while (k < dp.length && !(dp[k] && !dp[k - 1])) k++;                     // J to K
  const bytes = [], marks = [];
  let last = 0, ones = 0, bits = [], from = k, end = 0;
  for (let at = k; at + bit / 2 < dp.length; at += bit) {
    const a = dp[at + bit / 2], b = dm[at + bit / 2];
    if (!a && !b) { end = at; break; }
    const one = a === last ? 1 : 0;
    last = a;
    if (ones === 6) { ones = 0; if (one) return [{from: at, to: at + bit, text: 'stuffing error'}]; continue; }
    ones = one ? ones + 1 : 0;
    if (!bits.length) from = at;
    bits.push(one);
    if (bits.length === 8) { bytes.push(bits.reduce((v, x, i) => v | x << i, 0)); marks.push([from, at + bit]); bits = []; }
  }
  const data = bytes.slice(2, -2), good = bytes.length > 3 && crc16(data) === (bytes.at(-2) | bytes.at(-1) << 8);
  return bytes.map((v, i) => ({from: marks[i][0], to: marks[i][1], text:
    i === 0 ? (v === 0x80 ? 'sync' : '?') : i === 1 ? ({0xc3: 'DATA0', 0x4b: 'DATA1'}[v] ?? '?') : i < bytes.length - 2 ? ascii(v) : null}))
    .filter(m => m.text).concat(bytes.length > 3 ? [{from: marks.at(-2)[0], to: marks.at(-1)[1], text: good ? 'checksum' : 'bad checksum'}] : [])
    .concat(end ? [{from: end, to: end + 2 * bit, text: 'end'}] : []);
}

const SYMBOLS = [0b11110, 0b01001, 0b10100, 0b10101, 0b01010, 0b01011, 0b01110, 0b01111, 0b10010, 0b10011, 0b10110, 0b10111, 0b11010, 0b11011, 0b11100, 0b11101];
function crc32(bytes) { let c = -1; for (const b of bytes) { c ^= b; for (let k = 0; k < 8; k++) c = c & 1 ? c >>> 1 ^ 0xedb88320 : c >>> 1; } return ~c >>> 0; }
function pd([cc], half = 25) {
  const edges = [];
  for (let k = 1; k < cc.length; k++) if (cc[k] !== cc[k - 1]) edges.push(k);
  // a long gap is a 0, two short ones are a 1. The first long gap sets the phase.
  let i = 1;
  while (i < edges.length && Math.round((edges[i] - edges[i - 1]) / half) !== 2) i++;
  const bits = [];
  for (i--; i + 1 < edges.length;) {
    const wide = Math.round((edges[i + 1] - edges[i]) / half);
    if (wide === 2) { bits.push([0, edges[i]]); i++; } else if (wide === 1 && i + 2 < edges.length) { bits.push([1, edges[i]]); i += 2; } else break;
  }
  const text = bits.map(b => b[0]).join(''), sop = [0b11000, 0b11000, 0b11000, 0b10001].map(s => [0, 1, 2, 3, 4].map(k => s >> k & 1).join('')).join(''), start = text.indexOf(sop);
  if (start < 0) return [];
  const at = k => (bits[k] ?? [0, bits.at(-1)[1] + 2 * half])[1], out = [{from: at(start), to: at(start + 20), text: 'start'}], bytes = [];
  let k = start + 20;
  for (; k + 10 <= bits.length; k += 10) {
    const pair = [0, 5].map(o => SYMBOLS.indexOf([0, 1, 2, 3, 4].reduce((v, b) => v | bits[k + o + b][0] << b, 0)));
    if (pair.includes(-1)) break;
    bytes.push(pair[0] | pair[1] << 4);
  }
  if (bytes.length < 6) return out;
  const n = bytes.length - 4, word = p => (bytes[p] | bytes[p + 1] << 8 | bytes[p + 2] << 16 | bytes[p + 3] << 24) >>> 0;
  const head = bytes[0] | bytes[1] << 8, b0 = start + 20;
  out.push({from: at(b0), to: at(b0 + 20), text: (head & 31) === 1 && head >> 12 ? 'offer' : 'message ' + (head & 31)});
  for (let p = 2; p < n; p += 4) { const o = word(p); out.push({from: at(b0 + p * 10), to: at(b0 + (p + 4) * 10), text: `${(o >> 10 & 1023) / 20} V, ${(o & 1023) / 100} A`}); }
  out.push({from: at(b0 + n * 10), to: at(b0 + (n + 4) * 10), text: crc32(bytes.slice(0, n)) === word(n) ? 'checksum' : 'bad checksum'});
  return out;
}

// Eight bits at eight rising edges of the clock line, from `from` on.
function byteAt(scl, sda, from) {
  let v = 0, n = 0, first = 0;
  for (let k = Math.max(1, from); k < scl.length; k++) if (scl[k] && !scl[k - 1]) {
    first ||= k; v = v << 1 | sda[k];
    if (++n === 8) { let to = k; while (to < scl.length && scl[to]) to++; return {from: first, to, text: String(v)}; }
  }
  return null;
}
function breakpoint([sclIn, sdaIn, sclOut, sdaOut]) {
  const a = byteAt(sclIn, sdaIn, 0);
  if (!a) return [];
  let k = a.to;
  while (k < sclOut.length && !sclOut[k]) k++;                              // the clock line that the chip holds
  const b = byteAt(sclOut, sdaOut, k);
  return [{...a, pin: 0}, {from: a.to, to: k, text: 'held', pin: 2, held: true}, ...b ? [{...b, pin: 2}] : []];
}

const READERS = {uart, usb, pd, break: breakpoint};
export const read = (name, scene) => READERS[name]?.(levels(scene)) ?? [];
