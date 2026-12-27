// Random protocols in the page: the draw, the data sheet and the judge of
// tools/chameleon/protogen (draw.py, sheet.py, wire.py), again in JavaScript.
// test_invent.py checks that both make the same data sheets and the same chips.

const text = new TextEncoder();
const K = new Uint32Array(64), H = [];
for (let n = 2, k = 0; k < 64; n++) {
  let prime = true;
  for (let d = 2; d * d <= n; d++) if (n % d === 0) prime = false;
  if (!prime) continue;
  const part = root => { const v = n ** root; return (v - Math.floor(v)) * 2 ** 32 >>> 0; };
  if (k < 8) H.push(part(1 / 2));
  K[k++] = part(1 / 3);
}
const turn = (x, n) => x >>> n | x << 32 - n;

// SHA-256 as eight words. The page needs it at once, and crypto.subtle has only promises.
export function sha256(message) {
  const bytes = text.encode(message), size = bytes.length + 9 + 63 & ~63;
  const block = new Uint8Array(size), view = new DataView(block.buffer), w = new Uint32Array(64);
  block.set(bytes);
  block[bytes.length] = 128;
  view.setUint32(size - 4, bytes.length * 8);
  const h = Uint32Array.from(H);
  for (let at = 0; at < size; at += 64) {
    for (let i = 0; i < 16; i++) w[i] = view.getUint32(at + 4 * i);
    for (let i = 16; i < 64; i++) {
      const a = w[i - 15], b = w[i - 2];
      w[i] = w[i - 16] + (turn(a, 7) ^ turn(a, 18) ^ a >>> 3) + w[i - 7] + (turn(b, 17) ^ turn(b, 19) ^ b >>> 10);
    }
    const s = [...h];
    for (let i = 0; i < 64; i++) {
      const [a, b, c, d, e, f, g, last] = s;
      const one = last + (turn(e, 6) ^ turn(e, 11) ^ turn(e, 25)) + (e & f ^ ~e & g) + K[i] + w[i] | 0;
      const two = (turn(a, 2) ^ turn(a, 13) ^ turn(a, 22)) + (a & b ^ a & c ^ b & c) | 0;
      s.pop();
      s.unshift(one + two | 0);
      s[4] = d + one | 0;
    }
    s.forEach((v, i) => { h[i] += v; });
  }
  return h;
}

export class Stream {
  constructor(name) { this.name = name; this.count = 0; }
  below(n) {                                    // 256 bits modulo n
    let rest = 0;
    for (const word of sha256(`${this.name}/${this.count++}`)) rest = Number((BigInt(rest) << 32n | BigInt(word)) % BigInt(n));
    return rest;
  }
  between(a, b) { return a + this.below(b - a + 1); }
  pick(items) { return items[this.below(items.length)]; }
  chance(percent) { return this.below(100) < percent; }
  chips(n) { return Array.from({length: n}, () => this.pick('01')).join(''); }
}

const CODES = [['nrz', 10], ['nrzi', 10], ['manchester', 8], ['biphase', 8], ['miller', 5], ['pulse', 24], ['block', 15], ['machine', 20]];
export const flip = chips => chips.replace(/./g, c => 1 - c);
const both = f => [f(0), f(1)];

function lineCode(r, name) {
  const plain = table => ({name, bits: 1, table});
  if (name === 'nrz') {
    const a = r.pick('01');
    return plain([[[flip(a), 0], [a, 0]]]);
  }
  if (name === 'nrzi') {
    const e = r.below(2);
    return {...plain(both(level => both(v => [String(level ^ (v === e)), level ^ (v === e)]))), level: true};
  }
  if (name === 'manchester') {
    const a = r.pick(['01', '10']);
    return plain([[[a, 0], [flip(a), 0]]]);
  }
  if (name === 'biphase') {
    const e = r.below(2), middle = r.below(2);
    return {...plain(both(level => both(v => {
      const a = level ^ (middle ? v === e : 1), b = a ^ (middle ? 1 : v === e);
      return [`${a}${b}`, b];
    }))), level: true};
  }
  if (name === 'miller') {
    return plain([0, 1, 2, 3].map(s => {
      const level = s & 1, a = level ^ s >> 1;
      return [[`${a}${a}`, a + 2], [`${level}${1 - level}`, 1 - level]];
    }));
  }
  if (name === 'pulse') {
    const high = r.pick('01'), low = flip(high), [a, b, c, d] = [0, 0, 0, 0].map(() => r.between(1, 4));
    return plain([[[high.repeat(a) + low.repeat(b), 0], [high.repeat(c) + low.repeat(d), 0]]]);
  }
  if (name === 'block') {
    const k = r.pick([2, 2, 3, 4]), n = k + r.between(1, 2), book = [];
    while (book.length < 1 << k) {
      const word = r.chips(n);
      if (!book.includes(word)) book.push(word);
    }
    return {name: `${k}b${n}b`, bits: k, table: [book.map(w => [w, 0])]};
  }
  const states = r.between(2, 4), n = r.between(2, 3);
  return plain(Array.from({length: states}, () => both(() => [r.chips(n), r.below(states)])));
}

function attempt(r, name) {
  const code = lineCode(r, name), k = code.bits;
  let stuff = null, wrap = null, room = 16;
  if (name === 'nrzi') {
    const edge = code.table[0][0][0] === '1' ? 0 : 1;
    stuff = {n: r.between(3, 7), kind: r.pick(['both', ['ones', 'zeros'][edge]])};
  } else if (name === 'nrz' && r.chance(60)) {
    stuff = {n: r.between(3, 7), kind: 'both'};
  } else if (name === 'nrz') {
    const a = r.pick('01');
    wrap = {before: a, after: flip(a).repeat(r.between(1, 2)), parity: r.pick([null, 'even', 'odd'])};
  } else if (k === 1 && r.chance(20)) {
    wrap = {before: r.chips(r.between(0, 1)), after: r.chips(r.between(0, 2)), parity: r.pick([null, 'even', 'odd'])};
  }
  if (wrap) room = name === 'nrz' ? 8 : 16 - wrap.before.length - wrap.after.length - (wrap.parity !== null);
  const width = (a, b) => {
    const all = [];
    for (let w = a; w <= (b > 16 && !wrap ? b : Math.min(b, room)); w++) if (w % k === 0) all.push(w);
    return r.pick(all);
  };
  const order = () => r.pick(['msb', 'lsb']), upto = w => r.below(2 ** w);
  const fields = [], fixed = r.chance(30);
  const kinds = Array.from({length: r.between(0, 2)}, () => r.pick(['const', 'user']));
  if (!fixed) kinds.splice(r.between(0, kinds.length), 0, 'length');
  const w = width(4, 16);
  let most = r.between(1, Math.min(32, Math.floor(256 / w)));
  for (const type of kinds) {
    const bits = width(type === 'length' ? 4 : 1, 12), f = {type, bits, order: order()};
    if (type === 'const') f.value = upto(bits);
    if (type === 'length') {
      most = Math.min(most, 2 ** bits - 1);
      f.add = r.between(0, Math.min(4, 2 ** bits - 1 - most));
    }
    fields.push(f);
  }
  fields.push({type: 'payload', bits: w, order: order(), max: most, fixed});
  const n = r.below(100);
  if (n < 90) {
    const start = r.pick([0, fields.length - 1]);
    const bits = n < 60 ? width(4, 32) : width(6, 16);
    const f = {type: n < 60 ? 'crc' : n < 80 ? 'sum' : 'xor', bits, order: order()};
    if (n < 60) f.poly = (upto(bits) | 1) >>> 0;
    f.init = upto(bits);
    const other = upto(bits);                   // drawn in any case, as in Python
    f.xorout = r.pick([0, 2 ** bits - 1, other]);
    fields.push({...f, start});
  }
  if (r.chance(20)) {
    const bits = width(1, 8);
    fields.push({type: 'const', bits, order: order(), value: upto(bits)});
  }
  let whiten = null;
  if (r.chance(20)) {
    const b = r.between(5, 16);
    whiten = {width: b, poly: upto(b) | 1, seed: r.between(1, 2 ** b - 1)};
  }
  const mark = r.between(8, 16), slow = Math.log(10e3), fast = Math.log(4e6);
  return {chip_rate: Math.round(Math.exp(slow + (fast - slow) * r.below(2 ** 32) / 2 ** 32)),
          idle: r.below(2), gap: r.between(20, 150), head: r.chips(mark + r.between(0, 16)), mark,
          code, stuff, wrap, whiten, fields};
}

export function draw(key, index) {
  const r = new Stream(`${key}/${index}`);
  let n = r.below(100), name;
  for (const [code, weight] of CODES) if ((n -= weight) < 0) { name = code; break; }
  for (;;) {
    const sheet = attempt(r, name);
    if (!fault(sheet)) return sheet;
  }
}

// ---------------------------------------------------------------- the data sheet
export const CHECKS = ['crc', 'sum', 'xor'], MAX_RUN = 10;
export const startState = s => s.code.level ? Number(s.head.at(-1)) : 0;
export const oneChip = code => code.bits === 1 && code.table.flat().every(([c]) => c.length === 1);
export const counted = (stuff, bit) => stuff.kind === 'both' || bit === Number(stuff.kind === 'ones');
export const payloadOf = s => s.fields.find(f => f.type === 'payload');
export const markOf = s => (String(s.idle).repeat(16) + s.head).slice(-s.mark);
export function split(width, bits) {
  if (width <= 16) return [width];
  const first = 16 - 16 % bits;
  return [first, ...split(width - first, bits)];
}
export const units = s => s.fields.flatMap(f => split(f.bits, s.code.bits).map(w => [f, w]));
export const unitBits = ({wrap}, w) => wrap ? w + wrap.before.length + wrap.after.length + (wrap.parity !== null) : w;
export function headBit(s) {
  if (!oneChip(s.code)) return 0;
  const head = s.idle + s.head, state = s.code.level ? Number(head.at(-2)) : 0;
  return s.code.table[state].findIndex(([c]) => c === head.at(-1));
}

function longestRun(s) {
  const {code, stuff, wrap, head} = s, k = code.bits;
  let longest = head.length - head.replace(new RegExp(head.at(-1) + '+$'), '').length;
  const shapes = wrap ? [...new Set(units(s).map(([, w]) => unitBits(s, w)))] : [0];
  const todo = shapes.map(shape => [startState(s), head.at(-1), headBit(s), 1, false, 0, shape, longest]);
  const seen = new Set(todo.map(String));
  while (todo.length) {
    const [state, level, bit, equal, due, place, shape, run] = todo.pop();
    for (let value = 0; value < 1 << k; value++) {
      if (due && value === bit) continue;
      if (wrap) {
        const fixed = place < wrap.before.length ? wrap.before[place]
          : place >= shape - wrap.after.length ? wrap.after[place - shape + wrap.after.length] : '?';
        if (fixed !== '?' && fixed !== String(value)) continue;
      }
      const same = value === bit ? equal + 1 : 1, owed = !!stuff && same === stuff.n && counted(stuff, value);
      const [chips, after] = code.table[state][value];
      let r = run, l = level;
      for (const c of chips) { r = c === l ? r + 1 : 1; l = c; longest = Math.max(longest, r); }
      if (longest > 3 * MAX_RUN) return Infinity;
      const nexts = !wrap ? [[0, 0]] : place + 1 < shape ? [[place + 1, shape]] : shapes.map(x => [0, x]);
      for (const [p, x] of nexts) {
        const node = [after, l, value, Math.min(same, 16), owed, p, x, r];
        if (!seen.has(String(node))) { seen.add(String(node)); todo.push(node); }
      }
    }
  }
  return longest;
}

const once = (line, n) => line.indexOf(line.slice(-n)) === line.length - n;
const edges = line => [...line].slice(1).map((c, i) => Number(c !== line[i])).join('');

// What is wrong with a sheet, or null. The order of the rules does not matter here.
export function fault(s) {
  const {code, head} = s, idle = String(s.idle);
  for (const row of code.table) {
    if (row.some(([a], i) => row.some(([b], j) => i !== j && b.startsWith(a)))) return 'the symbols cannot be told apart';
  }
  if (units(s).some(([, w]) => w % code.bits || unitBits(s, w) > 16)) return 'a unit is too long';
  if (head[0] === idle) return 'the head has to start with an edge';
  const line = idle.repeat(20) + head;
  if (!once(line, s.mark)) return 'the mark occurs earlier';
  if (oneChip(code) && code.level && !once(edges(line), s.mark)) return 'the edges of the mark occur earlier';
  if (longestRun(s) > MAX_RUN || /0{11}|1{11}/.test(head)) return 'too long without an edge';
  return null;
}

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`, hex = v => '0x' + v.toString(16).toUpperCase();
const NAMES = {nrz: 'NRZ', nrzi: 'NRZI', manchester: 'Manchester', biphase: 'Biphase', miller: 'Miller', pulse: 'Two pulses', machine: 'Random state machine'};

// [name, words] rows for people.
export function describe(s) {
  const {code, stuff, wrap, whiten} = s, rows = [];
  rows.push(['Speed', `${s.chip_rate.toLocaleString('en-US')} symbols a second`]);
  rows.push(['Idle line', `${s.idle ? 'high' : 'low'}, ${s.gap} symbols after a frame`]);
  rows.push(['Head', s.head]);
  const symbols = code.table.map((row, state) => (code.table.length > 1 ? `state ${state}: ` : '')
    + row.map(([c, n], v) => `${v.toString(2).padStart(code.bits, '0')} is ${c}${code.table.length > 1 ? ` then ${n}` : ''}`).join(', '));
  rows.push(['Line code', `${NAMES[code.name] ?? 'Random block code ' + code.name}: ${symbols.join('; ')}`]);
  if (stuff) rows.push(['Stuffing', `one opposite bit after ${stuff.n} equal ${{both: 'bits', ones: 'ones', zeros: 'zeros'}[stuff.kind]}`]);
  if (wrap) rows.push(['Around a unit', [wrap.before && `${wrap.before} before`, wrap.parity && `${wrap.parity} parity`, wrap.after && `${wrap.after} after`].filter(Boolean).join(', ') || 'nothing']);
  if (whiten) rows.push(['Whitening', `payload with a ${whiten.width}-bit LFSR, ${hex(whiten.poly)}, seed ${hex(whiten.seed)}`]);
  s.fields.forEach((f, i) => {
    const more = {const: () => `always ${hex(f.value)}`, user: () => 'a value from the host',
      length: () => `units of payload${f.add ? ' + ' + f.add : ''}`,
      payload: () => `${f.fixed ? '' : '1 to '}${plural(f.max, 'unit')}`,
      crc: () => `CRC, polynomial ${hex(f.poly)}, start ${hex(f.init)}, final XOR ${hex(f.xorout)}`,
      sum: () => `sum, start ${hex(f.init)}, final XOR ${hex(f.xorout)}`, xor: () => `XOR, start ${hex(f.init)}, final XOR ${hex(f.xorout)}`}[f.type]();
    const over = f.start === undefined ? '' : f.start ? ', over the payload' : ', over all fields before';
    rows.push([`Field ${i + 1}`, `${plural(f.bits, 'bit')}, ${f.bits > 1 ? {msb: 'highest first, ', lsb: 'lowest first, '}[f.order] : ''}${more}${over}`]);
  });
  return rows;
}

// ---------------------------------------------------------------- the judge
const wireOrder = (v, w, order) => { const b = v.toString(2).padStart(w, '0'); return order === 'msb' ? b : [...b].reverse().join(''); };
const mix = (a, b) => [...a].map((c, i) => Number(c !== b[i])).join('');

export function white({width, poly, seed}, n) {
  let reg = seed, out = '';
  for (let i = 0; i < n; i++) {
    const bit = reg >> width - 1 & 1;
    out += bit;
    reg = (reg << 1 ^ (bit ? poly : 0)) & 2 ** width - 1;
  }
  return out;
}

function checkValue(f, covered) {
  const top = 2 ** (f.bits - 1), size = 2 * top;
  let reg = f.init;
  if (f.type === 'crc') {
    for (const b of covered.map(c => c.bits).join('')) {
      const bit = reg >= top !== (b === '1');
      reg = ((reg * 2) % size ^ (bit ? f.poly : 0)) >>> 0;
    }
  } else for (const c of covered) reg = f.type === 'sum' ? (reg + c.value) % size : (reg ^ c.value) % size;
  return (reg % size ^ f.xorout) >>> 0;
}

// The chips of a frame as the data sheet wants them, and its parts [name, from, to].
// words: the host's values in the order of the wire.
export function send(s, words) {
  const {wrap, stuff, code} = s, k = code.bits, queue = [...words], covered = [], spans = [];
  const count = words.length - s.fields.filter(f => f.type === 'user').length;
  let bits = '';
  s.fields.forEach((f, i) => {
    const values = f.type === 'const' ? [f.value] : f.type === 'user' ? [queue.shift()] : f.type === 'length' ? [count + f.add]
      : f.type === 'payload' ? queue.splice(0, count) : [checkValue(f, covered.filter(c => c.field >= f.start))];
    const clear = values.map(v => wireOrder(v, f.bits, f.order));
    values.forEach((value, n) => covered.push({field: i, value, bits: clear[n]}));
    let sent = clear.join('');
    if (f.type === 'payload' && s.whiten) sent = mix(sent, white(s.whiten, sent.length));
    values.forEach(value => {
      const from = bits.length;
      for (const size of split(f.bits, k)) {
        const data = sent.slice(0, size);
        sent = sent.slice(size);
        const ones = [...data].filter(c => c === '1').length + (wrap?.parity === 'odd');
        bits += wrap ? wrap.before + data + (wrap.parity ? ones % 2 : '') + wrap.after : data;
      }
      spans.push({type: f.type, value, from, to: bits.length});
    });
  });
  const place = [0];                            // bits before each bit, with the stuffing
  if (stuff) {
    let last = String(headBit(s)), run = 1, out = '';
    for (const b of bits) {
      run = b === last ? run + 1 : 1;
      last = b;
      out += b;
      if (run === stuff.n && counted(stuff, Number(b))) { last = flip(b); run = 1; out += last; }
      place.push(out.length);
    }
    bits = out;
  } else for (let i = 1; i <= bits.length; i++) place.push(i);
  let state = startState(s), chips = s.head, word;
  const at = [chips.length];                    // chips before each symbol
  for (let i = 0; i < bits.length; i += k) {
    [word, state] = code.table[state][parseInt(bits.slice(i, i + k), 2)];
    chips += word;
    at.push(chips.length);
  }
  return {chips, spans: [{type: 'head', from: 0, to: s.head.length},
    ...spans.map(p => ({...p, from: at[place[p.from] / k], to: at[place[p.to] / k]}))]};
}

export function values(s, r) {
  const p = payloadOf(s), n = p.fixed ? p.max : r.between(1, p.max);
  return s.fields.flatMap(f => f.type === 'user' ? [r.below(2 ** f.bits)]
    : f.type === 'payload' ? Array.from({length: n}, () => r.below(2 ** f.bits)) : []);
}
