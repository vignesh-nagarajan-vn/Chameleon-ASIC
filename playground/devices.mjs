// Plays a recording of a real device (devices.json) into the chip and collects the
// words that the host reads. What a word means is in read(). No page code here:
// test_devices.mjs runs it in Node.
const FIFO_STATUS = 0x1022, RX_FIFO = 0x1021;   // of engine 0 (docs/host-interface.md)

export function play(Bench, device, progress = () => {}) {
  // As Bench, but nothing is kept: a recording has a million clocks.
  class Listener extends Bench {
    now = 0;
    get clock() { return this.now; }
    hold(host, n) {
      let out;
      for (let c = 0; c < n; c++) {
        out = this.step(host | this.pins, this.uio);
        this.now++;
        for (const w of wires) {
          while (w.at === this.now) {
            this.pins ^= 1 << w.pin;
            w.at += w.edges[++w.k] ?? Infinity;
          }
        }
        if (this.now % 20_000 === 0) progress((this.now - begin) / device.clocks);
      }
      return out;
    }
  }
  let wires = [], begin = 0;
  const b = new Listener(), got = [];
  device.wires.forEach((w, n) => { b.pins |= w.first << n; });
  b.hold(128, 300);
  for (const [address, words] of device.writes) b.write(address, words);
  begin = b.clock + 300;
  wires = device.wires.map((w, pin) => ({pin, edges: w.edges, k: 0, at: begin + (w.edges[0] ?? Infinity)}));
  const end = begin + device.clocks + 40_000;
  while (b.clock < end) {
    for (let left = b.read(FIFO_STATUS, 1)[0] >> 2 & 3; left; left--) {
      const word = b.read(RX_FIFO, 1)[0], at = (b.clock - begin) / device.clocks;
      const more = device.memory && !(word >>> 10 & 3) ? b.read(word & 1023, 8) : [];
      got.push({word, at: Math.min(1, at), more});
      progress(at, got.at(-1));
    }
    b.idle(600);
  }
  return got;
}

const volts = v => `${+(v).toFixed(2)} V`, amps = a => `${+(a).toFixed(2)} A`;
const hex = (v, n) => v.toString(16).toUpperCase().padStart(n, '0');

// USB Power Delivery: what the charger can give, and what the laptop takes.
function supply(p) {
  if (p >>> 30 === 0) return `${volts((p >> 10 & 1023) / 20)} ${amps((p & 1023) / 100)}`;
  if (p >>> 30 === 3) return `${+((p >> 8 & 255) / 10)} to ${volts((p >>> 17 & 255) / 10)} ${amps((p & 127) / 20)}`;
  return 'another kind';
}

/** [who, what] for each message, from the words of the chip. */
export const READ = {
  charger(got) {
    let offers = [];
    return got.map(({word, more: [head, ...data]}) => {
      if (word >>> 10 & 3) return ['', 'not read'];
      const count = head >> 12 & 7, type = head & 31, objects = data.slice(0, count);
      if (count && type === 1) {
        offers = objects.map(supply);
        return ['Charger', 'I have ' + offers.join(', ')];
      }
      if (count && type === 2) return ['Laptop', `Number ${objects[0] >>> 28 & 7}, please: ${offers[(objects[0] >>> 28 & 7) - 1]}`];
      return ['Charger', {3: 'Accepted', 4: 'No', 6: 'The new voltage is on'}[type] ?? `message ${type}`];
    });
  },
  caliper: got => got.map(({word: w}) => ['Caliper', w >>> 24 ? 'not read' : `${w >> 20 & 1 ? '-' : ''}${
    w >> 23 & 1 ? ((w & 0xFFFFF) / 2000).toFixed(4) + ' in' : ((w & 0xFFFFF) / 100).toFixed(2) + ' mm'}`]),
  fob: got => got.filter((_, k) => k % 2 === 0).map(({word}, k) => ['Key fob',
    word >> 8 ? 'not read' : `I am number ${hex(word & 255, 2)} ${hex(got[2 * k + 1]?.word ?? 0, 8)}`]),
  remote: got => got.map(({word}) => ['Remote', word >>> 24 === 1 ? 'The button is still down' : word >>> 24 ? 'not read' :
    `Device ${hex(word & 0xFFFF, 4)}, button ${hex(word >> 16 & 255, 2)}`]),
  tv(got) {
    const frames = [];                          // bit 9 starts a message, bit 0 ends it
    let now = [];
    for (const {word} of got) {
      if (word >> 9 & 1) now = [];
      now.push(word >> 1 & 255);
      if (word & 1) frames.push(now);
    }
    return frames.map(([to, code]) => ['TV', code === undefined ? 'Amplifier, are you there?' :
      code === 0x36 ? 'Everybody, switch off' : `${(to & 15) === 15 ? 'Everybody' : 'Amplifier'}, a private message (${hex(code, 2)})`]);
  },
};
/** The position (0 to 1) at which each message was complete. */
export const TIMES = {
  fob: got => got.filter((_, k) => k % 2).map(g => g.at),
  tv: got => got.filter(g => g.word & 1).map(g => g.at),
};
export const times = (name, got) => (TIMES[name] ?? (g => g.map(x => x.at)))(got);
