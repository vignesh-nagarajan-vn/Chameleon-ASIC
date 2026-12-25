// What a visitor's program needs besides its source: settings, TX words, input
// pins and extra registers. Parsing and limits, and the link that carries all
// of it. No chip import: the page loads this, the worker and Node use it too.

export const HZ = 60_000_000;
export const LIMITS = {us: 5000, tx: 256, bits: 4096, writes: 64, source: 100_000, link: 60_000};
export const PINS = [0, 1, 2, 3, 4, 5, 6, 7];

export const DEFAULTS = {
  source: '', program: 0, tx: '', inputs: [], pull: 1, us: 200, writes: '',
  settings: {div: 0x100, outRight: true, inRight: true, autopull: false, autopush: false,
             pullBits: 32, pushBits: 32, sideBase: 0, outBase: 0, inBase: 0},
  decode: {kind: 'none', pin: 0, baud: 250_000, parity: 'none', msb: false,
           sck: 0, data: 1, cs: 3, mode: 0, unit: 1},
};

const inRange = (v, low, high) => Number.isFinite(v) && v >= low && v <= high;
const whole = text => /^(0x[0-9a-f_]+|0b[01_]+|\d[\d_]*)$/i.test(text) ? Number(text.replaceAll('_', '')) : NaN;

// "0x48 73 'Hi'" as FIFO words. Text gives one word for each character.
export function parseWords(text, limit = LIMITS.tx) {
  const out = [], quotes = /"([^"]*)"|'([^']*)'/g;
  if (/["']/.test(text.replace(quotes, ' '))) throw Error('TX words: a quote is not closed.');
  for (const [, double, single, plain] of text.matchAll(/"([^"]*)"|'([^']*)'|([^\s,"']+)/g)) {
    if (plain === undefined) {
      for (const c of double ?? single) {
        if (c.length > 1 || c.charCodeAt(0) > 255) throw Error(`TX words: "${c}" is not a one-byte character.`);
        out.push(c.charCodeAt(0));
      }
      continue;
    }
    const v = whole(plain);
    if (!inRange(v, 0, 0xFFFFFFFF)) throw Error(`TX words: "${plain}" is not a number from 0 to 0xFFFFFFFF.`);
    out.push(v);
  }
  if (out.length > limit) throw Error(`TX words: ${out.length} words, and this page sends at most ${limit}.`);
  return out;
}

// One "address value" pair on a line, for registers this page has no field for.
export function parseWrites(text) {
  const out = [];
  text.split('\n').forEach((raw, k) => {
    const line = raw.replace(/(;|\/\/).*/, '').trim();
    if (!line) return;
    const [address, value, more] = line.split(/[\s=,]+/), a = whole(address), v = whole(value ?? '');
    if (more !== undefined || !inRange(a, 0, 0xFFFF) || !inRange(v, 0, 0xFFFFFFFF)) {
      throw Error(`Other registers, line ${k + 1}: write an address and a value, such as 0x1280 0x3C00.`);
    }
    out.push([a, v]);
  });
  if (out.length > LIMITS.writes) throw Error(`Other registers: at most ${LIMITS.writes} writes.`);
  return out;
}

// What drives an input pin, as {pin, bits, clocks, repeat} or {pin, wire}. A
// bit is 0, 1 or 2 for released.
export function parseInput({pin, kind, value, rate, repeat}) {
  const name = `Input pin ${pin}`;
  if (!PINS.includes(pin)) throw Error('Input pins are 0 to 7.');
  if (kind === 'wire') {
    const wire = whole(String(value).trim());
    if (!PINS.includes(wire) || wire === pin) throw Error(`${name}: enter the number of another pin, 0 to 7.`);
    return {pin, wire};
  }
  let bits, clocks;
  if (kind === 'uart') {
    if (!inRange(rate, 300, 3_750_000)) throw Error(`${name}: the baud rate is from 300 to 3,750,000.`);
    const bytes = parseWords(value);
    if (!bytes.length) throw Error(`${name}: enter the bytes to send, such as "Hi" or 0x55.`);
    if (bytes.some(b => b > 255)) throw Error(`${name}: a UART byte is at most 0xFF.`);
    bits = [1, ...bytes.flatMap(b => [0, ...[0, 1, 2, 3, 4, 5, 6, 7].map(k => b >> k & 1), 1])];
    clocks = HZ / rate;
  } else if (kind === 'bits') {
    if (!inRange(rate, .05, LIMITS.us)) throw Error(`${name}: one bit lasts from 0.05 to ${LIMITS.us} µs.`);
    const text = String(value).replace(/[\s_]/g, '').toLowerCase();
    if (!/^[01z]+$/.test(text)) throw Error(`${name}: enter 0, 1 and z (released), such as 1 0110 z.`);
    bits = [...text].map(c => '01z'.indexOf(c));
    clocks = rate * HZ / 1e6;
  } else throw Error(`${name}: unknown kind of signal.`);
  if (bits.length > LIMITS.bits) throw Error(`${name}: at most ${LIMITS.bits} bits.`);
  return {pin, bits, clocks, repeat: kind === 'bits' && !!repeat};
}

// Everything the worker needs, from what the visitor entered and the assembled
// programs. Throws with a sentence for the visitor.
export function makeJob(state, programs, configWords) {
  if (!programs.length) throw Error('There is no program yet. It starts with a line such as .program mine');
  const program = programs[state.program] ?? programs[0], s = state.settings;
  if (!inRange(s.div, 0x100, 0xFFFFFF)) throw Error('The clock divider is from 1 to 65,535.996.');
  if (!inRange(state.us, 1, LIMITS.us)) throw Error(`The run time is from 1 to ${LIMITS.us.toLocaleString('en-US')} µs.`);
  const inputs = state.inputs.map(parseInput), used = inputs.map(i => i.pin);
  const twice = used.find((p, k) => used.indexOf(p) !== k);
  if (twice !== undefined) throw Error(`Input pin ${twice} has two signals. Remove one.`);
  return {
    words: programs.flatMap(p => p.words), config: configWords(program, s), base: program.base,
    lines: programs.flatMap(p => p.srcLines), size: program.words.length,
    autopull: s.autopull, tx: parseWords(state.tx), inputs, pull: state.pull ? 1 : 0,
    clocks: Math.round(state.us * HZ / 1e6), writes: parseWrites(state.writes),
  };
}

// A state from anywhere (a link, an example) with every field present and of
// the right type. Values out of range fall back to the default.
export function tidy(raw) {
  const r = raw && typeof raw === 'object' ? raw : {}, d = DEFAULTS;
  const text = (v, max) => typeof v === 'string' ? v.slice(0, max) : '';
  const number = (v, low, high, other) => typeof v === 'number' && inRange(v, low, high) ? v : other;
  const one = (v, list, other) => list.includes(v) ? v : other;
  const s = r.settings && typeof r.settings === 'object' ? r.settings : {};
  const c = r.decode && typeof r.decode === 'object' ? r.decode : {};
  const flag = (o, k, other) => typeof o[k] === 'boolean' ? o[k] : other[k];
  const pin = (o, k, other) => one(o[k], PINS, other[k]);
  const settings = {div: Math.round(number(s.div, 0x100, 0xFFFFFF, d.settings.div))};
  for (const k of ['outRight', 'inRight', 'autopull', 'autopush']) settings[k] = flag(s, k, d.settings);
  for (const k of ['pullBits', 'pushBits']) settings[k] = one(s[k], [8, 16, 32], 32);
  for (const k of ['sideBase', 'outBase', 'inBase']) settings[k] = pin(s, k, d.settings);
  return {
    source: text(r.source, LIMITS.source), program: Math.floor(number(r.program, 0, 1023, 0)),
    tx: text(r.tx, 4000), writes: text(r.writes, 4000), pull: r.pull === 0 ? 0 : 1,
    us: number(r.us, 1, LIMITS.us, d.us), settings,
    inputs: (Array.isArray(r.inputs) ? r.inputs : []).slice(0, 8).filter(i => i && typeof i === 'object').map(i => ({
      pin: one(i.pin, PINS, 0), kind: one(i.kind, ['bits', 'uart', 'wire'], 'bits'), value: text(i.value, 5000),
      rate: number(i.rate, .05, 3_750_000, 1), repeat: i.repeat === true})),
    decode: {kind: one(c.kind, ['none', 'uart', 'spi', 'pulses'], 'none'), baud: number(c.baud, 300, 7_500_000, d.decode.baud),
             parity: one(c.parity, ['none', 'even', 'odd'], 'none'), msb: flag(c, 'msb', d.decode),
             pin: pin(c, 'pin', d.decode), sck: pin(c, 'sck', d.decode), data: pin(c, 'data', d.decode),
             cs: one(c.cs, [-1, ...PINS], d.decode.cs), mode: one(c.mode, [0, 1, 2, 3], 0),
             unit: number(c.unit, 1, 1000, 1)},
  };
}

// The link: the state as JSON, deflated, in base64url. "1" is the version.
const pipe = async (bytes, stream) =>
  new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(stream)).arrayBuffer());

export async function toFragment(state) {
  const packed = await pipe(new TextEncoder().encode(JSON.stringify(state)), new CompressionStream('deflate-raw'));
  let text = '';
  for (const b of packed) text += String.fromCharCode(b);
  return 'try=1.' + btoa(text).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '');
}

export async function fromFragment(hash) {
  const [, data] = /^#?try=1\.([\w-]+)$/.exec(hash) ?? [];
  if (!data) throw Error('This link is not complete, or it is from another version of the page.');
  if (data.length > LIMITS.link) throw Error('This link is too long.');
  try {
    const packed = Uint8Array.from(atob(data.replaceAll('-', '+').replaceAll('_', '/')), c => c.charCodeAt(0));
    // Stop early: a short link can unpack to a very long text.
    const reader = new Blob([packed]).stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader();
    const parts = [];
    for (let size = 0, r; !(r = await reader.read()).done;) {
      size += r.value.length;
      if (size > 8 * LIMITS.source) { reader.cancel().catch(() => {}); throw Error('too long'); }
      parts.push(r.value);
    }
    const raw = JSON.parse(await new Blob(parts).text());
    if (typeof raw?.source !== 'string') throw Error('no source');
    return tidy(raw);
  } catch {
    throw Error('This link is damaged. A character may be missing at its end.');
  }
}
