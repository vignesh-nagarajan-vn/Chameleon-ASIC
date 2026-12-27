// Things to put on the header of the virtual board. Each looks at the levels of the
// wires and at nothing else. watch() gets the levels after every change, as a word of GPIO
// bits, with the time in ns. It returns the wires that the device pulls low.
import {GPIO} from './board.mjs';

const wire = n => 1 << GPIO.uio[n];

// A thermometer on I2C, with its two pull-up resistors: SCL on uio0, SDA on uio1, or on
// two other wires. The address, the register and the format are those of a TMP102 (TI, SBOS397). Reading
// register 0 is all it can do.
export class Thermometer {
  static ADDRESS = 0x48;
  constructor(scl = 0, sda = 1) {
    this.clock = wire(scl); this.data = wire(sda);
    this.mask = this.value = this.clock | this.data;     // released, both wires are high
    this.celsius = 21.5;
    this.scl = this.sda = 1;
    this.low = 0;
    this.reads = 0;                                      // complete readings
    this.release();
  }
  release() { this.bits = 0; this.count = 0; this.state = 'idle'; this.low = 0; }

  watch(levels) {
    const scl = +!!(levels & this.clock), sda = +!!(levels & this.data), was = this.scl, before = this.sda;
    this.scl = scl; this.sda = sda;
    if (scl && was && sda !== before) {                  // START or STOP
      this.release();
      if (!sda) this.state = 'address';
    } else if (scl && !was) {
      this.count++;
      if (this.count <= 8) this.bits = this.bits << 1 | sda;
      else this.acknowledged = !sda;
    } else if (!scl && was && this.state !== 'idle') this.clockFell();
    return this.low;
  }

  clockFell() {
    const sending = this.state === 'send';
    if (this.count === 8) {                              // the ninth bit is next
      this.low = 0;
      if (this.state === 'address') {
        if (this.bits >> 1 & 0x7f ^ Thermometer.ADDRESS) { this.release(); return; }
        this.next = this.bits & 1 ? 'send' : 'pointer';
        this.low = this.data;
      } else if (!sending) this.low = this.data;
      return;
    }
    if (this.count === 9) {                              // a byte is over
      this.count = 0;
      this.low = 0;
      if (this.state === 'address') {
        this.state = this.next;
        const sixteenths = Math.max(-2048, Math.min(2047, Math.round(this.celsius * 16)));
        this.answer = [sixteenths >> 4 & 255, sixteenths << 4 & 255];
        this.at = 0;
      } else if (sending) {
        if (!this.acknowledged) { this.reads += this.at === 1; this.state = 'idle'; return; }
        this.at++;
      }
      this.bits = 0;
    }
    if (this.state === 'send') this.low = (this.answer[this.at] ?? 255) >> 7 - this.count & 1 ? 0 : this.data;
  }
}

// Four WS2812B in a row on uio0. A pulse is a 1 if it is longer than 0.6 us. The lights
// change after 50 us of low, as the data sheet says (Worldsemi, WS2812B).
export class Strip {
  static COUNT = 4;
  constructor() {
    this.mask = this.value = 0;
    this.lights = Array(Strip.COUNT).fill(0);            // GRB
    this.frames = 0;                                     // whole frames of 96 bits
    this.odd = 0;                                        // pulses or pauses outside the data sheet
    this.bits = [];
    this.level = 0; this.since = -Infinity;
  }
  watch(levels, when) {
    const level = +!!(levels & wire(0));
    if (level === this.level) return 0;
    const length = when - this.since;
    if (level) { if (length >= 50e3) this.latch(); }
    else {
      const one = length > 600;
      if (Math.abs(length - (one ? 800 : 400)) > 150 + 1) this.odd++;
      this.bits.push(+one);
    }
    this.level = level; this.since = when;
    return 0;
  }
  latch() {
    if (this.bits.length === 24 * Strip.COUNT) {
      this.lights = this.lights.map((_, n) => parseInt(this.bits.slice(24 * n, 24 * n + 24).join(''), 2));
      this.frames++;
    }
    this.bits = [];
  }
}

// A circuit of judge/ that knows one protocol and nothing else, listening to uio0. Its clock
// has 16 periods for each chip of the protocol, and has nothing to do with the chip's clock.
// protocol is a file that protocols.py made.
export class Reader {
  constructor({about, reader}) {
    this.mask = this.value = 0;
    this.period = 1e9 / 16 / about.rate;
    this.next = null;
    this.level = 0;
    this.frames = [];                                    // {values, ok, errors}
    this.values = [];
    this.run = reader((o, errors) => {
      if (o >> 16 & 1) this.values.push(o & 0xFFFF);
      if (!(o >> 17 & 1)) return;
      this.frames.push({values: this.values, ok: !!(o >> 18 & 1), errors});
      this.values = [];
    });
  }
  watch(levels, when) {
    this.next ??= when;
    const count = Math.max(0, Math.ceil((when - this.next) / this.period));
    this.run(count, this.level);
    this.next += count * this.period;
    this.level = +!!(levels & wire(0));
    return 0;
  }
}

// Many circuits on the same wire
export class Readers {
  constructor(files) { this.mask = this.value = 0; this.all = files.map(f => new Reader(f)); }
  watch(levels, when) { for (const r of this.all) r.watch(levels, when); return 0; }
  get readers() { return this.all.map(r => r.frames); }
}

// The same thermometer on uio2 and uio3, so that the chip sits between it and the board
export class Behind extends Thermometer { constructor() { super(2, 3); } }

export const DEVICES = {thermometer: Thermometer, behind: Behind, strip: Strip};
