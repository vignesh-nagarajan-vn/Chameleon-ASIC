// Decoders for a visitor's run, on edge lists: [[clock, level], ...] in time
// order, where the first entry is the level at the start. test_try.py compares
// the UART and SPI readings with sigrok.

export function at(edges, clock) {
  let low = 0, high = edges.length - 1;
  while (low < high) {
    const mid = (low + high + 1) >> 1;
    if (edges[mid][0] <= clock) low = mid;
    else high = mid - 1;
  }
  return edges[low][1];
}

const reverse = (value, n) => { let r = 0; for (let k = 0; k < n; k++) r |= (value >> k & 1) << (n - 1 - k); return r; };

// Eight data bits, sampled at bit centers. A frame with a wrong parity or stop
// bit is marked `bad`, and one that the end of the run cuts off is left out.
export function uart(edges, end, {bit, parity = 'none', msb = false}) {
  const out = [], length = parity === 'none' ? 10 : 11;
  let free = -1;
  for (let k = 1; k < edges.length; k++) {
    const [start, level] = edges[k];
    if (level || start < free) continue;
    if (start + length * bit > end + bit / 2) break;
    const bits = Array.from({length}, (_, i) => at(edges, start + (i + .5) * bit));
    if (bits[0]) continue;                                      // shorter than half a bit
    let value = bits.slice(1, 9).reduce((v, b, i) => v | b << i, 0), bad = '';
    const ones = bits.slice(1, 10).reduce((n, b) => n + b, 0);
    if (parity !== 'none' && ones % 2 !== (parity === 'odd' ? 1 : 0)) bad = 'parity';
    if (!bits.at(-1)) bad = 'stop bit';
    if (msb) value = reverse(value, 8);
    out.push({from: start, to: start + length * bit, value, bad});
    // After a low stop bit the next start needs the line to go high first.
    free = start + (length - .5) * bit;
  }
  return out;
}

export function spi(sck, data, cs, end, {mode = 0, msb = true, bits = 8} = {}) {
  const out = [], idle = mode >> 1, rising = (mode === 0 || mode === 3) ? 1 : 0;
  let value = 0, count = 0, from = 0, last = sck[0][1];
  const starts = cs ? cs.filter(([, level], k) => k && !level).map(e => e[0]) : [];
  let select = 0;
  for (const [clock, level] of sck.slice(1)) {
    if (level === last) continue;
    last = level;
    while (select < starts.length && starts[select] <= clock) { count = value = 0; select++; }
    if (cs && at(cs, clock)) { count = value = 0; continue; }
    if (level !== rising || clock > end) continue;
    if (!count) from = clock;
    const b = at(data, clock - 1);                              // before the edge
    value = msb ? value << 1 | b : value | b << count;
    if (++count === bits) {
      out.push({from, to: clock, value});
      count = value = 0;
    }
  }
  return out.map(w => ({...w, idle}));
}

// The high pulses of a line, their lengths in units of `unit` clocks.
export function pulses(edges, end, unit) {
  const out = [];
  let from = null;
  edges.forEach(([clock, level], k) => {
    if (level && from === null) from = k ? clock : null;
    if (!level && from !== null) { out.push({from, to: clock, value: Math.round((clock - from) / unit * 10) / 10}); from = null; }
  });
  return out.filter(p => p.to <= end);
}
