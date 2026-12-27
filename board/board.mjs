// The Tiny Tapeout demo board with an RP2040, in JavaScript: the emulated
// microcontroller (rp2040js), its flash, the project multiplexer with its ROM,
// and the wires to the chip that Hardcaml makes from hw/src. Node and the
// browser use the same file. README.md says what is real here and what is not.
//
// Time. The microcontroller leads: it runs one instruction and the clock moves
// by its cycles. The chip follows. It has a clock of its own, the PWM output on
// GPIO0, and it is brought up to date before the microcontroller reads a pin or
// moves one. Between those moments nobody could see the difference.

import {makeBurst} from './burst.mjs';
import {ERASE, PROGRAM, float} from './rom.mjs';

// GPIO of the board for Tiny Tapeout 6 and later with an RP2040, from
// ttboard/pins/gpio_map.py (GPIOMapTT06) of the board's firmware, v2.0.4.
export const GPIO = {
  clock: 0, reset: 1, muxReset: 2, muxNext: 3, muxEnable: 4,
  uo: [5, 6, 7, 8, 13, 14, 15, 16],
  ui: [9, 10, 11, 12, 17, 18, 19, 20],
  uio: [21, 22, 23, 24, 25, 26, 27, 28],
};
const spread = pins => byte => pins.reduce((v, pin, k) => v | (byte >> k & 1) << pin, 0);
const gather = pins => word => pins.reduce((v, pin, k) => v | (word >> pin & 1) << k, 0);
const toUo = spread(GPIO.uo), toUi = spread(GPIO.ui), toUio = spread(GPIO.uio);
export const uoOf = gather(GPIO.uo), uiOf = gather(GPIO.ui), uioOf = gather(GPIO.uio);
const bit = pin => 1 << pin;

// Position of our design on the multiplexer, and the shuttle's name in its ROM.
// Both are made up: no shuttle with this chip exists yet.
export const PROJECT = 'tt_um_vignesh_nagarajan_vn_chameleon';
export const ADDRESS = 5;
export const SHUTTLE = 'virtual';
export const SHUTTLE_JSON = JSON.stringify({projects: [
  {macro: 'tt_um_chip_rom', address: 0, title: 'Chip ROM', clock_hz: 0, danger_level: 'safe'},
  {macro: PROJECT, address: ADDRESS, title: 'Chameleon', clock_hz: 10000000, danger_level: 'safe'},
]});

// What the design at position 0 answers: ui_in is the address (ttboard/boot/rom.py).
const ROM = new Uint8Array(256);
ROM[0] = 0x78;
new TextEncoder().encode(`shuttle=${SHUTTLE}\nrepo=none\ncommit=none\n`).forEach((c, k) => { ROM[32 + k] = c; });

const FLASH = 0x10000000;

export function loadUf2(uf2, flash) {
  const view = new DataView(uf2.buffer, uf2.byteOffset, uf2.byteLength);
  for (let at = 0; at < uf2.length; at += 512) {
    if (view.getUint32(at, true) !== 0x0a324655) throw Error('Not a UF2 file');
    const size = view.getUint32(at + 16, true);
    flash.set(uf2.subarray(at + 32, at + 32 + size), view.getUint32(at + 12, true) - FLASH);
  }
}

export class Board {
  // rp2040js: the module. bootrom: from rom.mjs. firmware: a UF2 file. chip: from build/chip.mjs. stuck: pads that neither side
  // can move, such as {uio3: 0}. moved(when, levels, board) is called when a wire moves.
  constructor({rp2040js, bootrom, firmware, chip, stuck = {}, serial = () => {}, moved = null, random = Math.random}) {
    const {Simulator, USBCDC, ConsoleLogger, LogLevel} = rp2040js;
    this.clock = new Simulator().clock;
    const mcu = this.mcu = new rp2040js.RP2040(this.clock);
    this.cycle = 1e9 / mcu.clkSys;           // ns for a cycle of the microcontroller
    mcu.addClockListener(hertz => { this.sync(); this.cycle = 1e9 / hertz; this.retime(); });
    mcu.logger = new ConsoleLogger(LogLevel.Error);
    mcu.loadBootrom(new Uint32Array(bootrom.buffer.slice(bootrom.byteOffset, bootrom.byteOffset + 16384)));
    loadUf2(firmware, mcu.flash);
    this.burst = makeBurst(mcu);
    mcu.onBreak = number => (number < ERASE ? float(number, mcu.core) : this.flash(number));
    this.chip = chip;
    this.random = random;
    this.moved = moved;
    this.flashWrites = 0;
    this.projectClocks = 0;
    this.selected = false;
    this.position = 0;
    this.outside = {mask: 0, value: 0};      // what the header drives: GPIO bits
    this.contention = 0;                     // pads driven both ways at once
    this.device = null;
    this.stuckMask = this.stuckValue = this.projectMask = this.projectValue = 0;
    this.levels = 0;
    this.out = 0;                            // the chip's outputs
    this.hookPins();
    this.settle();
    for (const [name, level] of Object.entries(stuck)) this.stick(name, level);

    this.unsent = [];
    this.connected = false;
    const usb = this.usb = new USBCDC(mcu.usbCtrl);
    usb.onDeviceConnected = () => { this.connected = true; };
    usb.onSerialData = serial;
    mcu.core.PC = FLASH;
  }

  get now() { return this.clock.nanos; }

  flash(number) {
    const {registers} = this.mcu.core, {flash} = this.mcu;
    const at = registers[0];
    if (number === ERASE) {
      flash.fill(0xff, at, at + registers[1]);
    } else if (number === PROGRAM) {
      for (let k = 0; k < registers[2]; k++) flash[at + k] &= this.mcu.readUint8(registers[1] + k);
    } else {
      throw Error(`BKPT ${number}: the firmware stopped`);
    }
    this.flashWrites++;
  }

  // ---------------------------------------------------------------- the wires
  hookPins() {
    const {mcu} = this;
    // Reading the pins first brings the chip up to date.
    const inputs = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(mcu), 'gpioValues').get;
    Object.defineProperty(mcu, 'gpioValues', {get: () => { this.sync(); return inputs.call(mcu); }});
    for (const pin of mcu.gpio) pin.addListener(() => this.driven());
    // The project clock is slice 0, channel A of the PWM. The emulator would compute
    // every edge as an event. Here the edges are counted from the registers.
    const slice = mcu.pwm.channels[0], pwm = mcu.pwm;
    slice.alarmA.enable = slice.alarmB.enable = slice.alarmBottom.enable = false;
    const write = pwm.writeUint32.bind(pwm);
    pwm.writeUint32 = (offset, value) => { this.sync(); write(offset, value); this.retime(); };
    // PWM on or off the pin
    let ctrl = mcu.gpio[GPIO.clock].ctrl;
    Object.defineProperty(mcu.gpio[GPIO.clock], 'ctrl', {
      get: () => ctrl,
      set: value => { if (value !== ctrl) { this.sync(); ctrl = value; this.retime(); } },
    });
    this.period = 0;                          // of the project clock in ns, 0 when it stands
    this.edge = 0;                            // time of its next rising edge
  }

  retime() {
    const {mcu} = this, slice = mcu.pwm.channels[0];
    const divider = (slice.div >> 4 & 255 || 256) + (slice.div & 15) / 16;
    const high = slice.cc & 0xffff;
    const on = (mcu.gpio[GPIO.clock].ctrl & 31) === 4 && slice.csr & 1 && high && high <= slice.top;
    const period = on ? (slice.top + 1) * divider * 1e9 / mcu.clkSys : 0;
    if (period !== this.period) this.edge = this.now + period;
    this.period = period;
  }

  // The chip's clocks up to now.
  sync() {
    if (!this.period || this.edge > this.now) return;
    const count = Math.floor((this.now - this.edge) / this.period) + 1;
    const first = this.edge;
    this.edge += count * this.period;
    this.projectClocks += count;
    if (this.selected) this.tick(count, first);
  }

  // Eight bits with the broken wires of the project put in.
  broken(value, port) {
    return value & ~(this.projectMask >> port) & 255 | this.projectValue >> port & 255;
  }

  tick(count, first) {
    let at = 0;
    while (at < count) {
      const {levels} = this, base = at;
      const uio = uioOf(levels);
      // An output that comes back as an input has to be seen by the next clock.
      let again = false;
      const reached = this.chip.run(count - at, this.broken(uiOf(levels), 0), uio, levels >> GPIO.reset & 1, (k, out) => {
        this.out = out;
        this.settle(first + (base + k - 1) * this.period);
        again = uioOf(this.levels) !== uio;
        return again;
      });
      at += reached;
    }
  }

  // The microcontroller moved a pin.
  driven() {
    this.sync();
    const before = this.levels;
    this.settle();
    const rose = this.levels & ~before, has = pin => this.levels >> pin & 1;
    if (!has(GPIO.muxReset)) this.position = 0;
    else if (rose & bit(GPIO.muxNext)) this.position++;
    const was = this.selected;
    this.selected = !!has(GPIO.muxEnable) && this.position === ADDRESS;
    if (this.selected !== was) {
      // Without power there is no state. What comes up is not known, so take anything.
      this.chip.scramble(() => this.random() * 0x100000000 | 0);
      this.out = this.selected ? this.chip.outputs() : 0;
    }
    this.settle();
    if (rose & bit(GPIO.clock) && !this.period) {
      this.projectClocks++;
      if (this.selected) this.tick(1, this.now);
    }
  }

  // Every wire from what drives it: the microcontroller, the chip or the ROM, the
  // header, then the pull resistors.
  settle(when = this.now) {
    const {mcu} = this, {sio} = mcu;
    let drives = 0, value = 0, up = bit(GPIO.reset);          // the reset button's pull-up
    for (let k = 0; k <= 28; k++) {
      const state = mcu.gpio[k].value;                        // GPIOPinState: Low High Input PullUp ...
      if (state <= 1) { drives |= 1 << k; value |= state << k; } else if (state === 3) up |= 1 << k;
    }
    let chip = 0, chipValue = 0;
    if (this.selected) {
      chip = toUo(255) | toUio(this.out >> 16 & 255);
      chipValue = toUo(this.broken(this.out & 255, 8)) | toUio(this.out >> 8 & 255);
    } else if (value >> GPIO.muxEnable & 1 && this.position === 0) {
      chip = toUo(255);
      chipValue = toUo(ROM[uiOf(this.levels)]);
    }
    if (drives & chip & (value ^ chipValue)) this.contention++;
    const {outside} = this;
    let levels = up;
    levels = levels & ~outside.mask | outside.value & outside.mask;
    levels = levels & ~chip | chipValue & chip;
    levels = levels & ~drives | value;
    levels = levels & ~this.stuckMask | this.stuckValue;
    const changed = levels ^ this.levels;
    if (!changed) return;
    this.levels = levels;
    for (let k = 0; k <= 28; k++) if (changed >> k & 1) mcu.gpio[k].setInputValue(!!(levels >> k & 1));
    this.moved?.(when, levels, this);
    if (this.device) {                           // something on the header may pull a wire low
      const {mask, value} = this.device, low = this.device.watch(levels, when);
      if (mask && (value & ~low) !== outside.value) { this.outside = {mask, value: value & ~low}; this.settle(when); }
    }
    if (changed & toUi(255) && chip && !this.selected) this.settle(when);        // the ROM's answer
  }

  // A pin that nobody can move from now on, or one that works again (level null).
  // 'uo2' is the pin of the board. All projects of a shuttle share it, and the board reads the
  // shuttle's name there. 'project.uo2' is the wire between the pin and this project alone.
  stick(name, level) {
    this.sync();
    if (name.startsWith('project.')) {
      const port = {ui: 0, uo: 8}[name.slice(8, -1)], pin = 1 << port + +name.slice(-1);
      this.projectMask = level === null ? this.projectMask & ~pin : this.projectMask | pin;
      this.projectValue = level ? this.projectValue | pin : this.projectValue & ~pin;
      this.settle();
      return;
    }
    const pin = bit(GPIO[name.slice(0, -1)][+name.slice(-1)]);
    this.stuckMask = level === null ? this.stuckMask & ~pin : this.stuckMask | pin;
    this.stuckValue = level ? this.stuckValue | pin : this.stuckValue & ~pin;
    this.settle();
  }

  // Something on the header drives these GPIO bits.
  drive(mask, value) { this.sync(); this.outside = {mask, value}; this.settle(); }
  // A device of header.mjs on the header, or null for nothing.
  attach(device) { this.device = device; this.drive(device?.mask || 0, device?.value || 0); }

  // ---------------------------------------------------------------- running
  // Runs for a time in ns. Returns the time reached.
  run(nanos) {
    const {mcu, clock} = this, {core} = mcu, end = clock.nanos + nanos;
    while (clock.nanos < end) {
      this.feed();
      for (let k = 0; k < 1000 && clock.nanosCounter < end; k++) {
        if (core.waiting) {
          const next = clock.nanosToNextAlarm;
          clock.tick(next > 0 ? Math.min(next, end - clock.nanos) : 1000);
          continue;
        }
        // Plain instructions up to the next alarm, then one of any kind.
        const alarm = clock.nextAlarm, until = alarm ? Math.min(alarm.nanos, end) : end;
        const cycles = this.burst((until - clock.nanosCounter) / this.cycle);
        if (cycles) clock.tick(cycles * this.cycle);
        else clock.tick(core.executeInstruction() * this.cycle);
      }
    }
    this.sync();
    return clock.nanos;
  }

  // Bytes for the USB serial port. The buffer of the port is small.
  type(bytes) { for (const b of typeof bytes === 'string' ? new TextEncoder().encode(bytes) : bytes) this.unsent.push(b); }
  feed() {
    if (!this.connected || !this.unsent.length) return;
    const room = Math.min(256 - this.usb.txFIFO.itemCount, this.unsent.length);
    for (let k = 0; k < room; k++) this.usb.sendSerialByte(this.unsent[k]);
    if (room > 0) this.unsent.splice(0, room);
  }
}
