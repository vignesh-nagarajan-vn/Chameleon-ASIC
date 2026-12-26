// The compiler of tools/chameleon/protogen/compiler.py in JavaScript, and a run on
// the chip of the page: a data sheet becomes a sender for engine 0 and a receiver
// for engine 1. compiler.py explains how the programs work. test_invent.py checks
// that both compilers write the same words.
import {assemble, configWords} from './asm.mjs';
import * as sheets from './sheet.mjs';

export const TICK = 4, CLOCK = 60e6, LANE_ROOM = 30;
export class DoesNotFit extends Error {}
const lowFirst = chips => parseInt([...chips].reverse().join('') || '0', 2);
const reverse = (v, w) => lowFirst(v.toString(2).padStart(w, '0'));
const {flip} = sheets;
const hex = v => '0x' + v.toString(16).toUpperCase();

export class Code {
  constructor() { this.lines = []; this.data = []; this.count = 0; this.events = null; }
  e(...lines) {
    for (const line of lines) {
      this.lines.push('    ' + line);
      this.spend(/^(ld|st) /.test(line) ? 2 : 1);
    }
  }
  spend(ticks) {
    if (!this.events) return;
    const last = this.events.at(-1);
    if (last?.[0] === 'work') last[1] += ticks;
    else this.events.push(['work', ticks]);
  }
  read(chips) { this.lines.push(`    in lane, ${chips}`); this.events?.push(['in', chips]); }
  fresh() { return 'l' + ++this.count; }
  label(name = this.fresh()) { this.lines.push(name + ':'); return name; }
  words(name, values) { this.data.push([name, [...values]]); }
  assemble() {
    const size = this.lines.filter(l => l.startsWith(' ')).length, places = {}, words = [];
    for (const [name, values] of this.data) { places[name] = size + words.length; words.push(...values); }
    if (size + words.length > 1024) throw new DoesNotFit(`memory: ${size + words.length} words`);
    const text = this.lines.join('\n').replace(/\{(\w+)\}/g, (_, name) => places[name]);
    return {program: assemble('.program protocol\n' + text + '\n')[0], places, words, size};
  }
}

export class Compiler {
  constructor(sheet, inline = false, step = 1) {
    const s = this.s = structuredClone(sheet);
    Object.assign(this, {inline, step, c: new Code(), start: sheets.startState(s), idleChips: sheets.MAX_RUN + 2,
                         before: Math.max(0, s.mark - s.head.length)});
    const line = s.head[0] + String(s.idle).repeat(20) + s.head;
    this.after = s.stuff && line.indexOf(sheets.markOf(s)) !== line.length - s.mark ? 'rx_drop' : 'rx_frame';
    this.inverted = !s.idle;
    if (this.inverted) {
      s.head = flip(s.head);
      for (const symbol of s.code.table.flat()) symbol[0] = flip(symbol[0]);
    }
    this.k = s.code.bits;
    this.table = s.code.table;
    const lengths = new Set(this.table.flat().map(([c]) => c.length));
    this.native = sheets.oneChip(s.code);
    this.fixed = lengths.size === 1;
    this.n = Math.max(...lengths);
    this.tree = !this.fixed || this.n > 6;
    this.payload = sheets.payloadOf(s);
    this.most = this.payload.max;
    this.users = s.fields.filter(f => f.type === 'user').length;
    this.check = s.fields.find(f => sheets.CHECKS.includes(f.type));
    this.ldiv = Math.round(CLOCK / s.chip_rate * 256);
    this.chipTicks = this.ldiv / 256 / TICK;
    this.negate = false;
    this.codec = 0;
    if (this.native) {
      const nrzi = this.table.length === 2, high = Number(nrzi && !this.inverted);
      this.negate = this.table[high].findIndex(([c]) => c === '1') === 0;
      this.codec = Number(nrzi);
    }
  }

  // ------------------------------------------------------------ shared parts
  covered(i, f) {
    const c = this.check;
    return c && f !== c && c.start <= i && i < this.s.fields.indexOf(c) ? c.type : null;
  }
  get wide() { return this.check?.type === 'crc' && this.check.bits > 16; }
  constants() {
    const c = this.check, size = this.wide ? 32 : 16;
    return ['poly', 'init', 'xorout'].map(name => c[name] * 2 ** (size - c.bits));
  }
  crcStep() {
    if (this.check?.type !== 'crc') return;
    const c = this.c, poly = this.constants()[0];
    for (let left = 16; left; left--) {
      c.label('crc_' + left);
      if (!this.wide) {
        const skip = c.fresh();
        c.e('shl y, 1', 'jmp !c, ' + skip, `xor y, ${hex(poly)}`);
        c.label(skip);
        continue;
      }
      const one = c.fresh(), two = c.fresh(), end = c.fresh();
      c.e('shl y, 1', 'jmp c, ' + one, 'shl x, 1', 'jmp !c, ' + end, 'or y, 1', 'jmp ' + end);
      c.label(one);
      c.e('shl x, 1', 'jmp !c, ' + two, 'or y, 1');
      c.label(two);
      c.e(`xor y, ${hex(poly >>> 16)}`, `xor x, ${hex(poly % 65536)}`);
      c.label(end);
    }
    c.e('ret');
  }
  feed(width, name) {
    const c = this.c;
    if (this.wide) {
      c.e(`ld y, [{${name}H}]`, 'xor y, x', `ld x, [{${name}L}]`, 'call crc_' + width, `st y, [{${name}H}]`, `st x, [{${name}L}]`);
      c.spend(7 * width + 1);
    } else {
      c.e(`ld y, [{${name}}]`, 'xor y, x', 'call crc_' + width, `st y, [{${name}}]`);
      c.spend(3 * width + 1);
    }
  }
  parityStep() {
    if (!this.s.wrap?.parity) return;
    this.c.label('parity');
    this.c.e('mov y, x', 'shr y, 8', 'xor y, x', 'mov x, y', 'shr y, 4', 'xor y, x', 'mov x, y',
             'shr y, 2', 'xor y, x', 'mov x, y', 'shr y, 1', 'xor y, x', 'ret');
  }
  resetCheck(d) {
    const c = this.c, k = this.check;
    if (!k) return;
    if (k.type !== 'crc') return c.e(`set x, ${k.init}`, `st x, [{${d}SUM}]`);
    const init = this.constants()[1];
    if (this.wide) c.e(`set x, ${hex(init >>> 16)}`, `st x, [{${d}CRCH}]`, `set x, ${hex(init % 65536)}`, `st x, [{${d}CRCL}]`);
    else c.e(`set x, ${hex(init)}`, `st x, [{${d}CRC}]`);
  }
  total(kind, d) { this.c.e(`ld y, [{${d}SUM}]`, `${kind === 'sum' ? 'add' : 'xor'} y, x`, `st y, [{${d}SUM}]`); }
  finishCheck(d) {
    const c = this.c, k = this.check, w = k.bits, lsb = k.order === 'lsb', right = w < 16 ? [`shr x, ${16 - w}`] : [];
    if (k.type !== 'crc') {
      c.e(`ld x, [{${d}SUM}]`, `xor x, ${hex(k.xorout)}`);
      if (lsb) c.e('mov x, ::x', ...right);
      else if (w < 16) c.e(`and x, ${hex(2 ** w - 1)}`);
      return;
    }
    const out = this.constants()[2];
    if (!this.wide) return c.e(`ld x, [{${d}CRC}]`, `xor x, ${hex(out)}`, ...(lsb ? ['mov x, ::x'] : right));
    c.e(`ld y, [{${d}CRCH}]`, `ld x, [{${d}CRCL}]`, `xor y, ${hex(out >>> 16)}`, `xor x, ${hex(out % 65536)}`, 'in y, 16', 'in x, 16');
    const sender = d === 'T';
    c.e(lsb !== sender ? 'mov osr, ::isr' : 'mov osr, isr');
    if (lsb && w < 32) c.e(`out null, ${32 - w}`);
    sheets.split(w, this.k).forEach((part, i) => {
      c.e(`out x, ${part}`);
      if (sender) c.e('mov x, ::x', ...(part < 16 ? [`shr x, ${16 - part}`] : []));
      c.e(`st x, [{${d}EXP${i}}]`);
    });
  }

  // ------------------------------------------------------------ the sender
  chipsOf(b) {
    if (this.native) return [b];
    const all = [], most = Math.floor(32 / this.n);
    for (let left = b / this.k; left > 0; left -= most) all.push(this.n * Math.min(most, left));
    return all;
  }
  encoder(b) {
    const {c, k, n} = this, keep = () => c.e('ld x, [{TPTR}]', 'st osr, [x++]', 'st x, [{TPTR}]');
    c.label('enc_' + b);
    if (this.native) {
      if (this.negate) c.e('mov isr, ~isr');
      c.e('mov osr, ::isr', `out null, ${32 - b}`);
      keep();
    } else if (!this.fixed) {
      c.e('mov x, isr', ...(b < 16 ? [`shl x, ${16 - b}`] : []), 'mov osr, x');
      keep();
    } else {
      const parts = this.chipsOf(b);
      if (parts.length > 1) c.e('st isr, [{TUNIT}]');
      let left = b;
      for (const chips of parts) {
        const bits = chips / n * k;
        left -= bits;
        if (parts.length > 1) {
          if (left) c.e('ld x, [{TUNIT}]', `shr x, ${left}`, 'mov isr, null', `in x, ${bits}`);
          else c.e('ld isr, [{TUNIT}]');
        }
        c.e('mov osr, ::isr', `out null, ${32 - bits}`, 'mov isr, null', 'ld y, [{TSTATE}]');
        const loop = c.label();
        c.e(`out x, ${k}`, 'add x, y', 'ld xy, [x + {ENC}]', `in x, ${n}`, 'jmp !osre, ' + loop, 'st y, [{TSTATE}]', 'mov osr, ::isr');
        if (chips < 32) c.e(`out null, ${32 - chips}`);
        keep();
      }
    }
    c.e('ret');
  }
  txUnit(i, f, w, ready = false) {
    const c = this.c, wrap = this.s.wrap, kind = ready ? null : this.covered(i, f), shift = 16 - w;
    if (!ready) {
      if (kind === 'sum' || kind === 'xor') this.total(kind, 'T');
      if (f.order === 'lsb') c.e('mov x, ::x');
      else if (shift) c.e(`shl x, ${shift}`);
      if (kind === 'crc') { c.e('st x, [{TKEEP}]'); this.feed(w, 'TCRC'); c.e('ld x, [{TKEEP}]'); }
      if (shift) c.e(`shr x, ${shift}`);
      if (f.type === 'payload' && this.s.whiten) c.e('ld y, [{TWP}]', 'ld y, [y + 0]', 'xor x, y', 'ld y, [{TWP}]', 'add y, 1', 'st y, [{TWP}]');
    }
    c.e('mov isr, null');
    const fixed = bits => { if (bits) c.e(`set y, ${parseInt(bits, 2)}`, `in y, ${bits.length}`); };
    if (wrap) fixed(wrap.before);
    c.e(`in x, ${w}`);
    if (wrap?.parity) c.e('call parity', ...(wrap.parity === 'odd' ? ['xor y, 1'] : []), 'in y, 1');
    if (wrap) fixed(wrap.after);
    c.e('call enc_' + sheets.unitBits(this.s, w));
  }
  feedLane(chips) { for (let i = 0; i < chips; i += 16) this.c.e(`out lane, ${Math.min(16, chips - i)}`); }
  checkWords(d) {
    return !this.check ? [] : this.check.type !== 'crc' ? [d + 'SUM'] : this.wide ? [d + 'CRCH', d + 'CRCL'] : [d + 'CRC'];
  }
  sender() {
    const {c, s} = this, mode = 1 | this.codec << 5 | this.inverted << 11, all = sheets.units(s);
    c.label('tx');
    c.e('lane sel 0', `lane mode ${mode & ~1}`, `lane mode ${mode}`);
    c.label('tx_next');
    c.e('pull block', 'mov x, osr', 'st x, [{TN}]', 'st x, [{TCNT}]', 'set x, {TXIN}', 'st x, [{TSRC}]', 'set x, {ENTRIES}', 'st x, [{TPTR}]');
    if (!this.native && this.fixed) c.e(`set x, ${this.start << this.k}`, 'st x, [{TSTATE}]');
    if (s.whiten) c.e('set x, {WHITE}', 'st x, [{TWP}]');
    this.resetCheck('T');
    s.fields.forEach((f, i) => {
      if (f.type === 'const') { c.e(`set x, ${f.value}`); this.txUnit(i, f, f.bits); }
      else if (f.type === 'length') { c.e('ld x, [{TN}]', `add x, ${f.add}`); this.txUnit(i, f, f.bits); }
      else if (f.type === 'user' || f.type === 'payload') {
        const loop = c.label();
        c.e('ld y, [{TSRC}]', 'ld x, [y++]', 'st y, [{TSRC}]');
        this.txUnit(i, f, f.bits);
        if (f.type === 'payload') c.e('ld x, [{TCNT}]', 'sub x, 1', 'st x, [{TCNT}]', 'jmp !z, ' + loop);
      } else {
        this.finishCheck('T');
        sheets.split(f.bits, this.k).forEach((size, part) => {
          if (this.wide) c.e(`ld x, [{TEXP${part}}]`);
          this.txUnit(i, f, size, true);
        });
      }
    });
    let head = s.head;
    if (this.codec) head = [...head].map((b, i) => Number((i ? head[i - 1] : '1') === b)).join('');
    for (let i = 0; i < head.length; i += 32) {
      const part = head.slice(i, i + 32);
      c.words('HEAD' + i, [lowFirst(part)]);
      c.e(`ld osr, [{HEAD${i}}]`);
      if (s.stuff && i + 32 >= head.length) { this.feedLane(part.length - 1); c.e(`lane mode ${mode | 16}`, 'out lane, 1'); }
      else this.feedLane(part.length);
    }
    c.e('set x, {ENTRIES}');
    if (!this.fixed) c.e('st x, [{TPTR}]', 'ld x, [{TN}]', 'st x, [{TCNT}]');
    for (const [f, w] of all) {
      const many = f.type === 'payload';
      if (many && this.fixed) c.e('ld y, [{TN}]', 'sub y, 1');
      const loop = many && c.label();
      if (this.fixed) {
        for (const chips of this.chipsOf(sheets.unitBits(s, w))) { c.e('ld osr, [x++]'); this.feedLane(chips); }
        if (many) c.e('jmp y--, ' + loop);
      } else {
        c.e('ld y, [{TPTR}]', 'ld x, [y++]', 'st y, [{TPTR}]', `set y, ${sheets.unitBits(s, w) - 1}`, 'call pulses');
        if (many) c.e('ld y, [{TCNT}]', 'sub y, 1', 'st y, [{TCNT}]', 'jmp !z, ' + loop);
      }
    }
    const ticks = Math.floor(s.gap * this.chipTicks) + 3, turns = Math.floor(ticks / 60000) + 1;
    c.e('wait 1 lane 0', `lane mode ${mode}`, `set y, ${turns - 1}`, `set x, ${Math.ceil(ticks / turns)}`);
    const rest = c.label();
    c.e('wait ticks', 'jmp y--, ' + rest, 'push noblock', 'jmp tx_next');
    for (const b of [...new Set(all.map(([, w]) => sheets.unitBits(s, w)))].sort((a, b) => a - b)) this.encoder(b);
    if (!this.fixed) {
      c.label('pulses');
      const one = c.fresh();
      c.e('shl x, 1', 'jmp c, ' + one);
      for (const v of [0, 1]) {
        const [chips] = this.table[0][v];
        if (v) c.label(one);
        c.words('PULSE' + v, [lowFirst(chips)]);
        c.e(`ld osr, [{PULSE${v}}]`, `out lane, ${chips.length}`, 'jmp y--, pulses', 'ret');
      }
    }
    for (const [, w] of all) {                  // the lane must not run empty inside a frame
      const b = sheets.unitBits(s, w), shortest = Math.min(...this.table[0].map(([x]) => x.length));
      for (const [need, chips] of this.fixed ? this.chipsOf(b).map(x => [5, x]) : [[6 * b + 17, b * shortest]]) {
        if (need > chips * this.chipTicks * .98) throw new DoesNotFit(`speed: the sender needs ${need} ticks for ${chips} chips of ${this.chipTicks.toFixed(2)}`);
      }
    }
    for (const name of ['TN', 'TCNT', 'TSRC', 'TPTR', 'TSTATE', 'TWP', 'TKEEP', 'TUNIT', 'TEXP0', 'TEXP1', ...this.checkWords('T')]) c.words(name, [0]);
    c.words('TXIN', new Array(this.users + this.most).fill(0));
    let count = 0;
    for (const [f, w] of all) count += (this.fixed ? this.chipsOf(sheets.unitBits(s, w)).length : 1) * (f.type === 'payload' ? this.most : 1);
    c.words('ENTRIES', new Array(count).fill(0));
    if (!this.native && this.fixed) {
      c.words('ENC', this.table.flatMap(row => row.map((_, v) => {
        const [chips, after] = row[reverse(v, this.k)];
        return (parseInt(chips, 2) | after << this.k + 16) >>> 0;
      })));
    }
  }

  // ------------------------------------------------------------ the receiver
  symbol(step = 1) {
    const c = this.c;
    if (!this.tree) {
      c.e('mov osr, isr', 'mov isr, y');
      c.read(this.n * step);
      return c.e('mov x, isr', `ld xy, [x + {DEC${step}}]`, 'mov isr, osr', `in x, ${this.k * step}`);
    }
    c.e('mov osr, isr');
    const events = c.events;
    c.events = null;
    const loop = c.label();
    c.e('mov isr, y');
    c.read(1);
    c.e('mov x, isr', 'ld xy, [x + {DEC1}]', 'jmp !x, ' + loop);
    c.events = events;
    if (events) for (let i = 0; i < this.table[0][this.path][0].length; i++) events.push(['work', 1], ['in', 1], ['work', 4]);
    c.e('mov isr, osr', 'in x, 1');
  }
  steps(b) {
    const symbols = b / this.k, rest = symbols % this.step;
    return [...new Array(Math.floor(symbols / this.step)).fill(this.step), ...(rest ? [rest] : [])];
  }
  rxBits(b) {
    const c = this.c;
    if (this.native) {
      c.read(b);
      if (this.negate) c.e('mov isr, ~isr');
      return c.e('mov osr, ::isr');
    }
    for (const step of this.steps(b)) {
      if (this.inline) { this.symbol(step); continue; }
      c.e('call symbol');
      const lines = c.lines;
      c.lines = [];
      this.symbol(step);
      c.lines = lines;
      c.spend(1);
    }
    c.e(`in null, ${32 - b}`, 'mov osr, isr');
  }
  expect(value, bits) { this.c.e(`out x, ${bits}`, `cmp x, ${value}`, 'jmp !z, rx_drop'); }
  rxUnit(i, f, w, part) {
    const {c, s} = this, {wrap} = s, t = f.type, kind = this.covered(i, f), whitened = t === 'payload' && s.whiten;
    const right = w < 16 ? [`shr x, ${16 - w}`] : [], check = sheets.CHECKS.includes(t);
    this.rxBits(sheets.unitBits(s, w));
    const busy = kind || whitened || t === 'user' || t === 'payload' || check || wrap?.parity;
    if (busy && this.stateful) c.e('st y, [{RSTATE}]');
    if (wrap?.before) this.expect(parseInt(wrap.before, 2), wrap.before.length);
    c.e(`out x, ${w}`);
    if (wrap && (wrap.parity || wrap.after)) {
      c.e('mov isr, x');
      if (wrap.parity) {
        c.e('call parity');
        c.spend(13);
        c.e('out x, 1', 'xor y, x', 'and y, 1', `cmp y, ${Number(wrap.parity === 'odd')}`, 'jmp !z, rx_drop');
      }
      if (wrap.after) this.expect(parseInt(wrap.after, 2), wrap.after.length);
      c.e('mov x, isr');
    }
    if (check) c.e(`ld y, [{REXP${part}}]`, 'cmp x, y', 'jmp !z, rx_drop');
    else {
      if (whitened) c.e('ld y, [{RWP}]', 'ld y, [y + 0]', 'xor x, y', 'ld y, [{RWP}]', 'add y, 1', 'st y, [{RWP}]');
      if (kind === 'crc') {
        c.e('mov osr, x', ...(w < 16 ? [`shl x, ${16 - w}`] : []));
        this.feed(w, 'RCRC');
        c.e('mov x, osr');
      }
      if (f.order === 'lsb' && w > 1) c.e('mov x, ::x', ...right);
      if (kind === 'sum' || kind === 'xor') this.total(kind, 'R');
      if (t === 'const') c.e(`cmp x, ${f.value}`, 'jmp !z, rx_drop');
      else if (t === 'length') {
        if (f.add) c.e(`sub x, ${f.add}`);
        c.e('jmp !x, rx_drop', `cmp x, ${this.most + 1}`, 'jmp c, rx_drop', 'st x, [{RCNT}]');
      } else c.e('mov osr, x', 'ld y, [{RPTR}]', 'st osr, [y++]', 'st y, [{RPTR}]');
    }
    if (busy && !this.native) c.e(this.stateful ? 'ld y, [{RSTATE}]' : 'set y, 0');
  }
  decodeTable(step) {
    const word = (v, state) => (v | state << 16) >>> 0;
    if (!this.tree) {
      let last = this.table.length, rows = this.table.map((_, s) => [['', 0, s]]);
      for (let i = 0; i < step; i++) {
        rows = rows.map(row => row.flatMap(([a, v, s]) => this.table[s].map(([chips, after], w) => [a + chips, v << this.k | w, after])));
      }
      const words = Array.from({length: last + 1}, () => new Array(1 << this.n * step).fill(word(0, last)));
      rows.forEach((row, s) => { for (const [chips, v, after] of row) words[s][lowFirst(chips)] = word(v, after); });
      if (this.table[0].length === 1 << this.n) { last = null; words.pop(); }
      return [last, words.flat()];
    }
    const nodes = new Set(['']), ends = {};
    this.table[0].forEach(([chips], v) => { ends[chips] = v; for (let i = 0; i < chips.length; i++) nodes.add(chips.slice(0, i)); });
    const all = [...nodes].sort((a, b) => a.length - b.length || (a < b ? -1 : 1)), last = all.length;
    const words = all.flatMap(node => ['0', '1'].map(chip => {
      const path = node + chip;
      return path in ends ? 2 | ends[path] : nodes.has(path) ? word(0, all.indexOf(path)) : word(2, last);
    }));
    return [last, [...words, word(2, last), word(2, last)]];
  }
  receiver() {
    const {c, s} = this;
    let last = null;
    this.stateful = false;
    if (!this.native) {
      const steps = new Set(sheets.units(s).flatMap(([, w]) => this.steps(sheets.unitBits(s, w))));
      for (const step of [...steps].sort()) {
        let words;
        [last, words] = this.decodeTable(step);
        c.words('DEC' + step, words);
      }
      this.stateful = this.table.length > 1 || last !== null;
    }
    c.label('rx');
    c.e('lane sel 1', `lane mode ${2 | !!s.stuff << 4 | this.codec << 5 | 1 << 8 | this.inverted << 10}`, 'jmp rx_frame');
    c.label('rx_drop');
    c.e('wait 1 lane 5');
    c.label('rx_frame');
    c.e('lane rx arm', 'ld x, [{RCUR}]', 'st x, [{RPTR}]');
    if (s.whiten) c.e('set x, {WHITE}', 'st x, [{RWP}]');
    this.resetCheck('R');
    if (this.payload.fixed) c.e(`set x, ${this.most}`, 'st x, [{RCNT}]');
    if (!this.native) c.e(`set y, ${this.start}`);
    c.e('wait 1 lane 3');
    const path = [[], [], []], again = () => { if (!this.native) c.e(this.stateful ? 'ld y, [{RSTATE}]' : 'set y, 0'); };
    s.fields.forEach((f, i) => {
      const many = f.type === 'payload';
      c.events = path[many ? 1 : path[1].length ? 2 : 0];
      const loop = many && c.label();
      if (sheets.CHECKS.includes(f.type)) {
        if (this.stateful) c.e('st y, [{RSTATE}]');
        this.finishCheck('R');
        if (!this.wide) c.e('st x, [{REXP0}]');
        again();
        sheets.split(f.bits, this.k).forEach((size, part) => this.rxUnit(i, f, size, part));
      } else this.rxUnit(i, f, f.bits);
      if (many) c.e('ld x, [{RCNT}]', 'sub x, 1', 'st x, [{RCNT}]', 'jmp !z, ' + loop);
    });
    c.events = path[2];
    if (last !== null) c.e(`cmp y, ${last}`, 'jmp z, rx_drop');
    c.e('ld x, [{RCUR}]', 'ld y, [{RPTR}]', 'in y, 16', 'in x, 16', 'push noblock',
        'ld y, [{RALT}]', 'st x, [{RALT}]', 'st y, [{RCUR}]', 'jmp ' + this.after);
    c.events = null;
    if (!this.native && !this.inline) { c.label('symbol'); this.symbol(); c.e('ret'); }
    for (const name of ['RPTR', 'RCNT', 'RSTATE', 'RWP', 'REXP0', 'REXP1', ...this.checkWords('R')]) c.words(name, [0]);
    return path;
  }
  budget([before, loop, after]) {
    const chip = this.chipTicks, {gap} = this.s;
    for (const n of new Set(this.payload.fixed ? [this.most] : [1, 2, this.most].filter(n => n <= this.most))) {
      let time = 2, taken = 0;
      for (const [what, much] of [...before, ...new Array(n).fill(loop).flat(), ...after]) {
        if (what === 'work') { time += much; continue; }
        const waiting = time / chip * 1.006 - taken;
        if (waiting > LANE_ROOM) throw new DoesNotFit(`speed: ${Math.floor(waiting)} chips would wait in the lane of the receiver`);
        taken += much;
        time = Math.max(time, taken * chip + 2) + 1;
      }
      if (time + 12 > (taken + gap - 2 - this.before) * chip * .994) throw new DoesNotFit('speed: the receiver is not ready for the next frame');
    }
    if ((this.idleChips + 2 + this.before) * chip + 4 > gap * chip * .994) throw new DoesNotFit('gap: too short to find the end of a bad frame');
  }

  // ------------------------------------------------------------ all of it
  build() {
    const {s, c} = this, paths = [];
    this.path = 0;
    this.sender();
    const lines = [...c.lines], data = [...c.data];
    for (this.path of this.tree ? [0, 1] : [0]) {
      c.lines = [...lines];
      c.data = [...data];
      paths.push(this.receiver());
    }
    this.crcStep();
    this.parityStep();
    if (s.whiten) {
      const w = this.payload.bits, bits = sheets.white(s.whiten, w * this.most);
      c.words('WHITE', Array.from({length: this.most}, (_, i) => parseInt(bits.slice(i * w, i * w + w), 2)));
    }
    const room = new Array(this.users + this.most).fill(0);
    c.words('RXA', room);
    c.words('RXB', room);
    c.words('RCUR', [0]);
    c.words('RALT', [0]);
    paths.forEach(path => this.budget(path));
    const {program, places, words, size} = c.assemble();
    words[places.RCUR - size] = places.RXA;
    words[places.RALT - size] = places.RXB;
    const b = {words: [...program.words, ...words], code: size, text: c.lines.join('\n'), txin: places.TXIN, users: this.users, step: this.step, inline: this.inline};
    b.writes = this.writes(b, program.labels);
    return b;
  }
  writes(b, labels) {
    const {s} = this;
    let kind = s.stuff ? {both: 2, ones: 0, zeros: 1}[s.stuff.kind] : 0;
    if (s.stuff && kind < 2 && this.negate) kind ^= 1;
    const ctrl = (s.stuff ? s.stuff.n : 0) << 8 | kind << 12 | this.idleChips << 16;
    let head = '1'.repeat(17) + s.head;
    if (this.codec) head = [...head].slice(1).map((c, i) => Number(c === head[i])).join('');
    const mask = 2 ** s.mark - 1, out = [[0, b.words], [0x1100, [32]], [0x1114, [0xF0FF]]];
    for (const lane of [0x1200, 0x1280]) out.push([lane, [this.ldiv]], [lane + 5, [ctrl]]);
    out.push([0x1286, [mask * 65536 + parseInt(head.slice(-s.mark), 2)]]);
    for (const [base, label] of [[0x1000, 'tx'], [0x1040, 'rx']]) {
      out.push([base, configWords({base: labels[label], wrapBottom: 0, wrapTop: 0x3FF, sideCount: 0},
        {div: 256, outRight: label === 'tx', inRight: false, autopull: false, autopush: false, pullBits: 32, pushBits: 32, sideBase: 0, outBase: 0, inBase: 0})]);
    }
    out.push([0x1048, [1]], [0x1008, [1]]);
    return out;
  }
}

export function build(sheet) {
  const c = new Compiler(sheet);
  let why;
  const attempt = make => {
    try { return make(); } catch (e) {
      if (!(e instanceof DoesNotFit)) throw e;
      if (!why || e.message.startsWith('speed')) why = e;
    }
  };
  let b = attempt(() => c.build());
  if (b || c.native) return b ?? (() => { throw why; })();
  for (let n = 1; n < 9 && !b; n++) if (n === 1 || !c.tree && n * c.n <= 8) b = attempt(() => new Compiler(sheet, true, n).build());
  if (!b) throw why;
  return b;
}

// Two frames through the chip: its sender drives uo[0], and that wire is also what its
// receiver hears. Bench is the one of host.mjs, given here so that Node can compile
// without the chip. Returns the edges of the wire and what the receiver reported.
export function run(Bench, sheet, b, frames, progress) {
  const edges = [];
  let level = null, clock = 0;
  const bench = new Bench(progress, out => {
    if ((out & 1) !== level) edges.push([clock, level = out & 1]);
    clock++;
    return out & 1;
  });
  bench.stage = 'Loading the program';
  bench.pins = sheet.idle;
  bench.hold(128, 20);
  for (const [address, words] of b.writes) bench.write(address, words);
  bench.idle(200);
  edges.splice(0, edges.length, [clock, level]);        // the line rests: from here on it counts
  const chip = CLOCK / sheet.chip_rate, got = [];
  bench.stage = 'Speaking';
  const fetch = () => {
    while (bench.read(0x1062, 1)[0] >> 2 & 3) {
      const [word] = bench.read(0x1061, 1), from = word & 0xFFFF;
      got.push(bench.read(from, (word >>> 16) - from));
    }
  };
  for (const words of frames) {
    bench.write(b.txin, words);
    bench.write(0x1020, [words.length - b.users]);
    const limit = bench.clock + (sheets.send(sheet, words).chips.length + 2 * sheet.gap) * chip + 60000;
    while (!(bench.read(0x1022, 1)[0] >> 2 & 3) && bench.clock < limit) bench.idle(Math.ceil(chip));
    bench.read(0x1021, 1);
    fetch();
  }
  return {edges, got, clock, chip};
}

// The chips on a wire from its edges, frame by frame, each from its first edge on.
export function chipsOnWire({edges, chip}, sheet, lengths) {
  let at = edges.findIndex(([, level]) => level !== sheet.idle);
  return lengths.map(length => {
    if (at < 0 || at >= edges.length) return null;
    const start = edges[at][0];
    let line = '';
    while (line.length < length) {
      const [clock, level] = edges[at], next = edges[at + 1]?.[0] ?? Infinity;
      const upto = Math.min(length, Math.round((next - start) / chip));
      line += String(level).repeat(upto - line.length);
      if (Math.round((next - start) / chip) > length) break;
      at++;
    }
    while (at < edges.length && (edges[at][1] === sheet.idle || edges[at][0] < start + length * chip - 2)) at++;
    return {start, chips: line};
  });
}
