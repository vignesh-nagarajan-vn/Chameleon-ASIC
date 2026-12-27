// The board runs here, so that the page stays quick. See board/board.mjs.
import * as rp2040js from './rp2040js.mjs';
import {createChip} from './chip.mjs';
import {DEVICES, Reader} from './header.mjs';
import {Board, uiOf, uoOf, uioOf} from './board.mjs';

const fetched = Promise.all([
  fetch('rom.bin').then(r => { if (!r.ok) throw Error('rom.bin: ' + r.status); return r.arrayBuffer(); }),
  fetch('flash.gz').then(r => {
    if (!r.ok) throw Error('flash.gz: ' + r.status);
    return new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
  }),
]);
const EDGES = 1 << 18;                                  // the last changes of the pins that are kept
const times = new Float64Array(EDGES), levels = new Int32Array(EDGES);
let device = null, count = 0, board, chip, broken = null, pending = '', busy = false, epoch = 0;
const decoder = new TextDecoder();

async function start() {
  const [rom, flash] = await fetched;
  chip = createChip();
  count = 0;
  board = new Board({
    rp2040js, chip, bootrom: new Uint8Array(rom), firmware: new Uint8Array(0),
    serial: bytes => { pending += decoder.decode(bytes, {stream: true}); },
    moved: (when, now) => { times[count % EDGES] = when; levels[count % EDGES] = now; count++; },
  });
  board.mcu.flash.set(new Uint8Array(flash));
  if (broken) board.stick(...broken);
}

// Time never runs faster than on a real board while nothing is going on.
let from = 0, base = 0;
function anchor() { from = performance.now(); base = board.now; }

let shown = 0, lastReal = 0, lastSimulated = 0;
function turn() {
  const began = performance.now();
  if (!busy && board.now - base > (began - from) * 1e6) { setTimeout(turn, 8); report(began); return; }
  if (!busy && (began - from) * 1e6 - (board.now - base) > 2e8) anchor();      // the tab slept
  do board.run(5e5); while (performance.now() - began < 24);
  report(performance.now());
  later.port2.postMessage(0);
}
const later = new MessageChannel();
later.port1.onmessage = turn;

function report(now) {
  if (pending) { postMessage({serial: pending}); pending = ''; }
  if (now - shown < 60) return;
  shown = now;
  let speed = 0;
  if (now - lastReal > 1000) {
    speed = (board.now - lastSimulated) / 1e6 / (now - lastReal);
    lastReal = now; lastSimulated = board.now;
  }
  postMessage({state: {
    now: board.now, levels: board.levels, selected: board.selected, speed,
    lights: device?.lights, frames: device?.frames, clock: board.period ? 1e9 / board.period : 0, clocks: board.projectClocks, skipped: chip.skipped, epoch}});
}

// The level of every pin in each column of the picture: a bit in low[k] if it was 0 at some
// time in it, in high[k] if it was 1.
function picture({end, span, width}) {
  const low = new Int32Array(width), high = new Int32Array(width), start = end - span;
  const first = Math.max(0, count - EDGES);
  let a = first, b = count;
  while (a < b) { const m = a + b >> 1; if (times[m % EDGES] <= start) a = m + 1; else b = m; }
  let level = a > first ? levels[(a - 1) % EDGES] : count ? levels[first % EDGES] : board.levels, at = a;
  for (let k = 0; k < width; k++) {
    high[k] = level; low[k] = ~level;
    const until = start + (k + 1) * span / width;
    while (at < count && times[at % EDGES] < until) {
      level = levels[at % EDGES]; at++;
      high[k] |= level; low[k] |= ~level;
    }
  }
  return {low, high, end, span, oldest: first < count ? times[first % EDGES] : 0};
}

// The last moment in which a pin moved twice within 0.2 ms: the end of the last byte on it.
function lastByte(gpio) {
  let later = Infinity;
  for (let k = count - 1; k > Math.max(0, count - EDGES + 1); k--) {
    if (!((levels[k % EDGES] ^ levels[(k - 1) % EDGES]) >> gpio & 1)) continue;
    if (later - times[k % EDGES] < 2e5) return later;
    later = times[k % EDGES];
  }
  return null;
}

// The last 40 changes of a pin, or fewer: where they end and how long they took.
function lastMoves(gpio) {
  let end = null, begin = null;
  for (let k = count - 1, n = 0; k > Math.max(0, count - EDGES + 1) && n < 40; k--) {
    if (!((levels[k % EDGES] ^ levels[(k - 1) % EDGES]) >> gpio & 1)) continue;
    end ??= times[k % EDGES];
    begin = times[k % EDGES];
    n++;
  }
  return end === null ? null : {end, span: end - begin};
}

onmessage = async ({data}) => {
  try {
    if (data.start) { await start(); anchor(); postMessage({ready: true}); turn(); }
    else if (data.type !== undefined) board.type(data.type);
    else if (data.busy !== undefined) { busy = data.busy; anchor(); }
    else if (data.last !== undefined) postMessage({byte: lastByte(data.last)});
    else if (data.busiest !== undefined) postMessage({moved: lastMoves(data.busiest)});
    else if (data.attach !== undefined) board.attach(device = data.attach ? new DEVICES[data.attach]() : null);
    else if (data.reader !== undefined) board.attach(device = new Reader(await import(`./p/${data.reader}.mjs`)));
    else if (data.celsius !== undefined) { if (device) device.celsius = data.celsius; }
    else if (data.look) postMessage({picture: picture(data.look)});
    else if (data.stick) {
      if (broken) board?.stick(broken[0], null);
      broken = data.stick[0] ? data.stick : null;
      if (broken) board?.stick(...broken);
    }
  } catch (error) { postMessage({error: String(error)}); }
};
