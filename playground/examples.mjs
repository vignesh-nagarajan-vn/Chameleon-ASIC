// The three v1.4-era examples: a hex printer with an LD table and an ST
// counter, an I2C register read, and capture then replay. Each one builds a
// fresh chip and talks to it only through its pins.
import {Bench} from './host.mjs';
import {uartFrames, i2cDecode, I2C_ADDRESS, I2C_TEXT} from './decode.mjs';

const HZ = 60_000_000;
const hex4 = v => v.toString(16).toUpperCase().padStart(4, '0');

export function runHex(program, {values, baud}, progress) {
  const ex = program.examples.hex;
  const b = new Bench(progress);
  b.stage = 'Loading SRAM over host SPI';
  b.frame(ex.load);
  b.stage = 'Configuring engine 0';
  b.frame(ex.config[baud].frame);
  const fifo = b.clock;
  b.stage = 'Writing the TX FIFO';
  b.write(ex.tx_fifo, values);
  const control = b.clock;
  b.stage = 'Printing';
  b.frame(ex.start);
  const period = HZ / baud;
  b.idle(Math.ceil(period * (44 * values.length + 4)));  // 10.75 bits a digit
  b.stage = 'Reading the counter';
  const read = b.clock;
  const [printed] = b.read(ex.printed, 1);
  const tx = Uint8Array.from(b.outputs, out => out & 1);
  const decoded = uartFrames(tx, control, period, read);
  const text = String.fromCharCode(...decoded.map(f => f.value));
  const expected = values.map(hex4).join('');
  if (text !== expected) throw Error(`TX printed ${text}, expected ${expected}`);
  if (printed !== values.length) throw Error(`Counter reads ${printed}, expected ${values.length}`);
  return b.result({kind: 'uart', pin: 0, baud, period, fifo, control, decoded, tx,
                   printed, text, counter: ex.printed});
}

// I2C target written from the I2C specification (NXP UM10204): 7-bit
// address, a register pointer set by the first written byte, reads from the
// pointer with auto-increment, and clock stretching before each byte it sends.
// step() takes the resolved bus and returns what it pulls low.
export class I2cTarget {
  constructor(address, memory, stretch) {
    Object.assign(this, {address, memory, stretch});
    this.prev = [1, 1];
    this.sclLow = this.sdaLow = false;
    this.active = false;
    this.wait = 0;
    this.ptr = 0;
  }
  begin() {
    Object.assign(this, {active: true, addressed: false, send: false,
                         bit: 0, shift: 0, sdaLow: false, pointer: true});
  }
  load() {
    this.byte = this.memory[this.ptr++ & 255];
    this.wait = this.stretch;
    this.sdaLow = !(this.byte & 128);
  }
  step(scl, sda) {
    const [pscl, psda] = this.prev;
    this.prev = [scl, sda];
    if (this.wait) this.wait--;
    this.sclLow = this.wait > 0;
    if (scl && pscl && psda && !sda) return this.begin();          // START
    if (scl && pscl && !psda && sda) { this.active = false; this.sdaLow = false; return; }  // STOP
    if (!this.active) return;
    if (!pscl && scl) {                     // rising edge: sample
      this.bit++;
      if (!this.send && this.bit <= 8) this.shift = (this.shift << 1) | sda;
      if (this.send && this.bit === 9) this.acked = !sda;
    }
    if (pscl && !scl) {                     // falling edge: change SDA
      if (this.bit === 8 && !this.send) {   // a byte came in: ACK or ignore
        const byte = this.shift & 255;
        if (!this.addressed) {
          if (byte >> 1 !== this.address) { this.active = false; return; }
          this.addressed = true;
          this.read = byte & 1;
        } else if (this.pointer) {
          this.ptr = byte;
          this.pointer = false;
        } else {
          this.memory[this.ptr++ & 255] = byte;
        }
        this.sdaLow = true;
      } else if (this.bit === 8 && this.send) {
        this.sdaLow = false;                // release for the controller's ACK
      } else if (this.bit === 9) {
        this.bit = 0;
        this.shift = 0;
        this.sdaLow = false;
        if (this.read && (!this.send || this.acked)) {
          this.send = true;
          this.load();
        } else if (this.send) {
          this.active = false;              // NACK: the controller ends the read
        }
      } else if (this.send && this.bit >= 1 && this.bit <= 7) {
        this.sdaLow = !((this.byte >> (7 - this.bit)) & 1);
      }
    }
  }
}

// The same TX words as chameleon.host.i2c_transfer_write and _read.
const i2cWrite = (byte, start = false, stop = false) =>
  (start << 15) | (((~byte & 255) << 1) << 6) | (stop << 5);
const i2cRead = (ack, start = false, stop = false) =>
  (start << 15) | (ack << 6) | (stop << 5);


export function runI2c(program, {reg, count}, progress) {
  const ex = program.examples.i2c;
  const memory = Array.from({length: 256}, (_, i) => I2C_TEXT.charCodeAt(i % I2C_TEXT.length));
  const target = new I2cTarget(I2C_ADDRESS, memory, 80);
  const scl = [], sda = [];
  let drive = [false, false];
  const bus = out => {
    const uio = (out >> 8) & 3, oe = (out >> 16) & 3;
    if (uio & oe) throw Error('An open-drain line drove high');
    const c = +!(drive[0] || oe & 1), d = +!(drive[1] || oe & 2);
    scl.push(c);
    sda.push(d);
    target.step(c, d);
    drive = [target.sclLow, target.sdaLow];
    return c | d << 1;                      // ui_in[1:0]
  };
  const b = new Bench(progress, bus);
  b.stage = 'Loading SRAM over host SPI';
  b.frame(ex.load);
  b.stage = 'Configuring engine 1';
  b.frame(ex.config);
  b.frame(ex.start);
  const a = I2C_ADDRESS << 1;
  const words = [i2cWrite(a, true), i2cWrite(reg), i2cWrite(a | 1, true),
                 ...Array.from({length: count}, (_, k) => i2cRead(+(k < count - 1), false, k === count - 1))];
  const pending = [...words], received = [];
  const first = b.clock;
  b.stage = 'Host polls FIFO_STATUS';
  while (received.length < words.length) {
    if (b.clock - first > 200_000) throw Error('The I2C transfer did not finish');
    const status = b.read(ex.fifo_status, 1)[0];
    const room = 2 - (status & 3), level = (status >> 2) & 3;
    if (room && pending.length) b.write(ex.tx_fifo, pending.splice(0, room));
    if (level) received.push(...b.read(ex.rx_fifo, level));
  }
  b.idle(Math.ceil(16 * ex.div / 256 * 8));
  const expected = [a, reg, a | 1].map(v => v << 1)
    .concat(Array.from({length: count}, (_, k) => (memory[(reg + k) & 255] << 1) | +(k === count - 1)));
  if (received.join() !== expected.join()) {
    throw Error('RX words ' + received.map(w => w.toString(16)) + ', expected ' + expected.map(w => w.toString(16)));
  }
  const events = i2cDecode(scl, sda);
  const data = received.slice(3).map(w => (w >> 1) & 255);
  return b.result({kind: 'logic', words, received, data, events, first,
                   text: String.fromCharCode(...data),
                   channels: [{name: 'SCL', samples: Uint8Array.from(scl)},
                              {name: 'SDA', samples: Uint8Array.from(sda)}]});
}

export function runCapture(program, {bytes}, progress) {
  const ex = program.examples.capture;
  const bit = HZ / 1_000_000;               // 1 Mbaud: 60 clocks a bit
  const words = Math.ceil(bytes.length * 10 * bit / (4 * ex.period)) + 1;
  let sendAt = Infinity;
  const level = clock => {
    const k = Math.floor((clock - sendAt) / bit);
    if (clock < sendAt || k >= 10 * bytes.length) return 1;
    const frame = Math.floor(k / 10), pos = k % 10;
    return pos === 0 ? 0 : pos === 9 ? 1 : (bytes[frame] >> (pos - 1)) & 1;
  };
  const b = new Bench(progress, (out, clock) => level(clock + 1));
  b.pins = 1;
  b.stage = 'Loading both programs over host SPI';
  b.frame(ex.load);
  b.stage = 'Configuring engines 2 and 0';
  b.frame(ex.capture_config);
  b.frame(ex.replay_config);
  b.write(ex.irq_mask, [1 << 2]);
  b.write(ex.capture_fifo, [((words - 1) << 16) | ex.buffer]);
  b.frame(ex.capture_start);
  b.stage = 'Capturing ui_in[0]';
  b.idle(4 * bit);
  sendAt = b.clock;
  if (!b.until(6, 1, 10 * bit * bytes.length + 64 * words)) throw Error('Capture did not raise IRQ');
  const captured = b.clock;
  b.stage = 'Reading the buffer over host SPI';
  b.write(ex.irq_mask, [1 << 0]);
  const stored = b.read(ex.buffer, words);
  b.stage = 'Replaying on uo_out[0]';
  b.write(ex.replay_fifo, [((words - 1) << 16) | ex.buffer, 0xFF << 24]);
  const replayAt = b.clock;
  b.frame(ex.replay_start);
  if (!b.until(6, 1, 64 * words + 200)) throw Error('Replay did not raise IRQ');
  b.idle(2 * bit);
  const sent = Uint8Array.from(b.inputs, ui => ui & 1);
  const replay = Uint8Array.from(b.outputs, out => out & 1);
  const samples = stored.flatMap(w => [24, 16, 8, 0].map(s => (w >>> s) & 1));
  const expanded = Uint8Array.from([1, ...samples].flatMap(s => new Array(ex.period).fill(s)));
  const decode = (line, from) => uartFrames(line, from, bit).map(f => f.value);
  const want = bytes.join();
  for (const [name, got] of [['sent line', decode(sent, sendAt - 1)],
                             ['stored samples', decode(expanded, 0)],
                             ['replayed line', decode(replay, replayAt)]]) {
    if (got.join() !== want) throw Error(`UART on the ${name} reads ${got}, expected ${want}`);
  }
  return b.result({kind: 'capture', bytes, words, stored, samples, sendAt, captured,
                   replayAt, sent, replay, period: ex.period, bit,
                   sentStart: sent.indexOf(0, sendAt - 1),
                   replayStart: replay.indexOf(0, replay.indexOf(1, replayAt + 1))});
}
