// The assembler for .cham programs in JavaScript: a port of
// tools/chameleon/asm.py and the encoding in isa.py, with no dependencies.
// test_asm.py compares it with the Python one, message for message. When asm.py
// changes, change this too: the test fails until both agree.

const OPCODES = {
  nop: 0, jmp: 1, call: 2, ret: 3, wait: 4, set: 5, out: 6, in: 7, mov: 8, pull: 9, push: 10, lane: 11,
  evt: 12, ld: 13, st: 14, add: 16, sub: 17, and: 18, or: 19, xor: 20, shl: 21, shr: 22, cmp: 23, halt: 30,
};
const ALU_OPS = ['add', 'sub', 'and', 'or', 'xor', 'shl', 'shr', 'cmp'];
const CONDS = ['always', '!x', 'x--', '!y', 'y--', 'x!=y', 'pin', '!pin', 'osre', '!osre', 'z', '!z', 'c', '!c',
               't', '!t', 'flag', '!flag', 'lane', '!lane', 'txe', 'rxf'];
const COND_USES_IDX = [6, 7, 16, 17, 18, 19];
const SET_DSTS = ['pins', 'pindirs', 'x', 'y'];
const OUT_DSTS = ['pins', 'pindirs', 'x', 'y', 'null', 'lane', 'pc', 'isr'];
const IN_SRCS = ['pins', 'x', 'y', 'null', 'lane', 'crc', 'osr', 'cycles'];
const MOV_DSTS = ['pins', 'pindirs', 'x', 'y', 'isr', 'osr', 'pc', 'tmo', 'lsel'];
const MOV_SRCS = ['pins', 'x', 'y', 'null', 'isr', 'osr', 'status', 'cycles', 'lane'];
const WAIT_SRCS = ['pin', 'edge', 'pattern', 'flag', 'lane', 'ticks'];
const WAIT_SRC_USES_IDX = [0, 1, 3, 4];
const LANE_LINE = ['normal', 'se0', 'idle', 'active'];
const CRC_RESET = ['none', 'tx', 'rx', 'both'];
const LD_REGS = ['x', 'y', 'xy', 'osr', 'isr', 'pc'];
const ST_REGS = ['x', 'y', 'xy', 'osr', 'isr', 'pins', 'cycles'];
const EVT_ACTIONS = ['sig', 'clr', 'irq'];
export const PROGRAM_WORDS = 1024, MAX_DELAY = 31, MAX_SIDE_COUNT = 3;

// `message` is what asm.py says. `line` is the line it names, or null: it names
// none when a program is empty or its wrap is reversed. `near` is the line to
// look at, which is then the program's first.
export class AsmError extends Error {
  name = 'AsmError';
  line = null;
  near = null;
  constructor(reason) { super(reason); this.reason = reason; }
  at(line) { this.line = this.near = line; this.message = `line ${line}: ${this.reason}`; return this; }
}
const fail = reason => { throw new AsmError(reason); };
const expect = (ok, reason) => { if (!ok) fail(reason); };

// Python's idea of white space, which is not JavaScript's.
const WS = '[\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000]';
const EDGES = new RegExp(`^${WS}+|${WS}+$`, 'g'), GAPS = new RegExp(`${WS}+`);
const strip = s => s.replace(EDGES, '');
const words = s => { const t = strip(s); return t ? t.split(GAPS) : []; };
function headAndRest(s) {
  const t = s.replace(new RegExp(`^${WS}+`), ''), k = t.search(GAPS);
  return k < 0 ? [t, ''] : [t.slice(0, k), t.slice(k).replace(new RegExp(`^${WS}+`), '')];
}
// repr() of a string in an error message.
function repr(s) {
  const q = s.includes("'") && !s.includes('"') ? '"' : "'";
  const named = {'\\': '\\\\', '\n': '\\n', '\r': '\\r', '\t': '\\t', [q]: '\\' + q};
  return q + [...s].map(c => named[c] ?? (c === '\ufeff' ? '\\ufeff'
    : c < ' ' || (c >= '\x7f' && c <= '\xa0') || c === '\xad'
      ? '\\x' + c.charCodeAt(0).toString(16).padStart(2, '0') : c)).join('') + q;
}

const isIdent = s => /^[A-Za-z_.][A-Za-z0-9_.]*$/.test(s);

// A BigInt, so that a long number is out of range and not rounded.
export function parseNumber(token) {
  let t = strip(token).toLowerCase().replaceAll('_', ''), base = 10n, value = 0n;
  const negative = t.startsWith('-');
  if (negative || t.startsWith('+')) t = t.slice(1);
  for (const [prefix, b] of [['0x', 16n], ['0b', 2n], ['0o', 8n]]) {
    if (t.startsWith(prefix)) { base = b; t = t.slice(2); break; }
  }
  if (!t) fail('bad number ' + repr(token));
  for (const c of t) {
    const digit = '0123456789abcdef'.indexOf(c);
    if (digit < 0 || digit >= base) fail('bad number ' + repr(token));
    value = value * base + BigInt(digit);
  }
  return negative ? -value : value;
}
function num(token, low, high, what) {
  const v = parseNumber(token);
  if (v < low || v > high) fail(`${what} ${v} out of range ${low}..${high}`);
  return Number(v);
}
const imm16 = token => num(token, -32768, 0xFFFF, 'immediate') & 0xFFFF;

function condition(text) {
  const t = words(text);
  expect(t.length, 'missing condition');
  const name = t[0].toLowerCase(), cond = CONDS.indexOf(name);
  expect(cond >= 0, 'unknown condition ' + repr(t[0]));
  if (!COND_USES_IDX.includes(cond)) {
    expect(t.length === 1, `condition ${name} takes no index`);
    return [cond, 0];
  }
  expect(t.length === 2, `condition ${name} needs an index 0..7`);
  return [cond, num(t[1], 0, 7, 'condition index')];
}

// The operand bits 17:0 of one instruction. resolve(text) gives an address.
function operands(mn, rest, resolve) {
  const ops = strip(rest) ? rest.split(',').map(strip) : [];
  const pick = (table, name, what) => {
    const k = table.indexOf(name.toLowerCase());
    expect(k >= 0, `unknown ${what} ${repr(name)}`);
    return k;
  };
  if (mn === 'nop' || mn === 'halt') {
    expect(!ops.length, mn + ' takes no operands');
    return 0;
  }
  if (mn === 'jmp' || mn === 'call') {
    expect(ops.length === 1 || ops.length === 2, mn + ' needs [cond,] target');
    const [cond, idx] = ops.length === 2 ? condition(ops[0]) : [0, 0];
    return cond << 13 | idx << 10 | resolve(ops.at(-1));
  }
  if (mn === 'ret') {
    expect(ops.length <= 1, 'ret takes at most a condition');
    const [cond, idx] = ops.length ? condition(ops[0]) : [0, 0];
    return cond << 13 | idx << 10;
  }
  if (mn === 'wait') {
    let t = words(rest.replaceAll(',', ' ')), pol = null, arg = 0, timeout = 0;
    expect(t.length, 'wait needs operands');
    if (t[0] === '0' || t[0] === '1') pol = Number(t.shift());
    expect(t.length, 'wait needs a source');
    const name = t[0].toLowerCase(), src = pick(WAIT_SRCS, t.shift(), 'wait source');
    if (pol === null) {
      expect(name === 'ticks', `wait ${name} needs a polarity 0 or 1`);
      pol = 0;
    }
    if (WAIT_SRC_USES_IDX.includes(src)) {
      expect(t.length, `wait ${name} needs an index 0..7`);
      arg = num(t.shift(), 0, 7, 'wait index');
    }
    for (const word of t) {
      const w = word.toLowerCase();
      if (w === 'timeout' && !timeout) timeout = 1;
      else if (w === 'consume' && name === 'flag' && !(arg & 8)) arg |= 8;
      else fail(`unexpected ${repr(word)} in wait`);
    }
    return timeout << 17 | pol << 16 | src << 12 | arg;
  }
  if (mn === 'set') {
    expect(ops.length, 'set needs operands');
    const dst = pick(SET_DSTS, ops[0], 'set destination'), name = SET_DSTS[dst];
    if (dst < 2) {
      expect(ops.length === 3, `set ${name} needs mask, value`);
      const mask = num(ops[1], 0, 255, 'mask');
      return dst << 16 | mask << 8 | num(ops[2], 0, 255, 'value');
    }
    expect(ops.length === 2, `set ${name} needs one immediate`);
    return dst << 16 | imm16(ops[1]);
  }
  if (mn === 'out' || mn === 'in') {
    const [table, key] = mn === 'out' ? [OUT_DSTS, 'dst'] : [IN_SRCS, 'src'];
    expect(ops.length === 2, `${mn} needs ${key}, n`);
    const k = pick(table, ops[0], `${mn} ${key}`);
    return k << 15 | num(ops[1], 1, 32, 'bit count') & 31;      // 32 is written as 0
  }
  if (mn === 'mov') {
    expect(ops.length === 2, 'mov needs dst, src');
    const dst = pick(MOV_DSTS, ops[0], 'mov destination');
    let s = ops[1].replaceAll(' ', '').toLowerCase(), op = 0;
    if (s.startsWith('::')) [op, s] = [2, s.slice(2)];
    else if (s.startsWith('~') || s.startsWith('!')) [op, s] = [1, s.slice(1)];
    const src = MOV_SRCS.indexOf(s);
    expect(src >= 0, 'unknown mov source ' + repr(ops[1]));
    return dst << 14 | src << 10 | op << 8;
  }
  if (mn === 'pull' || mn === 'push') {
    const t = strip(rest).toLowerCase();
    expect(t === 'block' || t === 'noblock', mn + ' needs block or noblock');
    return (t === 'block') << 17;
  }
  if (mn === 'lane') return lane(rest);
  if (mn === 'evt') {
    const t = words(rest.replaceAll(',', ' '));
    expect(t.length === 2, 'evt needs action and mask');
    return pick(EVT_ACTIONS, t[0], 'evt action') << 16 | num(t[1], 0, 255, 'mask');
  }
  if (mn === 'ld' || mn === 'st') return memory(mn, rest, resolve);
  if (ALU_OPS.includes(mn)) {
    expect(ops.length === 2, mn + ' needs dst, src');
    const dst = ['x', 'y'].indexOf(ops[0].toLowerCase()), src = ['x', 'y'].indexOf(ops[1].toLowerCase());
    expect(dst >= 0, mn + ' destination must be x or y');
    return dst << 17 | (src >= 0 ? 1 << 16 | src : imm16(ops[1]));
  }
  return fail('unknown instruction ' + repr(mn));
}

function lane(rest) {
  const t = words(rest.toLowerCase().replaceAll(',', ' ')), is = (...w) => t.join(' ') === w.join(' ');
  const sub = (k, arg) => k << 15 | arg;
  expect(t.length, 'lane needs a sub-operation');
  if (t[0] === 'sel') {
    expect(t.length === 2, 'lane sel needs 0 or 1');
    return sub(0, num(t[1], 0, 1, 'lane'));
  }
  if (t[0] === 'mode') {
    expect(t.length === 2, 'lane mode needs a value');
    return sub(1, num(t[1], 0, 0x7FFF, 'mode'));
  }
  if (t[0] === 'crc' && t[1] === 'reset') {
    expect(t.length === 3 || t.length === 5, 'lane crc reset needs tx, rx or both [preset a|b]');
    const named = CRC_RESET.indexOf(t[2]);
    let a = named >= 0 ? named : num(t[2], 0, 7, 'crc reset');
    if (t.length === 5) {
      expect(t[3] === 'preset' && ['a', 'b', '0', '1'].includes(t[4]), 'expected preset a or preset b');
      expect(!(a & 4), 'preset given twice');
      if (t[4] === 'b' || t[4] === '1') a |= 4;
    }
    return sub(2, a);
  }
  if (is('crc', 'emit')) return sub(3, 0);
  if (t[0] === 'line') {
    expect(t.length === 2, 'lane line needs a state');
    const named = LANE_LINE.indexOf(t[1]);
    return sub(4, named >= 0 ? named : num(t[1], 0, 3, 'line state'));
  }
  if (is('rx', 'arm')) return sub(5, 0);
  return fail('unknown lane operation ' + repr(strip(rest)));
}

// `ld reg, [address]` and `st reg, [address]`.
function memory(mn, rest, resolve) {
  const comma = rest.indexOf(',');
  expect(comma > 0, mn + ' needs reg, [address]');
  const name = strip(rest.slice(0, comma)).toLowerCase(), reg = (mn === 'ld' ? LD_REGS : ST_REGS).indexOf(name);
  expect(reg >= 0, `unknown ${mn} register ${repr(name)}`);
  let a = strip(rest.slice(comma + 1));
  expect(a.startsWith('[') && a.endsWith(']'), mn + ' address must be in brackets');
  a = strip(a.slice(1, -1));
  expect(a, 'empty address');
  const low = a.toLowerCase();
  const head = ['x++', 'y++', 'x', 'y'].find(h => low.startsWith(h)
    && (low.length === h.length || ' +-'.includes(low[h.length])));
  if (!head) return reg << 15 | resolve(a);
  const tail = strip(a.slice(head.length));
  let off = 0;
  if (tail) {
    expect(tail[0] === '+' || tail[0] === '-', 'expected + or - after ' + head);
    const text = strip(tail.slice(1));
    expect(text, 'missing offset');
    off = isIdent(text) ? resolve(text) : num(text, -1023, 1023, 'offset');
    if (tail[0] === '-') off = -off;
  }
  return reg << 15 | (head[0] === 'x' ? 1 : 2) << 13 | head.endsWith('++') << 12 | off & 0x3FF;
}

// 'op operands side v [d]' into its parts.
function suffixes(text) {
  let delay = 0, side = null;
  const open = text.lastIndexOf('[');
  // LD and ST write their address in brackets too: a trailing bracket is the
  // delay only when an address bracket comes before it.
  const mem = ['ld', 'st'].includes(words(text)[0].toLowerCase());
  if (text.endsWith(']') && !(mem && !text.slice(0, Math.max(open, 0)).includes('['))) {
    expect(open >= 0, 'unmatched ]');
    delay = num(text.slice(open + 1, -1), 0, MAX_DELAY, 'delay');
    text = strip(text.slice(0, open));
  }
  const t = words(text), at = t.findIndex(w => w.toLowerCase() === 'side');
  if (at >= 0) {
    expect(at === t.length - 2, 'side needs one value at the end');
    side = parseNumber(t[at + 1]);
    text = t.slice(0, at).join(' ');
  }
  return {body: text, side, delay};
}

function encodeLine(program, {body, side, delay}) {
  // asm.py ends in an IndexError here, for example on a line with only `[3]`.
  expect(body, 'missing instruction');
  const [first, rest] = headAndRest(body), mn = first.toLowerCase();
  const label = text => {
    if (program.labels.has(text)) return program.labels.get(text);
    return isIdent(text) ? fail('unknown label ' + repr(text)) : null;
  };
  if (mn === '.word') {
    expect(side === null && !delay, '.word takes no side or delay');
    const t = strip(rest);
    return (label(t) ?? num(t, -0x80000000, 0xFFFFFFFF, 'word')) >>> 0;
  }
  const resolve = text => label(strip(text)) ?? num(strip(text), 0, PROGRAM_WORDS - 1, 'address');
  const low = operands(mn, rest, resolve);
  let sideset = 0;
  if (side !== null) {
    expect(program.sideCount, 'side used without .side_set');
    expect(side >= 0 && side < 1 << program.sideCount, `side value ${side} does not fit ${program.sideCount} pins`);
    sideset = 1 << 21 | Number(side) << 18;
  }
  return (OPCODES[mn] << 27 | delay << 22 | sideset | low) >>> 0;
}

// Programs are placed one after another from address `base`. Returns
// [{name, base, words, srcLines, labels, sideCount, wrapBottom, wrapTop}]:
// srcLines[k] is the source line of words[k], and labels is an object.
export function assemble(source, base = 0) {
  const programs = [], pending = [];
  let cur = null, addr = base;
  const finish = () => {
    const reason = addr === cur.base ? `program ${repr(cur.name)} is empty`
      : (cur.wrapBottom ??= cur.base) > (cur.wrapTop ??= addr - 1)
        ? `program ${repr(cur.name)}: .wrap_target after .wrap` : null;
    if (reason) throw Object.assign(new AsmError(reason), {near: cur.line});
  };
  source.split('\n').forEach((raw, k) => {
    const number = k + 1;
    try {
      let line = strip(raw.split(';')[0].split('//')[0]);
      while (line) {
        const first = words(line)[0];
        if (!first.endsWith(':') || !isIdent(first.slice(0, -1))) break;
        const label = first.slice(0, -1);
        expect(cur, 'label outside a .program');
        expect(!cur.labels.has(label), 'duplicate label ' + repr(label));
        cur.labels.set(label, addr);
        line = strip(line.slice(first.length));
      }
      if (!line) return;
      const t = words(line), head = t[0].toLowerCase();
      if (head === '.program') {
        expect(t.length === 2 && isIdent(t[1]), '.program needs a name');
        if (cur) finish();
        cur = {name: t[1], base: addr, line: number, words: [], srcLines: [], labels: new Map(),
               sideCount: 0, wrapBottom: null, wrapTop: null};
        programs.push(cur);
        return;
      }
      expect(cur, 'statement outside a .program');
      if (head === '.side_set') {
        expect(t.length === 2, '.side_set needs a count');
        expect(pending.at(-1)?.program !== cur, '.side_set must come before instructions');
        cur.sideCount = num(t[1], 0, MAX_SIDE_COUNT, 'side-set count');
      } else if (head === '.wrap_target') {
        expect(cur.wrapBottom === null, 'duplicate .wrap_target');
        cur.wrapBottom = addr;
      } else if (head === '.wrap') {
        expect(cur.wrapTop === null, 'duplicate .wrap');
        expect(addr !== cur.base, '.wrap before any instruction');
        cur.wrapTop = addr - 1;
      } else {
        expect(!head.startsWith('.') || head === '.word', 'unknown directive ' + repr(t[0]));
        pending.push({program: cur, number, ...suffixes(line)});
        addr++;
        expect(addr <= PROGRAM_WORDS, `program memory full (${PROGRAM_WORDS} words)`);
      }
    } catch (e) {
      throw e instanceof AsmError ? e.at(number) : e;
    }
  });
  if (cur) finish();
  for (const p of pending) {
    try {
      p.program.words.push(encodeLine(p.program, p));
      p.program.srcLines.push(p.number);
    } catch (e) {
      throw e instanceof AsmError ? e.at(p.number) : e;
    }
  }
  return programs.map(({line, labels, ...program}) => ({...program, labels: Object.fromEntries(labels)}));
}

// CFG0 to CFG3 of one engine, as cfg_words in tools/chameleon/host.py.
export function configWords(program, s) {
  const width = {32: 0, 8: 1, 16: 2};
  return [program.base, (program.wrapBottom | program.wrapTop << 16) >>> 0, s.div & 0xFFFFFF,
          s.outRight | s.inRight << 1 | s.autopull << 2 | s.autopush << 3 | width[s.pullBits] << 4
          | width[s.pushBits] << 6 | s.sideBase << 8 | program.sideCount << 12 | s.outBase << 16 | s.inBase << 20];
}
