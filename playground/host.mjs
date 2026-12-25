// Host SPI driver and pin recorder for the examples. It drives only the pins:
// ui_in[7:5] are CS_N, SCK and MOSI (mode 0, six clocks per half-period,
// 5 MHz at 60 MHz), uo_out[7] is MISO. The chip interface is
// step(ui_in, uio_in), which returns uo_out | uio_out << 8 | uio_oe << 16.
import {createChip} from './chip.js';

const CS = 128, SCK = 64, MOSI_BIT = 5;

export class Bench {
  // bus(out, clock) returns ui_in[4:0] | uio_in << 8 for the next clock, from
  // the outputs of this one. A bus model (I2C target, UART source) lives there.
  constructor(progress = () => {}, bus = () => 0) {
    this.step = createChip().step;
    this.bus = bus;
    this.pins = this.uio = 0;
    this.inputs = [];
    this.uios = null;                     // an array here records uio_in too
    this.outputs = [];
    this.progress = progress;
    this.stage = '';
  }
  get clock() { return this.inputs.length; }
  hold(host, n) {
    for (let c = 0; c < n; c++) {
      const ui = host | this.pins;
      const out = this.step(ui, this.uio);
      this.inputs.push(ui);
      this.uios?.push(this.uio);
      this.outputs.push(out);
      const next = this.bus(out, this.inputs.length - 1);
      this.pins = next & 31;
      this.uio = next >> 8 & 255;
      if (this.inputs.length % 2000 === 0) this.progress(this.stage, this.clock);
    }
    return this.outputs[this.outputs.length - 1];
  }
  idle(n) { this.hold(CS, n); }
  // One frame: CS low, bytes MSB first, CS high. Returns the MISO bytes.
  frame(bytes) {
    const miso = [];
    this.hold(0, 6);
    for (const byte of bytes) {
      let got = 0;
      for (let b = 7; b >= 0; b--) {
        const mosi = ((byte >> b) & 1) << MOSI_BIT;
        got = (got << 1) | ((this.hold(mosi, 6) >> 7) & 1);  // before the rising edge
        this.hold(mosi | SCK, 6);
      }
      miso.push(got);
    }
    this.hold(0, 6);
    this.hold(CS, 12);
    return miso;
  }
  write(addr, words) {
    this.frame([1, addr >> 8, addr & 255, ...words.flatMap(bytesOf)]);
  }
  read(addr, count) {
    const miso = this.frame([2, addr >> 8, addr & 255, ...new Array(1 + 4 * count).fill(0)]);
    return Array.from({length: count}, (_, k) =>
      miso.slice(4 + 4 * k, 8 + 4 * k).reduce((w, b) => (w * 256) + b, 0));
  }
  // Clocks until uo_out bit `bit` reads `level`, at most `limit`.
  until(bit, level, limit) {
    for (let c = 0; c < limit; c++) {
      if (((this.hold(CS, 1) >> bit) & 1) === level) return true;
    }
    return false;
  }
  result(extra) {
    return {inputs: Uint8Array.from(this.inputs),
            outputs: Uint32Array.from(this.outputs), ...extra};
  }
}

export const bytesOf = w => [w >>> 24, (w >>> 16) & 255, (w >>> 8) & 255, w & 255];
