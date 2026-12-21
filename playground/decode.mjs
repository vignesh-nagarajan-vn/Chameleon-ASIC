// Decoders and constants shared by the worker and the page. No chip import,
// so the page can load this without the simulator.

export const I2C_TEXT = 'Chameleon read this from an I2C target. ';
export const I2C_ADDRESS = 0x50;

// UART 8N1 frames on a 0/1 line, sampled at bit centers. Returns
// [{start, bits, value}], stopping at the first bad start or stop bit.
export function uartFrames(line, from, period, to = line.length) {
  const frames = [];
  let pos = from;
  while (pos < to && !line[pos]) pos++;   // wait for the idle level
  while (pos < to) {
    while (pos < to && line[pos]) pos++;
    if (pos + 10 * period >= line.length) break;
    const start = pos;
    const bits = Array.from({length: 10}, (_, k) => line[start + Math.floor((k + .5) * period)]);
    if (bits[0] !== 0 || bits[9] !== 1) break;
    frames.push({start, bits, value: bits.slice(1, 9).reduce((v, b, k) => v | (b << k), 0)});
    pos = start + Math.floor(9.5 * period);
  }
  return frames;
}

// Bus decoder for the trace labels: START, STOP, and each byte with its ACK.
export function i2cDecode(scl, sda) {
  const events = [];
  let bits = null, first = 0, afterStart = false;
  for (let c = 1; c < scl.length; c++) {
    if (scl[c] && scl[c - 1] && sda[c] !== sda[c - 1]) {
      if (!sda[c]) {
        events.push({at: c, end: c, text: afterStart || bits ? 'Sr' : 'S', kind: 'start'});
        bits = [];
        afterStart = true;
      } else {
        events.push({at: c, end: c, text: 'P', kind: 'stop'});
        bits = null;
        afterStart = false;
      }
    } else if (bits && !scl[c - 1] && scl[c]) {
      if (!bits.length) first = c;
      bits.push(sda[c]);
      if (bits.length === 9) {
        const byte = bits.slice(0, 8).reduce((v, b) => (v << 1) | b, 0);
        const label = afterStart ? `${(byte >> 1).toString(16).toUpperCase()} ${byte & 1 ? 'R' : 'W'}`
                                 : byte.toString(16).toUpperCase().padStart(2, '0');
        events.push({at: first, end: c, text: label, kind: afterStart ? 'address' : 'data',
                     ack: !bits[8], byte});
        bits = [];
        afterStart = false;
      }
    }
  }
  return events;
}
