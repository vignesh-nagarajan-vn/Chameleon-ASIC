// The serial breakpoint, live: programs/uart_break on the compiled chip,
// between a sender and a receiver. Both are models of a UART with a clock of
// their own; in demos/serial-break they are two Linux machines.
import {Bench} from './host.mjs';

const REST = 12_000;            // clocks a stop lasts at least, 0.2 ms

// The bytes on a line from its edges [clock, level].
export function letters(edges, bit) {
  const out = [];
  let free = -1;
  for (const [clock, level] of edges) {
    if (level || clock < free) continue;
    let value = 0, last = 1;
    for (let k = 0, e = 0; k < 8; k++) {
      while (e < edges.length && edges[e][0] <= clock + (k + 1.5) * bit) last = edges[e++][1];
      value |= last << k;
    }
    free = clock + 9.4 * bit;
    out.push({from: clock, to: clock + 10 * bit, letter: String.fromCharCode(value)});
  }
  return out;
}

export class Serial {
  constructor(program, progress) {
    const ex = this.ex = program.examples.serial;
    this.queue = [];
    this.at = 0;                                // the next place in the ring
    this.clear();
    this.bench = new Bench(progress, out => this.board(out));
    this.bench.pins = 1;
    this.bench.stage = 'Loading the program';
    for (const frame of ex.setup) this.bench.frame(frame);
    this.bench.idle(2000);
  }
  clear() {
    this.clock = 0;
    this.sent = [[0, 1]];
    this.got = [[0, 1]];
  }
  board(out) {
    // The sender is 1 % fast. It looks at its flow control before each byte.
    const bit = this.ex.bit * .99;
    if (!this.frame && this.queue.length && !(out >> 1 & 1)) {
      this.frame = this.queue.shift() << 1 | 512;
      this.age = 0;
    }
    let level = 1;
    if (this.frame) {
      level = this.frame >> Math.floor(this.age / bit) & 1;
      if (++this.age >= 10 * bit) this.frame = 0;
    }
    if (level !== this.sent.at(-1)[1]) this.sent.push([this.clock, level]);
    if ((out & 1) !== this.got.at(-1)[1]) this.got.push([this.clock, out & 1]);
    this.clock++;
    return level;
  }
  run() { return {sent: [...this.sent], got: [...this.got], clock: this.clock}; }
  // Type a line. The chip stops before its first letter gets out.
  send(text) {
    const {slot, arm, skip} = this.ex;
    this.bench.write(slot, skip);
    this.bench.write(slot + 1, arm.slice(1));
    this.bench.write(slot, [arm[0] | text.charCodeAt(0)]);
    this.bench.inputs = [];
    this.bench.outputs = [];
    this.clear();
    this.length = text.length + 1;
    this.queue = [...text, '\n'].map(c => c.charCodeAt(0));
    if (!this.bench.until(6, 1, 20_000)) throw Error('The breakpoint did not hit');
    while (this.queue.length || this.frame) this.bench.idle(200);
    this.bench.idle(REST);
    if (this.got.length > 1) throw Error('A letter got out during the stop');
    const waiting = this.places().map(([a, n]) => this.bench.read(a, n)).flat();
    return {run: this.run(), waiting: String.fromCharCode(...waiting)};
  }
  // The places of the line in the ring, as [address, count].
  places() {
    const {ring, places} = this.ex, first = Math.min(this.length, places - this.at);
    return [[ring + this.at, first], [ring, this.length - first]].filter(p => p[1]);
  }
  // Put `text` in the place of what waits, and let the line go on.
  go(text) {
    if (text.length + 1 !== this.length) throw Error('The number of letters has to stay the same');
    let codes = [...text, '\n'].map(c => c.charCodeAt(0));
    for (const [a, n] of this.places()) {
      this.bench.write(a, codes.slice(0, n));
      codes = codes.slice(n);
    }
    this.at = (this.at + this.length) % this.ex.places;
    this.bench.frame(this.ex.clear);
    this.bench.write(this.ex.hold, [0]);
    this.bench.idle(Math.ceil((this.length * 10.5 + 10) * this.ex.bit));
    const run = this.run();
    return {run, got: letters(run.got, this.ex.bit).map(l => l.letter).join('')};
  }
}
