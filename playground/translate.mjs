// The translator of tools/chameleon/protogen/translate.py in JavaScript: the chip hears
// protocol A on one pin and speaks protocol B on another. translate.py explains the
// programs and what a translation is. test_invent.py checks that both write the same words.
import {assemble, configWords} from './asm.mjs';
import {CLOCK, Code, Compiler, DoesNotFit} from './invent.mjs';
import * as sheets from './sheet.mjs';

const READY = 0, TAKEN = 1, KEEP = new Set(['x', 'y', 'c', 'z']);

// Bits of the values: in front of the payload, a unit of it, behind it
export function widths(sheet) {
  const all = sheet.fields.filter(f => f.type === 'user' || f.type === 'payload'), at = all.findIndex(f => f.type === 'payload');
  return [all.slice(0, at).map(f => f.bits), all[at].bits, all.slice(at + 1).map(f => f.bits)];
}

// The frames of B, as the host's words, for the words of a frame of A
export function carried(a, b, words) {
  const [front, unit, back] = widths(a), units = words.length - front.length - back.length;
  const sizes = [...front, ...new Array(units).fill(unit), ...back];
  let bits = words.map((v, i) => v.toString(2).padStart(sizes[i], '0')).join('');
  const [first, size, last] = widths(b), {max, fixed} = sheets.payloadOf(b), out = [];
  const next = w => { const v = parseInt(bits.slice(0, w).padEnd(w, '0'), 2); bits = bits.slice(w); return v; };
  while (bits || !out.length) {
    const frame = first.map(next);
    let n = 0;
    do frame.push(next(size)); while (++n < max && (bits || fixed));
    out.push([...frame, ...last.map(() => 0)]);
  }
  return out;
}

class Half extends Code {
  constructor(sending) { super(); this.sending = sending; }
  e(...lines) {
    if (lines[0] === 'pull block') lines.splice(0, 2, `wait 1 flag ${READY} consume`, 'ld x, [{TNEW}]');
    else if (lines[0] === 'ld osr, [{HEAD0}]') lines.unshift(`evt sig ${1 << TAKEN}`);
    const at = lines.indexOf('push noblock');
    if (at >= 0) lines.splice(at, 1, ...this.sending ? [] : ['st isr, [x + 1023]', 'mov isr, null']);
    super.e(...lines);
  }
  words(name, values) {
    if (name === 'RXA' || name === 'RXB') super.words(name + 'FULL', [0]);
    super.words(name, values);
  }
}

function half(sheet, sending, inline = false, step = 1) {
  const m = new Compiler(sheet, inline, step), c = m.c = new Half(sending), paths = [];
  m.path = 0;
  if (sending) {
    m.sender();
    c.words('TNEW', [0]);
  } else {
    for (m.path of m.tree ? [0, 1] : [0]) {
      c.lines = [];
      c.data = [];
      paths.push(m.receiver());
    }
  }
  m.crcStep();
  m.parityStep();
  if (m.s.whiten) {
    const w = m.payload.bits, bits = sheets.white(m.s.whiten, w * m.most);
    c.words('WHITE', Array.from({length: m.most}, (_, i) => parseInt(bits.slice(i * w, i * w + w), 2)));
  }
  if (!sending) {
    for (const name of ['RXA', 'RXB']) c.words(name, new Array(m.users + m.most).fill(0));
    c.words('RCUR', [0]);
    c.words('RALT', [0]);
    paths.forEach(path => m.budget(path));
  }
  const mark = sending ? 'b_' : 'a_', names = new Set(c.lines.filter(l => l.endsWith(':')).map(l => l.slice(0, -1)));
  const lines = c.lines.map(l => (!l.startsWith(' ') || /^\s*(jmp|call)\b/.test(l)
    ? l.replace(/[A-Za-z_]\w*/g, x => names.has(x) && !KEEP.has(x) ? mark + x : x) : l)
    .replace(/\{(\w+)\}/g, (_, name) => `{${mark}${name}}`));
  return [m, lines, c.data.map(([name, values]) => [mark + name, values])];
}

function carrier(a, b) {
  const c = new Code(), [front, unit, back] = widths(b), {fixed} = sheets.payloadOf(b), [before, size, after] = widths(a);
  const others = before.length + after.length;
  const take = w => c.e('st x, [{GX}]', 'ld y, [{GSRC}]', 'ld x, [y++]', 'st y, [{GSRC}]', 'mov osr, ::x', `out null, ${32 - w}`,
                        'ld x, [{GX}]', `set y, ${w - 1}`, 'call g_move');
  c.label('carry');
  c.e('mov isr, null', 'set y, {b_TXIN}', 'st y, [{GDST}]');
  c.label('g_wait');
  c.e('ld y, [{GFULL}]', 'ld xy, [y + 0]', 'jmp !x, g_wait', 'st x, [{GSRC}]', 'sub y, x', ...others ? [`sub y, ${others}`] : [],
      'st y, [{GCNT}]', 'call g_fresh');
  before.forEach(take);
  c.label('g_units');
  take(size);
  c.e('ld y, [{GCNT}]', 'sub y, 1', 'st y, [{GCNT}]', 'jmp !z, g_units');
  after.forEach(take);
  c.label('g_end');
  c.e('ld y, [{GWIDTH}]', 'jmp x!=y, g_pad', 'ld y, [{GDST}]', 'cmp y, {b_TXIN}', 'jmp z, g_done');
  if (!fixed) c.e('cmp y, {PAY1}', 'jmp c, g_last');
  c.label('g_pad');
  c.e('in null, 1', 'jmp x--, g_pad', 'call g_unit', 'jmp g_end');
  if (!fixed) { c.label('g_last'); c.e('call g_send'); }
  c.label('g_done');
  c.e('ld y, [{GFULL}]', 'set x, 0', 'st x, [y + 0]', 'ld x, [{GNEXT}]', 'st y, [{GNEXT}]', 'st x, [{GFULL}]', 'jmp g_wait');
  c.label('g_move');
  c.e('in osr, 1', 'out null, 1', 'jmp x--, g_same', 'call g_unit');
  c.label('g_same');
  c.e('jmp y--, g_move', 'ret');
  c.label('g_unit');
  c.e('st y, [{GY}]', 'ld y, [{GDST}]', 'st isr, [y++]', 'mov isr, null', 'st y, [{GDST}]', 'cmp y, {PAYEND}', 'jmp z, g_send', 'jmp g_fresh2');
  c.label('g_fresh');
  c.e('st y, [{GY}]');
  c.label('g_fresh2');
  if (front.length) {
    c.e('ld y, [{GDST}]', 'cmp y, {PAY0}', 'jmp c, g_unit_b', 'ld x, [y + {FRONT}]', 'jmp g_new');
    c.label('g_unit_b');
  }
  c.e(`set x, ${unit - 1}`);
  c.label('g_new');
  c.e('st x, [{GWIDTH}]', 'ld y, [{GY}]', 'ret');
  c.label('g_send');
  c.e('ld y, [{GDST}]');
  if (back.length) c.e('set x, 0', ...back.map(() => 'st x, [y++]'), 'ld y, [{GDST}]');
  c.e('sub y, {PAY0}', 'st y, [{b_TNEW}]', `evt sig ${1 << READY}`, `wait 1 flag ${TAKEN} consume`, 'set y, {b_TXIN}', 'st y, [{GDST}]', 'jmp g_fresh2');
  for (const name of ['GSRC', 'GCNT', 'GDST', 'GWIDTH', 'GX', 'GY', 'GFULL', 'GNEXT']) c.words(name, [0]);
  c.words('GFRONT', front.map(w => w - 1));
  return [c.lines, c.data];
}

function join(a, b, inline, step) {
  const [ma, la, da] = half(a, false, inline, step), [mb, lb, db] = half(b, true), [lg, dg] = carrier(a, b);
  const lines = [...lb, ...la, ...lg], size = lines.filter(l => l.startsWith(' ')).length, places = {}, words = [];
  for (const [name, values] of [...db, ...da, ...dg]) { places[name] = size + words.length; words.push(...values); }
  if (size + words.length > 1024) throw new DoesNotFit(`memory: ${size + words.length} words`);
  places.PAY0 = places.b_TXIN + widths(b)[0].length;
  places.PAY1 = places.PAY0 + 1;
  places.PAYEND = places.PAY0 + sheets.payloadOf(b).max;
  places.FRONT = (places.GFRONT - places.b_TXIN + 1024) % 1024;
  const program = assemble('.program translator\n' + lines.join('\n').replace(/\{(\w+)\}/g, (_, name) => places[name]) + '\n')[0];
  for (const [name, value] of [['a_RCUR', 'a_RXA'], ['a_RALT', 'a_RXB'], ['GFULL', 'a_RXAFULL'], ['GNEXT', 'a_RXBFULL']]) words[places[name] - size] = places[value];
  const out = {words: [...program.words, ...words], code: size};
  const mine = (m, lane) => m.writes(out, {tx: 0, rx: 0}).filter(([address]) => address >> 6 === lane >> 6);
  out.writes = [...mb.writes(out, {tx: 0, rx: 0}).filter(([address]) => [0, 0x1100, 0x1114].includes(address)), ...mine(mb, 0x1200), ...mine(ma, 0x1280)];
  for (const [base, label] of [[0x1000, 'b_tx'], [0x1040, 'a_rx'], [0x1080, 'carry']]) {
    out.writes.push([base, configWords({base: program.labels[label], wrapBottom: 0, wrapTop: 0x3FF, sideCount: 0},
      {div: 256, outRight: label !== 'a_rx', inRight: false, autopull: false, autopush: false, pullBits: 32, pushBits: 32, sideBase: 0, outBase: 0, inBase: 0})]);
  }
  out.writes.push([0x1088, [1]], [0x1048, [1]], [0x1008, [1]]);
  return out;
}

export function build(a, b) {
  const c = new Compiler(a), tries = [[false, 1]];
  if (!c.native) for (let n = 1; n < 9; n++) if (n === 1 || !c.tree && n * c.n <= 8) tries.push([true, n]);
  let why;
  for (const [inline, step] of tries) {
    try { return join(a, b, inline, step); } catch (e) {
      if (!(e instanceof DoesNotFit)) throw e;
      if (!why || e.message.startsWith('speed')) why = e;
    }
  }
  throw why;
}

// One frame of A on ui[0], and what the chip says on uo[0] until it has said the frames
export function run(Bench, a, b, built, words, progress) {
  const {chips} = sheets.send(a, words), said = carried(a, b, words), chip = CLOCK / a.chip_rate, edges = [];
  let clock = 0, level = null, begin = Infinity;
  const bench = new Bench(progress, out => {
    if ((out & 1) !== level) edges.push([clock, level = out & 1]);
    const at = Math.floor((clock++ - begin) / chip);
    return at >= 0 && at < chips.length ? Number(chips[at]) : a.idle;
  });
  bench.stage = 'Loading the program';
  bench.pins = a.idle;
  bench.hold(128, 20);
  for (const [address, w] of built.writes) bench.write(address, w);
  bench.idle(200);
  edges.splice(0, edges.length, [clock, level]);
  begin = clock + Math.ceil(20 * chip);
  bench.stage = 'Translating';
  const slow = CLOCK / b.chip_rate, end = begin + chips.length * chip;
  const time = said.reduce((sum, f) => sum + (sheets.send(b, f).chips.length + b.gap + 20) * slow + 3000 * (f.length + 8), 0);
  while (clock < end + time) bench.idle(Math.ceil(slow));
  return {edges, begin, end, clock, chip: slow, said};
}
