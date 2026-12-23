// The breakpoint demo, live: programs/i2c_break on the compiled chip, between
// a bus controller and a temperature sensor. Both are models written from the
// I2C specification; in demos/breakpoints the controller's side is Linux.
//
// The page has no uio_in, so the crossbar routes the engine's four inputs to
// ui_in[3:0], and the bus model returns the resolved lines there. The chip
// pulls the lines low with the output enables of uio[3:0].
import {Bench} from './host.mjs';
import {I2cTarget} from './examples.mjs';

const HALF = 300;               // 100 kHz at 60 MHz
const HOLD = 21_000;            // clocks a stop lasts at least, 0.35 ms
export const SENSOR = 0x48;

// A controller as a list of [SCL low, SDA low, clocks, sample] steps.
class Controller {
  constructor() { Object.assign(this, {steps: [], left: 0, scl: false, sda: false, got: [], bits: [], nak: false}); }
  get busy() { return this.steps.length > 0; }
  bit(low, sample) {
    this.steps.push([true, low, HALF], [false, low, HALF / 2, sample], [false, low, HALF / 2]);
  }
  byte(value) {
    for (let k = 7; k >= 0; k--) this.bit(!(value >> k & 1));
    this.bit(false, 'ack');
  }
  start(address) {
    if (this.busy) this.steps.push([true, false, HALF]);
    this.steps.push([false, false, HALF], [false, true, HALF]);
    this.byte(address);
  }
  read(count) {
    for (let i = 0; i < count; i++) {
      for (let k = 0; k < 8; k++) this.bit(false, 'bit');
      this.bit(i < count - 1);
    }
  }
  stop() { this.steps.push([true, true, HALF], [false, true, HALF], [false, false, HALF]); }
  clock(scl, sda) {
    if (!this.busy) return;
    const [sclLow, sdaLow, clocks, sample] = this.steps[0];
    if (!this.left) {
      this.scl = sclLow;
      this.sda = sdaLow;
      this.left = clocks;
      return;
    }
    if (!sclLow && !scl) return;            // somebody stretches the clock
    if (--this.left) return;
    this.steps.shift();
    if (sample === 'bit' && this.bits.push(sda) === 8) {
      this.got.push(this.bits.reduce((v, b) => v << 1 | b, 0));
      this.bits = [];
    }
    if (sample === 'ack' && sda) this.nak = true;
  }
}

export class Wire {
  constructor(program, progress) {
    const ex = this.ex = program.examples.wire;
    this.changes = [];
    this.clock = 0;
    this.last = 15;
    this.controller = new Controller();
    this.memory = new Array(256).fill(0);
    this.sensor = new I2cTarget(SENSOR, this.memory, 0);
    this.bench = new Bench(progress, out => this.board(out));
    this.bench.pins = 15;
    this.bench.stage = 'Loading the program';
    for (const frame of ex.setup) this.bench.frame(frame);
  }
  board(out) {
    const low = out >> 16 & 15, c = this.controller, s = this.sensor;
    if (out >> 8 & low) throw Error('The chip drove a line high');
    const lines = +!(low & 1 || c.scl) | +!(low & 2 || c.sda) << 1
      | +!(low & 4 || s.sclLow) << 2 | +!(low & 8 || s.sdaLow) << 3;
    if (lines !== this.last) this.changes.push([this.clock, lines]);
    this.last = lines;
    this.clock++;
    c.clock(lines & 1, lines >> 1 & 1);
    s.step(lines >> 2 & 1, lines >> 3 & 1);
    return lines;
  }
  // A read of register 0, up to the stop. Returns the changes on the lines.
  begin(temperature) {
    this.bench.inputs = [];
    this.bench.outputs = [];
    this.changes = [[0, 15]];
    this.clock = 0;
    this.memory[0] = temperature;
    const c = this.controller = new Controller();
    c.start(SENSOR << 1);
    c.byte(0);
    c.start(SENSOR << 1 | 1);
    c.read(2);
    c.stop();
    if (!this.bench.until(6, 1, 200_000)) throw Error('The breakpoint did not hit');
    const stop = this.stopped();
    if (stop.value !== temperature) throw Error(`Stopped on ${stop.value}, not ${temperature}`);
    return stop;
  }
  // Hold the bus for a while and read the byte.
  stopped() {
    const changes = this.changes.length;
    this.bench.idle(HOLD);
    if (this.changes.length !== changes) throw Error('The bus moved during the stop');
    return {run: [...this.changes], value: this.bench.read(this.ex.byte, 1)[0]};
  }
  // Change the byte and let the bus go on, to the next byte with `step`.
  // Returns the next stop, or the whole transfer and what the controller got.
  go(value, step = false) {
    this.bench.write(this.ex.byte, [value]);
    if (step !== !!this.stepping) for (const frame of step ? this.ex.step : this.ex.unstep) this.bench.frame(frame);
    this.stepping = step;
    for (const frame of this.ex.resume) this.bench.frame(frame);
    for (let c = 0; this.controller.busy; c += 500) {
      if (c > 200_000) throw Error('The transfer did not finish');
      if (this.bench.until(6, 1, 500)) return this.stopped();
    }
    this.bench.idle(3000);
    if (this.controller.nak) throw Error('A byte was not acknowledged');
    return {run: [...this.changes], got: this.controller.got};
  }
}
