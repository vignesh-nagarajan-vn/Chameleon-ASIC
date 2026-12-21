// Shared by the browser worker and Node. The only chip interface is tick(ui_in).
import * as compiled from './chip.js';

const createChip = compiled.default?.createChip ?? globalThis.createChip;

export function simulate(program, {bytes, pin, baud}, progress = () => {}) {
  const {tick} = createChip();
  const {div, frames} = program.config[baud];
  const period = 8 * div / 256;
  const inputs = [], outputs = [];
  const hold = (ui, n) => {
    for (let c = 0; c < n; c++) {
      inputs.push(ui);
      outputs.push(tick(ui)); // Sample uo_out after each clock.
    }
  };
  function write(data) {
    hold(0, 6);
    for (const byte of data) {
      for (let b = 7; b >= 0; b--) {
        const mosi = ((byte >>> b) & 1) << 5;
        hold(mosi, 6);
        hold(mosi | 64, 6);
      }
    }
    hold(0, 6);
    hold(128, 12);
  }

  progress('Loading SRAM');
  write(program.load);
  progress('Configuring engine');
  write(frames[pin]);
  // One 32-bit big-endian FIFO word per byte. Fill before starting so there
  // are no gaps due to the host SPI clock during back-to-back frames.
  const fifo = inputs.length;
  write([...program.fifo, ...bytes.flatMap(b => [0, 0, 0, b])]);
  const control = inputs.length;
  write(program.start);
  progress('Sampling TX');
  hold(128, Math.ceil(period * (10 * bytes.length + 3)) + 64);

  const tx = Uint8Array.from(outputs, value => (value >> pin) & 1);
  const decoded = [];
  let pos = control;
  while (pos < tx.length && !tx[pos]) pos++;
  const idle = pos;
  while (pos < tx.length) {
    while (pos < tx.length && tx[pos]) pos++;
    if (pos === tx.length) break;
    const start = pos;
    const bits = Array.from({length: 10}, (_, k) => tx[start + Math.floor((k + .5) * period)]);
    if (bits[0] !== 0 || bits[9] !== 1) throw Error('Invalid start or stop bit');
    const value = bits.slice(1, 9).reduce((v, bit, k) => v | (bit << k), 0);
    decoded.push({start, bits, value});
    pos = start + Math.floor(9.5 * period);
  }
  if (decoded.length !== bytes.length || decoded.some((f, i) => f.value !== bytes[i])) {
    throw Error('TX did not match the FIFO payload');
  }
  return {pin, baud, period, fifo, control, idle, decoded, tx,
          inputs: Uint8Array.from(inputs), outputs: Uint8Array.from(outputs)};
}
