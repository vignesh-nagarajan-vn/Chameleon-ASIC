// The silent film: from a wrong byte to its line in under a minute, in large
// text for a phone. It needs no voice. draw(t) paints second t from nothing.
// The helpers come from film.js. RUN is the recorded run (scripts/video/minute.cjs
// collects it from scripts/figures/wire_code.json, the C source and the
// transcript of the demo), so no level, value, line or call is typed here.
/* global RUN, C, g, canvas, clamp, ease, lerp, alpha, text, box, line, mixed, chip */
const X = 72, WIDE = canvas.width - 2 * X, TALL = canvas.height, MID = canvas.width / 2;
const INK = '#f1f5fb', QUIET = '#a9b8cd';
const MONO_ = { mono: true };
const at = (t, d = .5) => s => ease((s - t) / d);

function head(first, second, s, from, late = 0) {
  alpha(at(from)(s), () => mixed(first, X, 158, 62, { weight: 700 }));
  if (second) alpha(at(from + late)(s), () => mixed(second, X, 228, 44));
}
const bits = RUN.bits.map(([, bit]) => bit), value = parseInt(bits.join(''), 2);
const name = place => place.split(':')[0], number = place => +place.split(':')[1];

// 1. The question
function question(s) {
  const wrong = at(3.2)(s), y = 430;
  head([['The alarm limit should be ', INK], [String(RUN.limit), C.data], ['.', INK]], [['A thermostat keeps it in a memory chip.', QUIET]], s, 0, .7);
  alpha(at(.5)(s), () => {
    line([[X + 400, y], [canvas.width - X - 400, y]], C.edge, 6);
    for (const [x, title, color] of [[X, 'Thermostat', C.data], [canvas.width - X - 400, 'Memory chip', C.clock]]) {
      box(x, y - 120, 400, 240, { edge: color, line: 4 });
      text(title, x + 200, y + 16, 52, INK, { align: 'center', weight: 600 });
    }
    const k = clamp((s - 2.4) / 1.1);
    if (k > 0) {
      const x = lerp(canvas.width - X - 470, X + 470, ease(k));
      box(x - 56, y - 46, 112, 92, { fill: C.wrong, edge: null, r: 14 });
      text(value, x, y + 19, 56, '#1a0d03', { align: 'center', weight: 700 });
    }
  });
  alpha(wrong, () => mixed([['One day the memory answers ', INK], [String(value), C.wrong], ['.', INK]], MID, 660, 56, { align: 'center', weight: 600 }));
  alpha(at(4.9)(s), () => text('Which line of code wrote it?', MID, 742, 56, C.wrong, { align: 'center', weight: 700 }));
}

// 2. The wire, as recorded, and the clock that the chip holds
function wire(s) {
  const from = 1, run = 3.4, held = at(from + run)(s), left = X + 126, right = canvas.width - X, room = 262;
  const last = RUN.wires[0].at(-1)[0], scale = (right - room - left) / last;
  const upto = clamp((s - from) / run) * last;
  alpha(1 - held, () => head([['Chameleon sits on that wire.', INK]], [['This is the byte, as the chip saw it.', QUIET]], s, 0, .4));
  alpha(held, () => { mixed([['It holds the clock down.', C.wrong]], X, 158, 62, { weight: 700 }); mixed([['Both sides have to wait.', INK]], X, 228, 44); });
  alpha(held, () => { g.fillStyle = 'rgba(255,145,71,.17)'; g.fillRect(right - room, 290, room, 380); });
  for (const [title, edges, top, color] of [['Data', RUN.wires[1], 376, C.data], ['Clock', RUN.wires[0], 540, C.clock]]) {
    text(title, X, top + 62, 40, color, { weight: 600 });
    const y = level => top + (level ? 0 : 92), path = [[left, y(edges[0][1])]];
    let level = edges[0][1];
    for (const [clock, now] of edges.slice(1)) {
      if (clock > upto) break;
      path.push([left + clock * scale, y(level)], [left + clock * scale, y(now)]);
      level = now;
    }
    path.push([left + upto * scale + (title === 'Clock' ? held * room : 0), y(level)]);
    line(path, color, 5);
  }
  for (const [clock, bit] of RUN.bits) if (upto > clock) text(bit, left + (clock + 172) * scale, 344, 48, INK, { align: 'center', mono: true, weight: 700 });
  alpha(at(.5)(s), () => chip(right - room / 2, 392, 132, { glow: 0, color: held > .5 ? C.wrong : C.chip }));
  alpha(held, () => {
    text(`${Math.round(RUN.held / 60e3)} ms`, right - room / 2, 548, 58, C.wrong, { align: 'center', weight: 700 });
    text('on hold', right - room / 2, 598, 40, C.wrong, { align: 'center' });
  });
  alpha(at(from + run - .3)(s), () => mixed([[`${bits.join(' ')} is `, QUIET], [String(value), C.wrong], [', still on the wire', QUIET]], X, 750, 46));
}

// 3 and 4. GDB: the call stack now, and the one from the past
function stack(s, n, command, first, second) {
  head(first, second, s, 0, .5);
  const frames = RUN.stacks[n].slice(2), size = 40, top = 268;
  alpha(at(.5)(s), () => {
    box(X, top, WIDE, 500, { r: 18, fill: '#0c1322', line: 3 });
    mixed([['(gdb) ', C.faint], [command.slice(0, Math.round(command.length * clamp((s - .9) / .8))), INK]], X + 34, top + 66, size, MONO_);
  });
  const said = n ? 1.9 : 1.8;
  if (n) alpha(at(said)(s), () => mixed([['The limit was ', QUIET], [RUN.before, C.data], [', and becomes ', QUIET], [RUN.after, C.wrong]], X + 34, top + 134, 42));
  frames.forEach(([call, place], k) => {
    const y = top + (n ? 208 : 152) + k * (n ? 74 : 84), mine = call === RUN.answer[n][0];
    alpha(at(said + (n ? .7 : 0) + k * .22)(s), () => {
      const lit = mine ? at(said + (n ? 2.1 : 1.5))(s) : 0, color = n ? C.data : C.wrong;
      if (mine) alpha(lit, () => box(X + 14, y - 47, WIDE - 28, 68, { r: 10, fill: n ? '#123c40' : '#47301f', edge: color, line: 3 }));
      text(call, X + 34, y, size, lit > .5 ? '#fff' : QUIET, { mono: true, weight: lit > .5 ? 700 : 400 });
      text(place, canvas.width - X - 34, y, size, lit > .5 ? color : QUIET, { mono: true, align: 'right', weight: lit > .5 ? 700 : 400 });
    });
  });
}

// 5. The line
function found(s) {
  const [, place] = RUN.answer[1], n = number(place), rows = RUN.source.filter(([k, code]) => k >= n - 1 && k <= n + 1 || code.startsWith(`#define ROOM_FOR(n) ((n) <=`));
  head([[`Line ${n} wrote the `, INK], [String(value), C.wrong], ['.', INK]], [[`${name(place)}, in ${RUN.answer[1][0]}()`, QUIET]], s, 0, .4);
  alpha(at(.4)(s), () => {
    box(X - 26, 278, WIDE + 52, 304, { r: 18, fill: '#0c1322', line: 3 });
    rows.forEach(([k, code], i) => {
      const y = 346 + i * 66, hot = k === n;
      if (hot) alpha(at(.9)(s), () => box(X - 14, y - 46, WIDE + 28, 64, { r: 10, fill: '#123c40', edge: C.data, line: 3 }));
      text(k, X + 44, y, 34, hot ? C.data : C.faint, { mono: true, align: 'right' });
      text(code, X + 60, y, 34, hot ? '#fff' : '#8496b0', MONO_);
    });
  });
  alpha(at(2.2)(s), () => mixed([[`entries is ${RUN.entries}`, C.wrong], [': a third reading,', INK]], X, 674, 50, { weight: 600 }));
  alpha(at(2.2)(s), () => mixed([['in a log for two. ', INK], ['Behind it sits the limit.', C.wrong]], X, 740, 50, { weight: 600 }));
}

// 6. What the chip is
function what(s) {
  alpha(at(0)(s), () => { chip(X + 105, 190, 190, { glow: 0 }); text('Chameleon', X + 262, 184, 92, INK, { weight: 700 }); text('a protocol emulator', X + 266, 246, 46, C.data, { weight: 600 }); });
  alpha(at(.8)(s), () => { text('Load a small program into this chip,', X, 380, 50, INK); text('and its pins speak a new protocol.', X, 444, 50, INK); });
  alpha(at(2.8)(s), () => text('The debugger you saw is two such programs.', X, 538, 48, C.data));
  alpha(at(4.8)(s), () => {
    text('The hardware was frozen.', X, 658, 50, C.ice, { weight: 600 });
    mixed([['Then it learned ', INK], [`${RUN.learned} protocols`, C.good], [' I did not pick.', INK]], X, 724, 50, { weight: 600 });
  });
}

const [NOW, PAST] = [0, 1];
const TITLES = {
  [NOW]: [[['GDB shows who asked for the 21.', INK]], [['The chip has halted the processor, too.', QUIET]]],
  [PAST]: [[['GDB goes back to the write.', INK]], [['The host kept each one, with its call stack.', QUIET]]],
};
const PARTS = [[7.6, question], [9, wire], [8, s => stack(s, NOW, 'backtrace', ...TITLES[NOW])],
  [9, s => stack(s, PAST, 'reverse-continue', ...TITLES[PAST])], [8.4, found], [10, what]];
const LENGTH = PARTS.reduce((sum, [d]) => sum + d, 0);

function draw_(t) {
  g.globalAlpha = 1; g.shadowBlur = 0; g.fillStyle = C.bg; g.fillRect(0, 0, canvas.width, TALL);
  let start = 0;
  PARTS.forEach(([d, body], k) => {
    const s = t - start, w = (WIDE - 5 * 12) / 6;
    g.fillStyle = C.edge; g.fillRect(X + k * (w + 12), 48, w, 8);
    if (s > 0) { g.fillStyle = C.data; g.fillRect(X + k * (w + 12), 48, w * clamp(s / d), 8); }
    if (s >= 0 && s < d) alpha(k === PARTS.length - 1 ? 1 : 1 - ease((s - d + .3) / .3), () => body(s));
    start += d;
  });
  text(t < LENGTH - PARTS.at(-1)[0] ? 'Recorded from the chip in simulation' : 'This film is simulation. The design also runs on FPGA boards', X, TALL - 30, 38, '#8a9bb4');
}
window.LENGTH = LENGTH;
window.frame = (t, quality = .95, type = 'jpeg') => { draw_(Math.min(t, LENGTH - .001)); return canvas.toDataURL(`image/${type}`, quality).split(',')[1]; };
