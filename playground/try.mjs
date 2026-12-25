// Runs a visitor's program on the compiled chip, through its pins only. The
// host SPI loads it, engine 0 runs it, and its eight pins are the pads uio[7:0].
// Shared by the browser worker and Node.
import {Bench} from './host.mjs';
import {HZ} from './job.mjs';

const ENGINE = 0x1000, CONTROL = ENGINE + 8, DEBUG = ENGINE + 0x10;
const TX_FIFO = ENGINE + 0x20, RX_FIFO = ENGINE + 0x21, FIFO_STATUS = ENGINE + 0x22;
const XBAR = 0x1100, ROUTES_OUT = [XBAR, XBAR + 5];
const LAST_BIT = 24;                 // clocks from the last SCK rise of a frame to its end
const QUIET = 4000, MAX_EDGES = 400_000;
const OP = {jmp: 1, wait: 4, out: 6, in: 7, pull: 9, push: 10, ld: 13, st: 14};
export const STATES = ['stopped', 'running', 'halted', 'illegal', 'stack'];

export function runJob(job, progress = () => {}) {
  const {inputs, pull} = job;
  const from = {};
  for (const i of inputs) from[i.pin] = i;
  let start = Infinity;                                   // the clock that is time 0
  let pads = pull ? 255 : 0, fights = 0, fightPins = 0, edges = 0, lastMove = 0;
  const pins = Array.from({length: 8}, () => []), outs = Array.from({length: 6}, () => []);
  const before = new Array(14).fill(-1);

  // The pads: the chip wins, then the visitor's signal, then the pull.
  const signal = (i, t) => {
    const k = Math.floor(Math.max(t, 0) / i.clocks), n = i.bits.length;
    return i.bits[i.repeat ? k % n : Math.min(k, n - 1)];
  };
  const wires = inputs.filter(i => i.wire !== undefined);
  function board(out, clock) {
    const t = clock - start, value = out >> 8 & 255, oe = out >> 16 & 255;
    let levels = 0, driven = 0;
    for (let k = 0; k < 8; k++) {
      const i = from[k];
      let level = pull;
      if (i?.bits) {
        const s = signal(i, t);
        if (s < 2) { level = s; driven |= 1 << k; }
      }
      if (oe >> k & 1) {
        const chip = value >> k & 1;
        if (driven >> k & 1 && chip !== level && t >= 0) { fights++; fightPins |= 1 << k; }
        level = chip;
        driven |= 1 << k;
      }
      levels |= level << k;
    }
    // A wire copies the level of the pin at its other end. Twice, for a chain.
    for (let pass = 0; pass < 2; pass++) {
      for (const {pin, wire} of wires) {
        if (!(driven >> wire & 1)) continue;
        const level = levels >> wire & 1;
        if (oe >> pin & 1) {
          if (!pass && level !== (levels >> pin & 1) && t >= 0) { fights++; fightPins |= 1 << pin; }
        } else {
          levels = levels & ~(1 << pin) | level << pin;
          driven |= 1 << pin;
        }
      }
    }
    pads = levels;
    if (t >= 0) {
      for (let k = 0; k < 14; k++) {
        const now = k > 7 ? out >> (k - 8) & 1
          : (levels >> k & 1) | (oe >> k & 1 ? 2 : driven >> k & 1 ? 4 : 0);
        if (now === before[k]) continue;
        // Bit 0 of an entry is the level. The rest says who drives: 2 the chip, 4 the visitor.
        if (++edges <= MAX_EDGES) (k > 7 ? outs[k - 8] : pins[k]).push([t, now]);
        if (before[k] >= 0 && (now ^ before[k]) & 1) lastMove = t;
        before[k] = now;
      }
    }
    return pads << 8;
  }

  const b = new Bench(progress, board);
  b.uio = pads;
  if (job.record) b.uios = [];
  b.stage = `Loading ${job.words.length.toLocaleString('en-US')} words over the host SPI`;
  b.write(0, job.words);
  b.stage = 'Setting up engine 0';
  // Engine 0's pins on uio[7:0], each with its own output enable, and back.
  b.write(XBAR + 8, [0, 1, 2, 3, 4, 5, 6, 7].map(k => k | k << 8));
  b.write(XBAR + 0x10, [0xCBA98765]);
  b.write(ENGINE, job.config);
  for (const [address, value] of job.writes) b.write(address, [value]);
  const pushes = [], pops = [], rx = [];
  let sent = 0;
  const push = n => {
    const words = job.tx.slice(sent, sent + n);
    if (!words.length) return;
    const begin = b.clock;
    b.write(TX_FIFO, words);
    // A word is in the FIFO after its last bit.
    words.forEach((word, k) => pushes.push({at: begin + 6 + (4 * k + 7) * 96 - 6, word}));
    sent += words.length;
  };
  push(2);
  b.stage = 'Running';
  start = b.clock + 6 + 7 * 96 + 18 - LAST_BIT;
  b.write(CONTROL, [1]);

  const end = start + job.clocks, seen = new Set();
  const finished = inputs.every(i => !i.bits || (!i.repeat && i.bits.length * i.clocks < job.clocks));
  const patternEnd = Math.max(0, ...inputs.filter(i => i.bits && !i.repeat).map(i => i.bits.length * i.clocks));
  let state = 1, stop = 'time', debug;
  const drain = count => {
    if (!count) return;
    const begin = b.clock;
    // A word leaves the FIFO at the SCK rise of its first bit.
    b.read(RX_FIFO, count).forEach((word, k) => {
      pops.push(begin + 6 + (4 * k + 4) * 96 + 6);
      rx.push({at: begin - start, word});
    });
  };
  const waitsForTx = (pc, status) => {
    const word = job.words[pc], op = word === undefined ? 0 : word >>> 27;
    return !!(status & 8) && (op === OP.pull || (op === OP.out && job.autopull && !(status >> 8 & 63)));
  };
  while (b.clock < end) {
    const [fifo] = b.read(FIFO_STATUS, 1);
    drain(fifo >> 2 & 3);
    const room = 2 - (fifo & 3);
    if (sent < job.tx.length && room) { push(room); continue; }
    const [pc] = b.read(DEBUG, 1), [status] = b.read(DEBUG + 5, 1);
    seen.add(pc);
    state = status & 7;
    if (state !== 1) { stop = 'halt'; break; }
    const now = b.clock - start;
    if (sent === job.tx.length && !(fifo & 3) && waitsForTx(pc, status) && finished && now > patternEnd
        && now - lastMove > QUIET) { stop = 'idle'; break; }
  }
  if (stop !== 'time') b.idle(600);                      // lets the pins show the end
  const last = Math.min(b.clock - start, stop === 'time' ? job.clocks : Infinity);
  debug = b.read(DEBUG, 8);
  const [fifo] = b.read(FIFO_STATUS, 1);
  drain(fifo >> 2 & 3);
  const cut = list => list.filter(([t]) => t < last);
  const [pc, x, y, osr, isr, status, , irq] = debug;
  state = status & 7;
  const run = {
    hz: HZ, clocks: last, total: b.clock, stop, state: STATES[state] ?? 'unknown', pc, x, y, osr, isr, status,
    waitsForTx: waitsForTx(pc, status), irq: status >> 27 & 1 ? irq >> 8 & 255 : null,
    pins: pins.map(cut), outs: outs.map(cut), rx, sent, taken: sent - (fifo & 3), pushes, start,
    levels: pads, fights, fightPins, pops,
    clipped: edges > MAX_EDGES, seen: [...seen],
  };
  if (job.record) Object.assign(run, {inputs: b.inputs, uios: b.uios, outputs: b.outputs});
  return run;
}

const plural = (n, word) => `${n.toLocaleString('en-US')} ${word}${n === 1 ? '' : 's'}`;
const list = names => names.length < 2 ? names.join('') : names.slice(0, -1).join(', ') + ' and ' + names.at(-1);
const bitsOf = mask => [0, 1, 2, 3, 4, 5, 6, 7].filter(k => mask >> k & 1);

// What happened, for a person: [{kind: 'good' | 'info' | 'warn', text, line}],
// the most important first. It never leaves an empty screen without a reason.
export function explain(run, job) {
  const notes = [], word = job.words[run.pc], op = word === undefined ? -1 : word >>> 27;
  const line = job.lines[run.pc], here = line === undefined ? `at address ${run.pc}, outside the program` : `at line ${line}`;
  const say = (kind, text, where = line) => notes.push({kind, text, line: where});
  const us = clocks => (clocks / (run.hz / 1e6)).toLocaleString('en-US', {maximumFractionDigits: 1}) + ' µs';
  // A level the chip changed. Becoming an output does not count.
  const moved = k => run.pins[k].slice(run.pins[k].findIndex(([, v]) => v & 2)).some(([, v], i, all) =>
    i && (v ^ all[i - 1][1]) & 1 && (v & 2 || all[i - 1][1] & 2));
  const drives = k => run.pins[k].some(([, v]) => v & 2);
  const moves = bitsOf(255).filter(moved), driving = bitsOf(255).filter(drives);
  const hidden = run.outs.map((e, k) => k).filter(k => run.outs[k].length > 1 && !drives(k));
  const stalled = !!(run.status & 8);

  // How it ended.
  if (run.state === 'illegal') {
    say('warn', op < 0 || run.pc >= job.base + job.size || run.pc < job.base
      ? `The engine ran out of the program and halted ${here}.`
      : `The engine halted ${here}: this word is not an instruction. A .word below the code needs a .wrap above it.`);
  } else if (run.state === 'stack') {
    say('warn', op === 3 ? `The engine halted ${here}: ret without a call before it.`
      : `The engine halted ${here}: calls can be two deep, and this is the third.`);
  } else if (run.state === 'halted') {
    say('good', `The program ended with halt ${here}.`);
  } else if (stalled && run.waitsForTx) {
    say(run.sent && moves.length ? 'good' : 'warn', job.tx.length
      ? `The engine took the ${job.tx.length === 1 ? 'TX word' : `${job.tx.length} TX words`} and waits for more ${here}.`
      : `The engine waits for a TX word ${here}, and there are none. Enter some under TX words.`);
  } else if (stalled && op === OP.wait) {
    const src = word >> 12 & 15, pol = word >> 16 & 1, idx = word & 7, level = run.levels >> idx & 1;
    const what = [`for pin ${idx} to be ${pol}. The pin is ${level}`, `for pin ${idx} to ${pol ? 'rise' : 'fall'}. The pin is ${level}`,
                  'for a pattern on its pins', `for event flag ${idx} to be ${pol}`, `for a status bit of its lane`,
                  'for a number of ticks'][src] ?? 'for an event';
    say(moves.length || run.rx.length || src === 5 ? 'info' : 'warn', `When the time was over, the engine was waiting ${what}, ${here}.`
      + (src < 3 && !job.inputs.length ? ' No input pin has a signal yet. Add one under Input pins.' : ''));
  } else if (stalled && (op === OP.out || op === OP.in)) {
    say('warn', `The engine waits for its lane ${here}. A lane needs registers of its own, under Other registers.`);
  } else {
    const lines = [...new Set(run.seen.concat(run.pc).map(pc => job.lines[pc]).filter(Boolean))].sort((a, b) => a - b);
    if (moves.length || run.rx.length) say('good', `The engine was still running when the ${us(run.clocks)} were over, ${here}.`);
    else {
      say('warn', `The engine ran for all of the ${us(run.clocks)}, but changed no level on a pin. `
        + (lines.length > 1 ? `It was seen between line ${lines[0]} and line ${lines.at(-1)}.` : `It was seen only at line ${lines[0] ?? '?'}.`)
        + ' This is an endless loop, or a wait that is longer than the run.');
    }
  }
  // Why the pins are quiet.
  if (!moves.length) {
    if (hidden.length) {
      say('warn', `The program sets pin ${list(hidden)}, but never turns ${hidden.length > 1 ? 'them' : 'it'} into an output. Add `
        + `set pindirs, ${hidden.reduce((m, k) => m | 1 << k, 0)}, ${hidden.reduce((m, k) => m | 1 << k, 0)} at the top. `
        + 'Below are the uo_out pins, which are always outputs.', null);
    } else if (!driving.length && !run.rx.length) say('warn', 'No pin became an output. A program does that with set pindirs, mask, value.', null);
    else if (driving.length) say(run.rx.length ? 'info' : 'warn', `Pin ${list(driving)} ${driving.length > 1 ? 'are outputs' : 'is an output'}, but the level on ${driving.length > 1 ? 'them' : 'it'} never changed.`, null);
  }
  if (run.taken < job.tx.length) {
    say(run.taken ? 'info' : 'warn', `The program took ${run.taken || 'none'} of the ${plural(job.tx.length, 'TX word')}`
      + (run.stop !== 'time' ? '.' : run.taken ? ' in this time. Give it a longer run time.'
        : ' in this time. Does it have a pull, and is the run time long enough?'), null);
  }
  if (run.fights) {
    say('warn', `The chip and your signal drove pin ${list(bitsOf(run.fightPins))} against each other for ${plural(run.fights, 'clock')}. On a board that is a short circuit. Use z to release a pin.`, null);
  }
  if (run.status >> 26 & 1) say('warn', 'The RX FIFO was full and a push noblock dropped its word.', null);
  if (run.irq !== null) say('info', `The program raised the host interrupt with code ${run.irq}.`, null);
  if (run.clipped) say('warn', 'There were too many edges to show. The waveform ends early.', null);
  return notes;
}
