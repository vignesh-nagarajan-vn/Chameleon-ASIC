// The film of SCRIPT.md, drawn on one canvas. draw(t) paints the picture of
// second t from nothing, so frames can be rendered in any order and twice the
// same. Each scene gets its own clock and the start of each spoken sentence
// (`at`), so the pictures follow the voice. Data: data.json (film_data.py).
/* global DATA, TIMING, IMAGES, SITE */
const W = 1920, H = 1080;
const canvas = document.getElementById('film'), g = canvas.getContext('2d');
const C = {
  bg: '#0a0f1a', panel: '#111a2b', edge: '#24324a', text: '#e9eff8', soft: '#8fa0b8', faint: '#4a5a73',
  data: '#2dd4bf', clock: '#7aa7ff', wrong: '#ff9147', good: '#4ade80', ice: '#a5dcff', chip: '#a78bfa', bad: '#fb7185',
};
const SANS = '"Segoe UI Variable Display","Segoe UI",sans-serif', MONO = 'Consolas,monospace';

// Time and shape
const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const ease = x => { x = clamp(x); return x * x * (3 - 2 * x); };
const out = x => 1 - Math.pow(1 - clamp(x), 3);
const lerp = (a, b, x) => a + (b - a) * x;
const rand = n => { const x = Math.sin(n * 127.1 + 11.7) * 43758.5453; return x - Math.floor(x); };

function alpha(a, body) { if (a <= .003) return; const was = g.globalAlpha; g.globalAlpha = was * clamp(a); body(); g.globalAlpha = was; }
function text(s, x, y, size, color = C.text, o = {}) {
  g.font = `${o.weight || 400} ${size}px ${o.mono ? MONO : SANS}`;
  g.textAlign = o.align || 'left'; g.textBaseline = 'alphabetic'; g.fillStyle = color;
  g.fillText(s, x, y);
}
const width = (s, size, o = {}) => { g.font = `${o.weight || 400} ${size}px ${o.mono ? MONO : SANS}`; return g.measureText(s).width; };
function box(x, y, w, h, o = {}) {
  g.beginPath(); g.roundRect(x, y, w, h, o.r ?? 16);
  if (o.fill !== null) { g.fillStyle = o.fill || C.panel; g.fill(); }
  if (o.edge !== null) { g.strokeStyle = o.edge || C.edge; g.lineWidth = o.line || 2; g.stroke(); }
}
function line(points, color, w = 3, glow = 0) {
  if (points.length < 2) return;
  const path = () => { g.beginPath(); points.forEach(([x, y], i) => i ? g.lineTo(x, y) : g.moveTo(x, y)); };
  g.lineJoin = 'round'; g.lineCap = 'round'; g.strokeStyle = color;
  if (glow) { alpha(.16, () => { path(); g.lineWidth = w + glow; g.stroke(); }); alpha(.22, () => { path(); g.lineWidth = w + glow / 2.4; g.stroke(); }); }
  path(); g.lineWidth = w; g.stroke();
}
// A logic wave [[0..1, level]...] in a box, drawn up to `upto`
function wave(list, x, y, w, h, color, upto = 1, o = {}) {
  const pts = []; let level = list[0][1];
  pts.push([x, y + (level ? 0 : h)]);
  for (const [t, v] of list) {
    if (t > upto) break;
    pts.push([x + t * w, y + (level ? 0 : h)], [x + t * w, y + (v ? 0 : h)]); level = v;
  }
  pts.push([x + clamp(upto) * w, y + (level ? 0 : h)]);
  line(pts, color, o.line || 3, o.glow ?? 9);
  if (upto > 0 && upto < 1 && o.head !== false) { g.fillStyle = '#fff'; g.beginPath(); g.arc(...pts[pts.length - 1], (o.line || 3) * 1.5, 0, 7); g.fill(); }
}
function arrow(x1, y1, x2, y2, color, p = 1, w = 3) {
  const x = lerp(x1, x2, p), y = lerp(y1, y2, p), a = Math.atan2(y2 - y1, x2 - x1);
  if (p <= .01) return;
  line([[x1, y1], [x, y]], color, w);
  g.fillStyle = color; g.beginPath(); g.moveTo(x + 12 * Math.cos(a), y + 12 * Math.sin(a));
  for (const s of [2.5, -2.5]) g.lineTo(x + 13 * Math.cos(a + s), y + 13 * Math.sin(a + s));
  g.fill();
}
const typed = (s, p) => s.slice(0, Math.round(s.length * clamp(p)));
function big(s, y, a, size = 84, color = C.text) { alpha(a, () => text(s, W / 2, y + (1 - a) * 22, size, color, { align: 'center', weight: 600 })); }
// Text of several colors in one line: [[string, color]...]
function mixed(parts, x, y, size, o = {}) {
  const all = parts.reduce((n, [s]) => n + width(s, size, o), 0);
  let at = o.align === 'center' ? x - all / 2 : x;
  for (const [s, c] of parts) { text(s, at, y, size, c, { ...o, align: 'left' }); at += width(s, size, o); }
}

// The chip: a package with pins, the same wherever it appears
function chip(x, y, s, o = {}) {
  const color = o.color || C.chip;
  g.save(); g.translate(x, y);
  g.strokeStyle = color; g.lineWidth = 4; g.lineCap = 'butt';
  for (let i = 0; i < 6; i++) {
    const p = (i - 2.5) * s * .145;
    g.beginPath(); g.moveTo(-s * .5, p); g.lineTo(-s * .59, p); g.moveTo(s * .5, p); g.lineTo(s * .59, p);
    g.moveTo(p, -s * .5); g.lineTo(p, -s * .59); g.moveTo(p, s * .5); g.lineTo(p, s * .59); g.stroke();
  }
  g.shadowColor = color; g.shadowBlur = o.glow ?? 34;
  box(-s / 2, -s / 2, s, s, { r: s * .09, fill: '#141b31', edge: color, line: 4 });
  g.shadowBlur = 0;
  if (o.logo !== false) {
    const k = s * .5, im = IMAGES.logo;
    g.drawImage(im, -k / 2, -k / 2 - (o.label ? s * .07 : 0), k, k * im.height / im.width);
  }
  if (o.label) text(o.label, 0, s * .36, s * .115, C.text, { align: 'center', weight: 600 });
  g.restore();
}
function node(x, y, w, h, title, sub, color, a = 1) {
  alpha(a, () => {
    box(x - w / 2, y - h / 2, w, h, { edge: color, line: 2.5 });
    text(title, x, y + (sub ? -2 : 11), 32, C.text, { align: 'center', weight: 600 });
    if (sub) text(sub, x, y + 32, 22, C.soft, { align: 'center' });
  });
}
// A window with lines of text. `shown` is the count of visible lines
function terminal(x, y, w, h, title, lines, shown, size = 24, o = {}) {
  box(x, y, w, h, { r: 14, fill: '#0c1322' });
  g.fillStyle = '#17223a'; g.beginPath(); g.roundRect(x + 1, y + 1, w - 2, 46, [13, 13, 0, 0]); g.fill();
  text(title, x + 22, y + 32, 21, C.soft);
  g.save(); g.beginPath(); g.rect(x, y + 48, w, h - 50); g.clip();
  lines.forEach((l, i) => {
    const p = clamp(shown - i); if (!p) return;
    const [s, c] = Array.isArray(l) ? l : [l, C.text];
    text(o.type ? typed(s, p) : s, x + 24, y + 88 + i * size * 1.5, size, c, { mono: true });
  });
  g.restore();
}
function backdrop(t) {
  g.fillStyle = C.bg; g.fillRect(0, 0, W, H);
  const light = g.createRadialGradient(W * .5, H * .38, 60, W * .5, H * .45, 1150);
  light.addColorStop(0, '#15213a'); light.addColorStop(1, C.bg);
  g.fillStyle = light; g.fillRect(0, 0, W, H);
  g.fillStyle = 'rgba(140,165,205,.075)';
  const d = (t * 5) % 48;
  for (let x = -d; x < W; x += 48) for (let y = 12; y < H; y += 48) g.fillRect(x, y, 2, 2);
}
function source(s, a = 1) { alpha(a * .95, () => text(s, 60, H - 34, 23, '#7d8ea8')); }

// I2C: the byte 21 with its clock
const BITS = [0, 0, 0, 1, 0, 1, 0, 1];
const SDA = [[0, 0], ...BITS.map((b, i) => [(i + .02) / 9, b]), [8.02 / 9, 0]].filter((p, i, all) => !i || p[1] !== all[i - 1][1]);
const SCL = [[0, 0], ...BITS.flatMap((_, i) => [[(i + .32) / 9, 1], [(i + .72) / 9, 0]])];
const CODE = [
  [28, 'if (ROOM_FOR(entries)) {'], [30, '    i2c_write_register(EEPROM, LOG + entries, degrees);'], [31, '    entries++;'], [0, ''],
  [35, 'static void update_alarm(void)'], [37, '    alarm_at = i2c_read_register(EEPROM, LIMIT);'],
];

// The layout picture without the white margin around it
let dieAt;
function dieBox() {
  if (dieAt) return dieAt;
  const im = IMAGES.die, k = 960 / im.width, c = new OffscreenCanvas(960, Math.round(im.height * k)), d = c.getContext('2d');
  d.drawImage(im, 0, 0, c.width, c.height);
  const px = d.getImageData(0, 0, c.width, c.height).data, dark = (x, y) => { const i = (y * c.width + x) * 4; return px[i] + px[i + 1] + px[i + 2] < 660; };
  const cols = [], rows = [];
  for (let x = 0; x < c.width; x++) { let n = 0; for (let y = 0; y < c.height; y++) n += dark(x, y); if (n > c.height * .3) cols.push(x); }
  for (let y = 0; y < c.height; y++) { let n = 0; for (let x = 0; x < c.width; x++) n += dark(x, y); if (n > c.width * .3) rows.push(y); }
  const [x0, x1, y0, y1] = [cols[0] + 1, cols[cols.length - 1], rows[0] + 1, rows[rows.length - 1]];
  return dieAt = [x0 / k, y0 / k, (x1 - x0) / k, (y1 - y0) / k];
}

// The 20 bugs of demos/real-bugs in the order of its list: name, wrong byte (null: none was sent), and
// how many calls above the sending function the repaired code is (-1: not on the call stack)
const BUGS = [
  ['mcp9600', '0x20', -1], ['pcal6524', '0x01', 1], ['max30210', '0x00', 1], ['adxl367', '0x00', 4], ['2smpb_02e', '0x25', 0],
  ['mmc56x3', '0x01', 2], ['bmi270', '0xCC', -1], ['bma4xx', '0x08', -1], ['lsm9ds0_mfd', '0x14', -1], ['pac194x', '0x40', 0],
  ['icm40627', null, -1], ['pcal9539', '0x08', 1], ['lp5562', '0xFF', 1], ['tmag5273', '0x02', 0], ['rv8263', '0xF6', 0],
  ['pcf8523', '0xF6', 2], ['lsm9ds0_gyro', null, -1], ['tsl2540', '0x03', 0], ['pcf8563', '0xC6', 0], ['bq274xx', '0x04', 1],
];
const scenes = [];

// 1. Which line wrote it?
scenes.push((s, at, end) => {
  const p = (i, d = .7, late = 0) => ease((s - at[i] - late) / d);
  const intro = 1 - p(3, .6, -.3);
  alpha(intro * p(0, .8), () => {
    // The memory chip comes with the second half of sentence 1, the 21 with the end of sentence 2
    const keeps = .55 * (at[1] - at[0]), answers = .6 * (at[2] - at[1]);
    const x = 600, y = 520, r = 230, wrong = p(1, .5, answers + .55);
    const limit = lerp(80, 21, wrong), a0 = Math.PI * .8, span = Math.PI * 1.4, ang = v => a0 + span * v / 100;
    g.lineCap = 'round'; g.lineWidth = 24; g.strokeStyle = '#1c2941'; g.beginPath(); g.arc(x, y, r, a0, a0 + span); g.stroke();
    const color = wrong > .5 ? C.wrong : C.data;
    g.strokeStyle = color; g.beginPath(); g.arc(x, y, r, a0, ang(limit * p(0, 1.1))); g.stroke();
    text(`${Math.round(limit * p(0, 1.1))}\u00b0`, x + 10, y + 32, 128, color, { align: 'center', weight: 600 });
    text('alarm limit', x, y + 88, 30, C.soft, { align: 'center' });
    text('Thermostat', x, y + 290, 36, C.text, { align: 'center', weight: 600 });
    alpha(p(0, .5, keeps), () => {
      line([[x + r + 60, y], [1210, y]], C.edge, 5);
      box(1210, y - 110, 260, 220, { edge: C.clock, line: 3 });
      text('Memory chip', 1340, y - 5, 34, C.text, { align: 'center', weight: 600 });
      text('keeps the limit', 1340, y + 38, 25, C.soft, { align: 'center' });
      const k = clamp((s - at[1] - answers) / .75);
      if (k > 0 && k < 1) { const px = lerp(1180, x + r + 80, k); g.shadowColor = C.wrong; g.shadowBlur = 30; box(px - 42, y - 34, 84, 68, { fill: C.wrong, edge: null, r: 12 }); g.shadowBlur = 0; text('21', px, y + 14, 40, '#1a0d03', { align: 'center', weight: 700 }); }
    });
    alpha(p(2, .5), () => mixed([['Which line of code wrote the ', C.text], ['21', C.wrong], ['?', C.text]], W / 2, 178, 72, { align: 'center', weight: 600 }));
  });

  // The two views, the chip between them
  const views = p(3, .6) * (1 - p(9, .6));
  alpha(views, () => {
    const both = p(5, .9), stop = p(6, .4, .5), who = p(7, .5), back = p(8, 1.1, .2);
    const wx = 70, ww = 800, cx = 1010, cw = 840, y = 170, h = 560;
    const code = p(4, .6);
    alpha(lerp(1, .35, code * (1 - both)), () => {
      box(wx, y, ww, h, { edge: stop ? C.wrong : C.edge });
      text('The wire', wx + 34, y + 56, 34, C.text, { weight: 600 });
      const go = stop ? 1 : clamp(.35 + (s - at[3]) / (at[6] + .5 - at[3]) * .65);
      const upto = go * 8.1 / 9;
      text('Data', wx + 34, y + 200, 26, C.data); text('Clock', wx + 34, y + 350, 26, C.clock);
      wave(SDA, wx + 130, y + 150, ww - 170, 80, C.data, upto, { line: 4 });
      wave(SCL, wx + 130, y + 300, ww - 170, 80, C.clock, upto, { line: 4 });
      BITS.forEach((b, i) => { if (upto > (i + .5) / 9) text(b, wx + 130 + (i + .52) / 9 * (ww - 170), y + 130, 28, C.soft, { align: 'center', mono: true }); });
      alpha(p(3, .5, .8), () => mixed([['The memory chip answers ', C.soft], ['21', C.wrong]], wx + 34, y + 465, 32));
      alpha(stop, () => {
        const hx = wx + 130 + 8.1 / 9 * (ww - 170);
        g.fillStyle = 'rgba(255,145,71,.2)'; g.fillRect(hx, y + 105, wx + ww - hx - 14, 320);
        text('Clock held low. Both sides wait.', wx + ww - 34, y + 520, 27, C.wrong, { align: 'right', weight: 600 });
      });
    });
    alpha(code, () => {
      box(cx, y, cw, h, { edge: stop ? C.wrong : C.edge });
      text('The code', cx + 34, y + 56, 34, C.text, { weight: 600 });
      text('thermostat.c', cx + cw - 34, y + 56, 25, C.soft, { align: 'right', mono: true });
      const row = i => y + 120 + i * 50, focus = lerp(row(5), row(1), back);
      alpha(who, () => { g.fillStyle = back > .5 ? 'rgba(45,212,191,.17)' : 'rgba(255,145,71,.17)'; g.fillRect(cx + 14, focus - 34, cw - 28, 48); });
      CODE.forEach(([n, c], i) => {
        const hot = who * (i === 5 ? 1 - back : i === 1 ? back : 0);
        if (n) text(n, cx + 62, row(i), 23, C.faint, { mono: true, align: 'right' });
        text(c, cx + 84, row(i), 24, hot > .5 ? '#fff' : both ? '#b9c6da' : '#7587a1', { mono: true });
      });
      alpha(who * (1 - back), () => { text('Now', cx + 34, y + 468, 38, C.wrong, { weight: 700 }); text('update_alarm() is reading the 21, at line 37', cx + 130, y + 466, 29); });
      alpha(back, () => {
        text('Before', cx + 34, y + 468, 38, C.data, { weight: 700 }); text('log_reading() wrote it, at line 30', cx + 170, y + 466, 29);
        text('entries = 2, the third entry in a log for two', cx + 34, y + 518, 26, C.soft);
      });
      if (back > 0 && back < 1) for (let i = 0; i < 3; i++) alpha(.8 - i * .22, () => { const bx = cx + cw - 80 + i * 24; line([[bx + 12, focus - 24], [bx, focus - 10], [bx + 12, focus + 4]], C.data, 5); });
    });
    alpha(both, () => {
      const y0 = lerp(1000, 868, out((s - at[5]) / .8));
      line([[470, y + h], [470, y0], [W / 2 - 110, y0]], C.data, 4, 10); line([[1430, y + h], [1430, y0], [W / 2 + 110, y0]], C.clock, 4, 10);
      const k = (s * .7) % 1; for (const [a, b, c] of [[470, W / 2 - 110, C.data], [1430, W / 2 + 110, C.clock]]) if (!stop) { g.fillStyle = '#fff'; g.beginPath(); g.arc(lerp(a, b, k), y0, 6, 0, 7); g.fill(); }
      chip(W / 2, y0, 175, { glow: 30 + 30 * stop });
      text('I2C bus', 640, y0 - 18, 25, C.soft, { align: 'center' }); text('debug port', 1270, y0 - 18, 25, C.soft, { align: 'center' });
    });
    source('Recorded run: demos/wire-to-code. The chip is simulated RTL.', p(5));
  });

  alpha(p(9, .6, .3), () => {
    const frozen = p(10, .8);
    // The program: 233 words fall into place
    const cols = 34;
    for (let i = 0; i < 233; i++) {
      const q = out((s - at[9] - .2 - (i % cols) * .015 - Math.floor(i / cols) * .07) / .5); if (!q) continue;
      const x = 300 + (i % cols) * 39.4, y = 560 + Math.floor(i / cols) * 44;
      alpha(q * .95, () => { g.fillStyle = i < 3 ? C.clock : C.data; g.globalAlpha *= .35 + .65 * rand(i); g.fillRect(x, y - (1 - q) * 60, 31, 32); });
    }
    big('The debugger is a program.', 270, p(9, .6, .3), 88);
    alpha(p(9, .6, .9), () => text('233 instruction words, and no line of hardware', W / 2, 350, 38, C.soft, { align: 'center' }));
    big('Most of it written after the hardware was frozen.', 445, frozen, 50, C.ice);
    alpha(p(10, .8, .45 * (end - at[10])), () => text('Like programs for 37 protocols I did not pick.', W / 2, 505, 38, C.text, { align: 'center' }));
    source('programs/i2c_break (230 words) and programs/jtag (3 words)');
  });
});

// 2. What it is
scenes.push((s, at) => {
  const p = (i, d = .7, late = 0) => ease((s - at[i] - late) / d);
  const move = p(1, 1), x = lerp(W / 2, 560, move), y = lerp(430, 540, move), size = lerp(330, 380, move);
  alpha(p(0, .8), () => chip(x, y, size, { glow: 60 }));
  alpha(p(0, .8, .4) * (1 - p(1, .4)), () => {
    text('Chameleon', W / 2, 790, 118, C.text, { align: 'center', weight: 700 });
    text('A chip that learns protocols after it is made', W / 2, 858, 40, C.soft, { align: 'center' });
  });
  alpha(p(1, .5, .7) * (1 - p(2, .3, -.35)), () => {
    const u = s - at[1] - .8;
    for (let i = 0; i < 40; i++) { const k = u * 1.15 - i * .085; if (k < 0 || k > 1) continue; alpha(Math.sin(k * Math.PI) ** .4, () => { g.fillStyle = [C.data, '#1f8f86', C.clock][i % 3]; g.beginPath(); g.roundRect(lerp(30, 345, ease(k)), 452 + (i % 5) * 38, 44, 26, 5); g.fill(); }); }
    text('a small program goes in', 60, 830, 32, C.soft);
    alpha(ease((u - .9) / .4), () => { wave(DATA.traces.uart, 860, 480, 960, 120, C.data, clamp((u - .9) / 1.7), { line: 5, glow: 14 }); text('its pins speak the protocol', 860, 830, 32, C.soft); });
  });
  const names = [['UART', 'uart', 17], ['I2C', 'i2c', 0], ['USB', 'usb', 0], ['CAN', 'can', 0], ['Ethernet', null, 0]];
  const share = (at[3] - at[2]) / names.length;
  alpha(1 - p(3, .6) * .84, () => names.forEach(([name, trace], i) => {
    const from = at[2] + i * share - .15, a = ease((s - from) / .3), yy = 210 + i * 150, color = [C.data, C.clock, C.wrong, C.good, C.chip][i];
    if (!a) return;
    alpha(a, () => {
      // A block of program goes in, the wave comes out
      const q = clamp((s - from) / .45);
      if (q < 1) { box(lerp(60, 380, ease(q)), y - 40, 130, 80, { fill: color, edge: null, r: 10 }); text('program', lerp(125, 445, ease(q)), y + 9, 27, '#08101c', { align: 'center', weight: 600 }); }
      line([[x + size * .6, y + (i - 2) * 40], [880, yy]], color, 3, 8);
      text(name, 910, yy + 12, 40, C.text, { weight: 600 });
      const w = trace ? DATA.traces[trace] : Array.from({ length: 56 }, (_, k) => [k / 56, k % 2 ^ (k > 50 ? 1 : 0)]);
      wave(w, 1110, yy - 34, 730, 62, color, clamp((s - from - .2) / 1.1));
    });
  }));
  alpha(p(3, .6), () => {
    text('0', 1350, 560, 300, C.text, { align: 'center', weight: 700 });
    text('of them are built in', 1350, 660, 46, C.soft, { align: 'center' });
  });
  source('Waves: recorded pins, docs/images. Ethernet: drawn.', p(2));
});

// 3. No lab, so I built one and borrowed one
scenes.push((s, at, end) => {
  const p = (i, d = .7, late = 0) => ease((s - at[i] - late) / d);
  alpha(p(0) * (1 - p(2, .5)), () => {
    big('No lab.', 210, p(0, .7, 1.2), 100);
    const things = ['FPGA board', 'logic analyzer', 'box of parts'], step = (at[2] - at[1]) / 3;
    things.forEach((name, i) => {
      const x = 380 + i * 580, y = 560, gone = ease((s - at[1] - i * step - .1) / .45);
      alpha(1 - gone * .72, () => {
        g.setLineDash([12, 10]); box(x - 210, y - 150, 420, 300, { fill: null, edge: C.faint, line: 3 }); g.setLineDash([]);
        g.strokeStyle = C.soft; g.lineWidth = 4;
        if (i === 0) { g.strokeRect(x - 62, y - 62, 124, 124); for (let k = -2; k < 3; k++) { for (const sgn of [-1, 1]) { g.beginPath(); g.moveTo(x + sgn * 62, y + k * 23); g.lineTo(x + sgn * 88, y + k * 23); g.moveTo(x + k * 23, y + sgn * 62); g.lineTo(x + k * 23, y + sgn * 88); g.stroke(); } } }
        if (i === 1) { g.strokeRect(x - 130, y - 80, 260, 160); wave(DATA.traces.uart, x - 105, y - 42, 210, 26, C.soft, 1, { glow: 0 }); wave(DATA.traces.i2c, x - 105, y + 22, 210, 26, C.soft, 1, { glow: 0 }); }
        if (i === 2) for (let k = 0; k < 9; k++) { g.beginPath(); g.roundRect(x - 118 + (k % 3) * 86, y - 92 + Math.floor(k / 3) * 66, 62, 44, 6); g.stroke(); }
        text(name, x, y + 215, 36, C.text, { align: 'center' });
      });
      if (gone) line([[x - 190, y + 130], [lerp(x - 190, x + 190, gone), lerp(y + 130, y - 130, gone)]], C.bad, 9, 16);
    });
  });
  // The bench
  const bench = p(2, .6), away = p(3, .6);
  alpha(bench * (1 - away), () => {
    big('So I built a lab from software.', 150, p(2, .6), 66);
    const parts = [['Linux', 'USB and network drivers', 400, 360], ['sigrok', 'logic analyzer', 400, 740], ['GDB', 'debugger', 1520, 360], ['OpenOCD', 'debug probe software', 1520, 740], ['QEMU', 'machines and devices', 960, 880]];
    parts.forEach(([n, sub, x, y], i) => {
      const q = ease((s - at[2] - .3 - i * .25) / .5); if (!q) return;
      const dx = x - 960, dy = y - 550;
      line([[960 + dx * .22, 550 + dy * .3], [lerp(960 + dx * .22, x, q), lerp(550 + dy * .3, y, q)]], C.data, 3, 8);
      const k = (s * .55 + i * .2) % 1; g.fillStyle = '#fff'; if (q === 1) { g.beginPath(); g.arc(lerp(960 + dx * .3, x, k), lerp(550 + dy * .3, y, k), 5, 0, 7); g.fill(); }
      node(x, y, 400, 120, n, sub, C.data, q);
    });
    chip(960, 550, 230);
    source('Every part and who wrote it: docs/bench.md');
  });
  // USB
  alpha(away * (1 - p(4, .5)), () => {
    chip(300, 480, 230); text('Chameleon', 300, 690, 34, C.text, { align: 'center', weight: 600 });
    line([[440, 480], [600, 480]], C.data, 4, 10); text('USB', 520, 455, 26, C.soft, { align: 'center' });
    const k = (s * 1.3) % 1; g.fillStyle = '#fff'; g.beginPath(); g.arc(lerp(440, 600, k), 480, 6, 0, 7); g.fill();
    const hot = p(3, .5, 2), says = typed('chameleon typed this', (s - at[3] - 1.6) / 2);
    const lines = DATA.usb.slice(0, 4).map((l, i) => [l.length > 88 ? l.slice(0, 85) + '...' : l, i === 1 && hot > .5 ? '#fff' : C.soft]);
    terminal(610, 230, 1250, 330, 'Linux kernel log', lines, (s - at[3]) * 2.6, 23);
    alpha(hot, () => { g.strokeStyle = C.data; g.lineWidth = 3; g.strokeRect(626, 230 + 88 + 34 - 28, 716, 40); });
    box(610, 610, 1250, 150, { fill: '#0c1322' }); text('What Linux reads from the keyboard', 640, 655, 24, C.soft);
    text(says, 640, 720, 46, C.good, { mono: true });
    if ((s * 2 | 0) % 2) { g.fillStyle = C.good; g.fillRect(644 + width(says, 46, { mono: true }), 684, 22, 42); }
    source('Recorded run in simulation: demos/usb. A Linux kernel with its own driver, in QEMU.');
  });
  // The boards: an FPGA over the Raspberry Pi it is wired to
  alpha(p(4, .6) * (1 - p(6, .5)), () => {
    text('The frozen design, on real FPGA boards', W / 2, 150, 62, C.text, { align: 'center', weight: 600 });
    const wired = p(5, .6, -.2);
    for (let i = 0; i < 5; i++) {
      const x = 280 + i * 340, q = ease((s - at[4] - .3 - i * .18) / .5); if (!q) continue;
      alpha(q, () => {
        node(x, 310, 290, 120, 'FPGA', 'Artix-7, 60 MHz', C.chip, 1);
        alpha(wired, () => { for (let k = 0; k < 4; k++) { const wx = x - 60 + k * 40, y = 385 + ((s * .9 + k * .27 + i * .13) % 1) * 100; line([[wx, 372], [wx, 498]], C.data, 3, 6); g.fillStyle = '#fff'; g.beginPath(); g.arc(wx, y, 5, 0, 7); g.fill(); } });
        node(x, 560, 290, 120, 'Linux', 'on a Raspberry Pi', C.data, wired);
      });
    }
    [['0 lines', 'of the hardware changed'], ['9', 'of Linux\u2019s own drivers work'], ['1,505', 'recordings, every clock the same']].forEach(([n, what], i) =>
      alpha(i ? p(5, .5, .2 + i * .7) : p(4, .5, 1.6), () => { const x = 380 + i * 580; text(n, x, 780, 84, C.good, { align: 'center', weight: 700 }); text(what, x, 835, 32, C.soft, { align: 'center' }); }));
    source('fpga/acorn/README.md. The boards are lent by fpgas.online. The chip plays the devices for Linux. The recordings run inside the FPGA.');
  });
  // The slow wire: data is let go first, the clock 0.13 us later, and data needs 0.4 us to rise
  alpha(p(6, .5) * (1 - p(8, .5)), () => {
    big('A fault that every simulation had missed', 150, p(6, .6), 64);
    const go = clamp((s - at[7] + .2) / 2.4), y1 = 380, y2 = 640, h = 120;
    [['In my simulation', 90, false], ['On a real wire', 990, true]].forEach(([name, x, real]) => {
      const q = real ? go : clamp((s - at[6] - .5) / 1.8), bad = real && q > .62, us = 480 / .8, x0 = x + 170, let0 = x0 + 110;
      box(x, 220, 840, 640, { edge: bad ? C.wrong : C.edge, line: bad ? 4 : 2 });
      text(name, x + 34, 282, 36, C.text, { weight: 600 });
      text('Data', x + 34, y1 + 72, 28, C.data); text('Clock', x + 34, y2 + 72, 28, C.clock);
      const stop = x0 + q * 630, data = [], clock = [];
      for (let k = x0; k <= stop; k += 2) {
        const a = (k - let0) / us, b = a - .13;
        // The threshold, 0.7 of the supply, is reached 0.4 us after the release
        data.push([k, y1 + h * (a < 0 ? 1 : real ? Math.exp(-a * 1.204 / .4) : 0)]); clock.push([k, y2 + h * (b < 0 ? 1 : 0)]);
      }
      g.setLineDash([8, 10]); line([[x0, y1 + h * .3], [x0 + 630, y1 + h * .3]], C.faint, 2); g.setLineDash([]);
      text('counts as high', x0 + 630, y1 - 22, 22, C.soft, { align: 'right' });
      if (bad) { g.fillStyle = 'rgba(255,145,71,.18)'; g.fillRect(let0 + .13 * us, y1 - 10, .27 * us, y2 + h - y1 + 20); }
      line(data, C.data, 5, 10); line(clock, C.clock, 5, 10);
      alpha(ease((q - .62) / .15), () => text(real ? 'Data still low while the clock is high' : 'Data first, then the clock', x + 420, 820, 32, real ? C.wrong : C.good, { align: 'center', weight: 600 }));
    });
    alpha(p(7, .5, 2.2), () => text('My program took the late rise for a \u201cstop\u201d that nobody had sent.', W / 2, 930, 38, C.text, { align: 'center' }));
    source('Drawing, with the measured order: data needed 0.4 \u00b5s to rise, and the clock came after 0.13 \u00b5s. docs/firmware-verification.md, FV-84');
  });
  // Six more programs with the same kind of fault
  alpha(p(8, .5) * (1 - p(10, .5)), () => {
    big('More of the same', 170, p(8, .6), 72);
    ['I2C breakpoint', 'LIN commander', 'HDMI-CEC receiver', 'Humidity sensor', 'PS/2 device', 'SLE44xx card reader'].forEach((name, i) => {
      const q = out((s - at[8] - .4 - i * .28) / .5), done = ease((s - at[9] - i * .14) / .4), x = 120 + (i % 3) * 570, y = 270 + Math.floor(i / 3) * 260;
      alpha(q, () => {
        box(x, y, 540, 220, { edge: done > .5 ? C.good : C.wrong, line: 3, fill: done > .5 ? '#10251f' : C.panel }); text(name, x + 32, y + 62, 34, C.text, { weight: 600 });
        const pts = []; for (let k = 0; k <= 230; k += 4) pts.push([x + 34 + k, y + 180 - 80 * (k < 50 ? 0 : 1 - Math.exp(-(k - 50) / 55))]);
        line(pts, done > .5 ? C.good : C.wrong, 4, 8);
        text(done > .5 ? 'fixed' : 'too early', x + 508, y + 180, 30, done > .5 ? C.good : C.wrong, { align: 'right', weight: 600 });
      });
    });
    alpha(p(9, .5, .6), () => text('New programs. 0 lines of hardware changed.', W / 2, 890, 48, C.good, { align: 'center', weight: 600 }));
    source('docs/slow-wires.md, by rules written before the run. The curves are drawn.');
  });
  // Ping over a cable: 2,000 dots
  alpha(p(10, .5), () => {
    node(250, 230, 340, 130, 'Linux', 'ping', C.clock); node(960, 230, 400, 130, 'Ethernet part', 'on the board, not mine', C.data); chip(1620, 230, 190);
    line([[420, 230], [760, 230]], C.clock, 8, 12); text('a real cable', 590, 205, 28, C.soft, { align: 'center' });
    line([[1160, 230], [1508, 230]], C.data, 4, 10); text('wires', 1334, 205, 28, C.soft, { align: 'center' });
    const go = (s * .8) % 2, k = go < 1 ? go : 2 - go; g.fillStyle = '#fff'; for (const [a, b] of [[420, 760], [1160, 1508]]) { g.beginPath(); g.arc(lerp(a, b, k), 230, 6, 0, 7); g.fill(); }
    const n = Math.round(2000 * ease((s - at[10] - 1) / Math.max(1, at[11] + (end - at[11]) * .6 - at[10] - 1)));
    for (let i = 0; i < 2000; i++) { g.fillStyle = i < n ? C.good : '#1b2740'; g.fillRect(110 + (i % 80) * 21.3, 400 + Math.floor(i / 80) * 14.4, 16, 9.5); }
    text(`${n.toLocaleString('en-US')} of 2,000`, 110, 900, 96, n === 2000 ? C.good : C.text, { weight: 700 });
    text('pings answered by the chip, over a real cable', 110, 960, 36, C.soft);
    source('fpga/arty/README.md. The Ethernet part makes the signals on the cable. The chip drives it with four data lines each way.');
  });
});

// 4. It learned that later
const COLS = 10, CW = 178, CH = 58, GX = 74, GY = 196;
scenes.push((s, at, end) => {
  const p = (i, d = .7, late = 0) => ease((s - at[i] - late) / d);
  alpha(1 - p(3, .5), () => {
    big('Can it learn what nobody planned for?', 480, p(0, .7), 82);
    big('If I pick the test, you should not believe me.', 610, p(1, .6), 52, C.soft);
    big('So I did not pick.', 730, p(2, .5), 60, C.data);
  });
  const rules = {}; DATA.names.forEach(([, c]) => { if (c !== 'I') rules[DATA.rules[c]] = (rules[DATA.rules[c]] || 0) + 1; });
  const ordered = Object.entries(rules).sort((a, b) => b[1] - a[1]);
  const strike = i => at[4] - .4 + i * (at[5] - at[4] + .1) / ordered.length;
  const grid = p(3, .5) * (1 - p(9, .5)), seal = p(5, .7), frozen = p(6, .5), open = p(7, .6);
  const tiles = p(7, .9, .2);
  alpha(grid, () => {
    let left = 130; ordered.forEach(([, n], i) => { if (s > strike(i)) left -= n; });
    const passed = s < at[8] - .4 ? 0 : Math.round(37 * clamp((s - at[8] + .4) / 2.6));
    alpha(1 - tiles, () => {
      text(`${left}`, 74, 128, 92, left === 37 ? C.data : C.text, { weight: 700 });
      const k = ordered.findLastIndex((_, i) => s > strike(i));
      text(left === 130 ? 'decoders in the catalogue of sigrok' : left === 37 ? 'protocols left, by written rules' : `out: ${ordered[k][1]} that ${ordered[k][0]}`, 74 + width(`${left}`, 92, { weight: 700 }) + 28, 122, 38, C.soft);
    });
    DATA.names.forEach(([name, c], i) => {
      const x = GX + (i % COLS) * CW, y = GY + Math.floor(i / COLS) * CH, q = out((s - at[3] - (i % COLS + Math.floor(i / COLS)) * .035) / .45);
      const r = c === 'I' ? 0 : ease((s - strike(ordered.findIndex(([t]) => t === DATA.rules[c]))) / .4);
      if (c === 'I') {
        const n = DATA.sealed.findIndex(([id]) => id === name), tx = 74 + (n % 7) * 256, ty = 172 + Math.floor(n / 7) * 128;
        const cx = lerp(x, tx, tiles), cy = lerp(y, ty, tiles), done = n < passed;
        alpha(q, () => {
          alpha(tiles, () => {
            box(cx, cy, 240, 112, { r: 10, edge: done ? C.good : C.edge, fill: done ? '#10251f' : C.panel });
            const go = clamp((s - at[8] + .4 - n * 2.6 / 37) / 1.1);
            if (go) wave(DATA.waves[name], cx + 16, cy + 58, 208, 32, done ? C.good : C.data, go, { line: 2, glow: 5 });
          });
          text(name.length > (tiles ? 18 : 15) ? name.slice(0, tiles ? 17 : 14) + '\u2026' : name, cx + lerp(0, 16, tiles), cy + lerp(30, 34, tiles), 21, lerp(0, 1, seal * (1 - open)) > .5 ? C.ice : s > at[4] ? '#fff' : C.soft, { mono: true });
        });
      } else alpha(q * (1 - r * .86) * (1 - tiles), () => { const lit = Math.exp(-(((x + y * .8) / 420 - (s - at[3]) * 1.5 + 1.2) ** 2) * 2.2); text(name.length > 15 ? name.slice(0, 14) + '\u2026' : name, x, y + 30, 21, lit > .3 && !r ? '#fff' : C.soft, { mono: true }); if (r) { g.strokeStyle = C.bad; g.lineWidth = 2; g.beginPath(); g.moveTo(x, y + 23); g.lineTo(x + r * Math.min(width(name, 21, { mono: true }), 165), y + 23); g.stroke(); } });
    });
    alpha(tiles, () => {
      text(`${passed} of 37`, 74, 122, 84, passed === 37 ? C.good : C.text, { weight: 700 });
      text(passed ? 'pass, with new programs and 0 lines of hardware changed' : 'opened after the freeze', 74 + width(`${passed} of 37`, 84, { weight: 700 }) + 28, 116, 36, C.soft);
    });
    // The seal: the list is covered, only its hash can be read
    alpha(seal * (1 - open), () => {
      g.fillStyle = 'rgba(10,15,26,.86)'; g.fillRect(0, 150, W, H - 220);
      box(260, 380, 1400, 330, { edge: frozen ? C.ice : C.data, line: 3, fill: '#0f1a2c' });
      text('SHA-256 of the list, published before the freeze', 310, 450, 32, C.soft);
      const h = DATA.hash, q = clamp((s - at[5] - .2) / 1.4);
      for (let r = 0; r < 2; r++) { let str = ''; for (let k = 0; k < 32; k++) { const n = r * 32 + k; str += q * 64 > n ? h[n] : '0123456789abcdef'[Math.floor(rand(n + Math.floor(s * 20)) * 16)]; } text(str, 310, 540 + r * 74, 58, C.data, { mono: true }); }
      alpha(frozen, () => { text('Hardware frozen, 22 December 2026', W / 2, 850, 60, C.ice, { align: 'center', weight: 600 }); for (let i = 0; i < 60; i++) { const a = rand(i) * 6.3, r = 700 + rand(i + 99) * 260, q2 = frozen; g.fillStyle = C.ice; g.globalAlpha *= 1; g.fillRect(960 + Math.cos(a) * r * lerp(1.3, 1, q2), 545 + Math.sin(a) * r * .34 * lerp(1.5, 1, q2), 4, 4); } });
    });
    source('docs/prereg.md. Each wave: pins of the chip, recorded in that protocol\u2019s test. The judge is sigrok.', p(4));
  });
  // The public draw
  alpha(p(9, .5), () => {
    text('The rest of the catalogue', 120, 170, 66, C.text, { weight: 600 });
    text('Order set by a public random number:', 120, 240, 32, C.soft);
    const q = clamp((s - at[9] - .4) / 1.6), hex = DATA.beacon; let str = '';
    for (let k = 0; k < 64; k++) str += q * 64 > k ? hex[k] : '0123456789abcdef'[Math.floor(rand(k + Math.floor(s * 20) * 7) * 16)];
    text(str, 120, 296, 34, C.data, { mono: true });
    alpha(1 - p(10, .4, -.3), () => DATA.drawn.forEach(([name, group], i) => {
      const k = out((s - at[9] - 1.5 - i * .035) / .35), col = i % 5, x = 120 + col * 340, y = 372 + Math.floor(i / 5) * 40;
      alpha(k, () => { text(i + 1, x + 34 + (1 - k) * 40, y, 21, C.faint, { mono: true, align: 'right' }); text(name.slice(0, 20), x + 48 + (1 - k) * 40, y, 23, group === 'a' ? C.data : C.soft, { mono: true }); });
    }));
    const row = (i, y, total, good, name, sub, cell) => alpha(p(i, .5), () => {
      text(name, 120, y, 42, C.text, { weight: 600 }); text(sub, 120, y + 46, 28, C.soft);
      const n = Math.round(total * clamp((s - at[i] - .3) / 1.5));
      for (let k = 0; k < total; k++) { g.fillStyle = k >= n ? '#1b2740' : k < good ? C.good : C.wrong; g.beginPath(); g.roundRect(120 + k * cell, y + 78, cell - 6, 74, 5); g.fill(); }
      text(`${Math.min(n, good)} of ${total}`, 1800, y + 12, 84, C.text, { align: 'right', weight: 700 });
    });
    row(10, 440, 19, 17, 'New signal formats', 'FlexRay, S/PDIF, the Z80 bus, and simple ones such as a pulse', 1680 / 19);
    row(11, 720, 56, 55, 'Command sets for real parts', 'SD card, sensors, clocks, mostly on programs that existed', 1680 / 56);
    source('docs/draw/README.md. Two groups of different difficulty, so they are never added up. One of the 17 was finished five days later.');
  });
});

// 5. Breakpoints for wires
scenes.push((s, at, end) => {
  const p = (i, d = .7, late = 0) => ease((s - at[i] - late) / d);
  alpha(p(0, .5) * (1 - p(3, .5)), () => {
    big('A breakpoint for a wire', 170, p(0, .7), 84);
    const mid = p(2, .8), hold = Math.max(p(1, .4, 1.4) * (1 - p(1, .4, 4.2)), p(2, .4, 1.3));
    const y = 460;
    node(330, y, 380, 170, 'Controller', 'reads', C.clock); node(1590, y, 380, 170, 'Device', 'answers', C.data);
    const x0 = 520, x1 = 1400, dash = hold > .5 ? 0 : s * 260;
    for (const [dy, c] of [[-30, C.data], [30, C.clock]]) {
      const pts = []; const flat = hold > .5;
      for (let x = x0; x <= x1; x += 4) { const u = ((x - dash) / (dy < 0 ? 88 : 44)); const v = flat ? (dy < 0 ? 1 : 0) : dy < 0 ? +(rand(Math.floor(u)) > .5) : Math.floor(u) & 1; pts.push([x, y + dy + (v ? -20 : 20)]); }
      const square = []; pts.forEach((q, i) => { if (i && q[1] !== pts[i - 1][1]) square.push([q[0], pts[i - 1][1]]); square.push(q); });
      line(square, c, 3.5, 8);
    }
    alpha(hold, () => { box(660, y + 110, 600, 78, { fill: '#2b1a10', edge: C.wrong }); text(mid ? 'both clocks held low' : 'clock held low: the other side waits', 960, y + 160, 32, C.wrong, { align: 'center', weight: 600 }); });
    alpha(mid, () => { g.fillStyle = C.bg; g.fillRect(830, y - 90, 260, 180); chip(960, lerp(y + 330, y, out((s - at[2]) / .8)), 215); });
    alpha(p(2, .6, 1.6), () => {
      const steps = ['stop', 'look', 'change', 'continue'];
      steps.forEach((n, i) => alpha(ease((s - at[2] - 1.7 - i * .25) / .3), () => { const x = 480 + i * 320; box(x - 130, 760, 260, 88, { edge: C.chip }); text(n, x, 816, 38, C.text, { align: 'center', weight: 600 }); if (i < 3) arrow(x + 138, 804, x + 172, 804, C.soft); }));
    });
    source('Drawing. The program: programs/i2c_break. The proof that no byte is lost: explainer 21.', p(1));
  });
  // The monitor's name
  alpha(p(3, .5) * (1 - p(8, .5)), () => {
    node(330, 190, 400, 120, 'Linux', 'its own I2C driver', C.clock); node(1590, 190, 400, 120, 'Monitor', 'a model from QEMU', C.data);
    line([[530, 190], [850, 190]], C.clock, 4, 10); line([[1070, 190], [1390, 190]], C.data, 4, 10); chip(960, 190, 185);
    const from = 'QEMU Monitor', to = 'GDB was here', a = at[4], step = (at[5] - at[4] - .2) / 12, n = clamp((s - a) / step, 0, 12);
    const stopped = s > a && n < 12;
    for (let i = 0; i < 12; i++) {
      const x = 960 + (i - 5.5) * 128, k = clamp(n - i), flip = Math.abs(Math.cos(k * Math.PI)), ch = k > .5 ? to[i] : from[i], hot = stopped && k > 0 && k < 1;
      g.save(); g.translate(x, 490); g.scale(1, Math.max(flip, .04));
      box(-56, -76, 112, 152, { r: 12, edge: hot ? C.wrong : k >= 1 ? C.good : C.edge, line: hot ? 5 : 2.5, fill: hot ? '#2b1a10' : C.panel });
      text(ch === ' ' ? '\u2423' : ch, 0, 30, 86, k > .5 ? C.good : C.text, { align: 'center', weight: 600 }); g.restore();
      text(DATA.letters[i][0].slice(-2), x, 606, 22, C.faint, { align: 'center', mono: true });
    }
    text('The name on the bus', 960, 376, 28, C.soft, { align: 'center' });
    const i = Math.min(11, Math.floor(n));
    alpha(p(4, .3), () => {
      box(256, 660, 700, 190, { fill: '#0c1322' }); text('GDB', 286, 705, 25, C.soft);
      const [ad, f, t] = DATA.letters[i]; text(`${ad}: '${f}' -> '${t}'`, 286, 770, 38, stopped ? C.wrong : C.soft, { mono: true });
      text(stopped ? 'bus stopped, one letter changed' : 'bus running', 286, 820, 25, C.soft);
    });
    alpha(p(5, .4), () => {
      box(976, 660, 690, 190, { fill: '#0c1322', edge: C.good }); text('Linux', 1006, 705, 25, C.soft);
      text('the monitor is', 1006, 758, 32, C.text, { mono: true }); text(typed("'GDB was here'", (s - at[6]) / .8), 1006, 814, 46, C.good, { mono: true });
    });
    alpha(p(7, .5), () => text('None of these three programs is mine.', 960, 930, 40, C.text, { align: 'center', weight: 600 }));
    source('Recorded run: demos/breakpoints, SCENE=monitor. The waits are cut.');
  });
  // The serial line
  alpha(p(8, .5) * (1 - p(12, .5)), () => {
    big('A serial line between two machines', 150, p(8, .6), 58);
    node(280, 440, 340, 150, 'Laptop', 'types', C.clock); node(1640, 440, 340, 150, 'Server', 'runs', C.data); 
    line([[450, 440], [830, 440]], C.clock, 4, 10); line([[1090, 440], [1470, 440]], C.data, 4, 10); chip(960, 440, 210);
    const a = 'rm -rf /data', b = 'ls -rl /data', edit = [0, 1, 5];
    const show = (str, x, y, color, hits, q) => [...str].forEach((c, i) => { if (q * 12 < i) return; const hot = hits && edit.includes(i); if (hot) box(x + i * 44 - 4, y - 48, 44, 66, { fill: '#2b1a10', edge: C.wrong, r: 6 }); text(c, x + i * 44 + 18, y, 58, hot ? C.wrong : color, { mono: true, align: 'center' }); });
    alpha(p(9, .4), () => show(a, 150, 690, C.bad, false, clamp((s - at[9]) / 1.2)));
    alpha(p(11, .4), () => { arrow(730, 672, 1150, 672, C.wrong, p(11, .8)); text('three letters changed', 940, 645, 28, C.wrong, { align: 'center' }); });
    alpha(p(11, .5, 1.2), () => show(b, 1210, 690, C.good, true, clamp((s - at[11] - 1.2) / .8)));
    alpha(p(10, .4), () => text('delete everything', 150, 770, 32, C.soft)); alpha(p(11, .5, 2.4), () => text('list the files', 1210, 770, 32, C.soft));
    source('Drawing of the run in demos/serial-break, where both ends are Linux.');
  });
  // Random programs on a real wire: 1,000 bytes in each run
  alpha(p(12, .5) * (1 - p(15, .5)), () => {
    big('And the line of code?', 130, p(12, .5), 64);
    alpha(p(13, .4), () => text('Random C programs in Linux, on a real wire', W / 2, 200, 36, C.soft, { align: 'center' }));
    [[13, 942, 'First run'], [14, 1000, 'After a change to the program in the chip']].forEach(([i, right, name], k) => alpha(p(i, .5), () => {
      const x = 100 + k * 880, n = Math.round(1000 * ease((s - at[i] - .4) / Math.max(1.5, (at[i + 1] - at[i]) * .75)));
      box(x, 250, 840, 640, { edge: n === 1000 && right === 1000 ? C.good : C.edge }); text(name, x + 34, 305, 32, C.text, { weight: 600 });
      let good = 0; const order = [];
      // The places of the misses are drawn, their number is measured
      for (let b = 0; b < 1000; b++) { const miss = right < 1000 && Math.floor((b + 1) * 58 / 1000) > Math.floor(b * 58 / 1000); order.push(!miss); if (b < n && !miss) good++; }
      order.forEach((ok, b) => { g.fillStyle = b >= n ? '#1b2740' : ok ? C.good : C.wrong; g.fillRect(x + 36 + (b % 40) * 19.3, 345 + Math.floor(b / 40) * 15.2, 14, 10); });
      text(good.toLocaleString('en-US'), x + 34, 845, 96, C.good, { weight: 700 }); text('of 1,000 bytes led to the right line', x + 50 + width(right.toLocaleString('en-US'), 96, { weight: 700 }), 838, 32, C.soft);
    }));
    source('fpga/acorn/README.md. 200 programs in each run, all new in the second. The rule for it was pushed first. One dot is one byte. Where the misses sit is drawn.', p(13));
  });
  // Bugs that others made
  alpha(p(15, .5) * (1 - p(17, .5)), () => {
    big('Bugs that others had made and fixed', 130, p(15, .5), 62);
    const found = p(16, .5), stops = at[15] + .35 * (at[16] - at[15]), none = ease((s - stops) / .5), n = Math.round(18 * clamp((s - stops - .3) / Math.max(1, (at[16] - stops) * .6)));
    BUGS.forEach(([name, wrong, up], i) => {
      const q = out((s - at[15] - .3 - i * .07) / .4), x = 90 + (i % 5) * 352, y = 190 + Math.floor(i / 5) * 146, sent = wrong !== null, hit = sent && i < n + BUGS.slice(0, i).filter(b => b[1] === null).length;
      const color = !sent ? C.edge : found > .5 ? (up === 0 ? C.good : up > 0 ? C.data : C.soft) : hit ? C.wrong : C.edge;
      alpha(q * (sent ? 1 : lerp(1, .4, none)), () => {
        box(x, y, 334, 128, { r: 12, edge: color, line: hit ? 3.5 : 2 }); text(name, x + 20, y + 46, 27, C.text, { mono: true });
        if (hit) text(found > .5 ? (up === 0 ? 'sent it itself' : up > 0 ? `${up} call${up > 1 ? 's' : ''} up` : 'not on the stack') : `stopped at ${wrong}`, x + 20, y + 96, 27, color, { weight: 600 });
        else if (!sent && none > .5) text('sends no wrong byte', x + 20, y + 96, 25, C.soft);
      });
    });
    alpha(none * (1 - found), () => mixed([[`${n} of 18`, C.wrong], ['  wrong bytes stopped on the wire', C.soft]], 92, 880, 64, { weight: 600 }));
    alpha(found, () => mixed([['14 of 18', C.data], ['  repaired code in the call stack      ', C.soft], ['6 of 18', C.good], ['  it sent the byte itself', C.soft]], 92, 875, 44, { weight: 600 }));
    alpha(p(16, .5, 1.5), () => text('Most drivers send every byte through one small function. The mistake is often in its caller.', 92, 945, 34));
    source('In simulation, then with processor and device model in one FPGA: demos/real-bugs, fpga/debugger. 20 bugs, chosen by a rule pushed first.');
  });
  // The code that worked the byte out has returned: 24 other bugs, counted in demos/author/exam
  alpha(p(17, .5), () => {
    big('Who worked the byte out?', 130, p(17, .5), 64);
    DATA.author.forEach(([what, count, color], k) => alpha(out((s - at[17] - .6 - k * .9) / .5), () => {
      const y = 250 + k * 205, n = Math.round(count * ease((s - at[17] - .9 - k * .9) / .9));
      text(what, 110, y, 36, C.soft); text(`${n} of 24`, 1810, y, 40, C[color], { align: 'right', weight: 700 });
      for (let i = 0; i < 24; i++) box(110 + i * 71, y + 24, 58, 84, { r: 8, fill: i < n ? C[color] : '#1b2740', edge: null });
    }));
    alpha(p(17, .5, 3.6), () => text('The repaired code was there. A second run on the host follows the byte back.', 110, 905, 34));
    source('In simulation: demos/author. 24 other bugs of Zephyr, NuttX and esp-idf-lib, chosen by a rule pushed first.');
  });
});

// 6. How it works
scenes.push((s, at, end) => {
  const p = (i, d = .7, late = 0) => ease((s - at[i] - late) / d);
  alpha(p(0, .5) * (1 - p(6, .5)), () => {
    const off = lerp(400, 0, p(2, .9, -.3)), cx = 560 + off, cy = 500, r = 285, turn = s * .9;
    text('one memory', cx, cy - 12, 33, C.text, { align: 'center', weight: 600 }); text('1,024 words', cx, cy + 30, 26, C.soft, { align: 'center' });
    g.strokeStyle = C.chip; g.lineWidth = 3; g.beginPath(); g.arc(cx, cy, 122, 0, 7); g.stroke();
    const q = Math.floor(turn / (Math.PI / 2)), f = ease((turn / (Math.PI / 2) % 1) * 2.2);
    const ring = (q + f) * Math.PI / 2;
    for (let i = 0; i < 4; i++) {
      const a = ring + i * Math.PI / 2 + Math.PI / 4, x = cx + Math.cos(a) * r, y = cy + Math.sin(a) * r, hot = Math.cos(a + Math.PI / 4) > .96;
      alpha(ease((s - at[0] - i * .2) / .5), () => {
        if (hot) line([[cx + Math.cos(a) * 124, cy + Math.sin(a) * 124], [x - Math.cos(a) * 74, y - Math.sin(a) * 74]], C.data, 5, 14);
        box(x - 88, y - 62, 176, 124, { edge: hot ? C.data : C.edge, line: hot ? 4 : 2.5, fill: hot ? '#10282b' : C.panel }); text(`engine ${i}`, x, y + 11, 32, C.text, { align: 'center', weight: 600 });
      });
    }
    alpha(p(1, .5), () => ['count', 'compare', 'wait', 'load', 'store'].forEach((n, i) => alpha(ease((s - at[1] - i * .32) / .3), () => { const x = 160 + off + i * 200; box(x - 86, 878, 172, 58, { r: 29, edge: C.data }); text(n, x, 917, 28, C.text, { align: 'center' }); })));
    // Lanes
    [0, 1].forEach(i => alpha(p(2, .5, i * .3), () => {
      const y = 250 + i * 330; line([[930, 500], [1030, 500], [1030, y + 110], [1080, y + 110]], C.clock, 3, 8);
      box(1080, y, 400, 220, { edge: C.clock, line: 3 }); text(`lane ${i}`, 1110, y + 48, 32, C.text, { weight: 600 });
      ['checksum', 'bit stuffing', 'line code', 'clock recovery'].forEach((n, k) => alpha(ease((s - at[3] - k * .42) / .3), () => { const x = 1110 + (k % 2) * 182, yy = y + 74 + Math.floor(k / 2) * 66; box(x, yy, 172, 54, { r: 10, edge: null, fill: '#1c2f55' }); text(n, x + 86, yy + 36, 24, C.text, { align: 'center' }); }));
    }));
    alpha(p(4, .5), () => {
      box(1570, 200, 110, 660, { edge: C.wrong, line: 3 }); g.save(); g.translate(1636, 530); g.rotate(-Math.PI / 2); text('crossbar', 0, 0, 34, C.text, { align: 'center', weight: 600 }); g.restore();
      line([[1480, 360], [1570, 360]], C.clock, 3, 8); line([[1480, 690], [1570, 690]], C.clock, 3, 8);
      for (let i = 0; i < 19; i++) { const y = 222 + i * 34, on = rand(i * 3 + Math.floor(s * 6 + i)) > .5; g.fillStyle = on ? C.wrong : '#3a2b22'; g.fillRect(1680, y, 80, 8); }
      text('19 pins', 1800, 540, 28, C.soft);
    });
    big('No protocol is built in.', 118, p(5, .5), 54);
    source('docs/architecture.md');
  });
  // The die
  alpha(p(6, .7), () => {
    const im = IMAGES.die, [sx, sy, sw, sh] = dieBox(), q = ease((s - at[6]) / Math.max(1, end - at[6])), z = lerp(2.6, 1, out(q * 1.5)), w = 1780, h = w * sh / sw;
    g.save(); g.beginPath(); g.roundRect(70, 130, w, h, 14); g.clip();
    const fx = lerp(.12, .5, out(q * 1.5)), fy = lerp(.78, .5, out(q * 1.5));
    const ox = clamp(fx * w * z - w / 2, 0, w * z - w), oy = clamp(fy * h * z - h / 2, 0, h * z - h);
    g.drawImage(im, sx, sy, sw, sh, 70 - ox, 130 - oy, w * z, h * z); g.restore();
    g.strokeStyle = C.edge; g.lineWidth = 3; g.beginPath(); g.roundRect(70, 130, w, h, 14); g.stroke();
    text('The layout', 74, 96, 50, C.text, { weight: 600 });
    const facts = [[7, '39,530', 'cells and one memory'], [7, '8x4 tiles', 'the largest size'], [8, '60 MHz', 'slow corner, nominal wires'], [8, '0 errors', 'design rules, LVS, antenna']];
    facts.forEach(([i, n, sub], k) => alpha(p(i, .5, (k % 2) * 1.2), () => { const x = 74 + k * 452; g.fillStyle = C.data; g.fillRect(x, 910, 5, 84); text(n, x + 24, 950, 46, C.text, { weight: 700 }); text(sub, x + 24, 988, 26, C.soft); }));
    alpha(p(6, .5, .5), () => text('IHP SG13CMOS5L, 130 nm, drawn from the GDS', 1850, 96, 27, C.soft, { align: 'right' }));
  });
});

// 7. Agents that check each other
scenes.push((s, at, end) => {
  const p = (i, d = .7, late = 0) => ease((s - at[i] - late) / d);
  alpha(1 - p(4, .5), () => {
    big('So who checks the AI?', 420, p(1, .6), 96);
    alpha(p(0, .6) * (1 - p(1, .4)), () => { text('AI agents wrote the code.', W / 2, 500, 72, C.text, { align: 'center', weight: 600 }); text('I made the decisions.', W / 2, 600, 72, C.data, { align: 'center', weight: 600 }); });
    big('Whoever builds a part does not get to approve it.', 590, p(3, .6), 58, C.data);
  });
  alpha(p(4, .5) * (1 - p(7, .5)), () => {
    node(960, 170, 560, 110, 'One specification', null, C.soft);
    arrow(800, 226, 480, 330, C.soft, p(4, .6, .2)); alpha(p(5, .4), () => arrow(1120, 226, 1440, 330, C.soft, p(5, .6)));
    node(460, 410, 480, 140, 'Agent 1', 'writes the hardware', C.clock, p(4, .5)); node(1460, 410, 480, 140, 'Agent 2', 'writes a model of the chip', C.data, p(5, .5));
    alpha(p(5, .5, 1.6), () => { for (let y = 330; y < 500; y += 26) { g.fillStyle = C.bad; g.fillRect(956, y, 8, 15); } text('never reads the hardware', 960, 540, 28, C.bad, { align: 'center' }); });
    alpha(p(6, .5), () => {
      const q = clamp((s - at[6]) / Math.max(1, (at[7] - at[6]) * .85));
      for (const [y, c, n] of [[610, C.clock, 'hardware'], [680, C.data, 'model']]) {
        text(n, 150, y + 30, 26, C.soft); g.save(); g.beginPath(); g.rect(300, y - 10, 1500, 60); g.clip();
        const pts = [], sh = s * 520; for (let x = 300; x <= 1800; x += 5) { const v = rand(Math.floor((x + sh) / 34)) > .5 ? 0 : 40; if (pts.length && pts[pts.length - 1][1] !== y + v) pts.push([x, pts[pts.length - 1][1]]); pts.push([x, y + v]); } line(pts, c, 3, 7); g.restore();
      }
      const n = Math.round(81.9e6 * q * q * (3 - 2 * q)); text(n >= 81.9e6 ? '81.9 million' : n.toLocaleString('en-US'), 960, 860, 104, C.text, { align: 'center', weight: 700 });
      text('random clocks compared, no difference left', 960, 915, 34, C.soft, { align: 'center' });
    });
    source('docs/verification.md. The two waves are drawn; the count is from CI.', p(4));
  });
  // Planted faults
  alpha(p(7, .5) * (1 - p(9, .5)), () => {
    text('Break it on purpose', 120, 140, 62, C.text, { weight: 600 });
    const a = clamp((s - at[7] - .4) / Math.max(1, at[8] - at[7] - .9)), b = clamp((s - at[8]) / 1.2), broken = Math.round(527 * a), caught = Math.round(527 * b);
    for (let i = 0; i < 527; i++) {
      const x = 120 + (i % 34) * 49.6, y = 200 + Math.floor(i / 34) * 38, isC = i < caught, isB = i < broken, now = i === broken - 1 && b === 0;
      g.fillStyle = isC ? C.good : isB ? C.bad : '#1b2740'; if (now) { g.shadowColor = C.bad; g.shadowBlur = 24; } g.beginPath(); g.roundRect(x, y, 41, 29, 5); g.fill(); g.shadowBlur = 0;
    }
    text(b ? `${caught} of 527` : `${broken}`, 120, 905, 100, b ? C.good : C.bad, { weight: 700 });
    text(b ? 'caught by a proof' : 'faults planted, one at a time', 120 + width(b ? `${caught} of 527` : `${broken}`, 100, { weight: 700 }) + 30, 897, 42, C.soft);
    source('docs/mutation-chip.md. Faults in the logic around the engine core.');
  });
  // The second readers
  alpha(p(9, .5), () => {
    text('Then other agents tested the finished programs', 120, 150, 56, C.text, { weight: 600 });
    const n = Math.round(85 * clamp((s - at[10] - .2) / Math.max(1, (at[11] - at[10]) * .75))), fixed = Math.round(83 * clamp((s - at[12]) / 1.1));
    alpha(p(9, .5, .4), () => ['new tests from the standards', 'data sheets', 'a second judge', 'recordings of real devices', 'slow wires'].forEach((t, i) => { const x = 120 + [0, 470, 720, 1020, 1480][i], w = [440, 220, 270, 430, 200][i]; box(x, 200, w, 64, { r: 32, edge: C.data }); text(t, x + w / 2, 242, 28, C.text, { align: 'center' }); }));
    for (let i = 0; i < n; i++) {
      const x = 145 + (i % 26) * 65.2, y = 390 + Math.floor(i / 26) * 95, done = i < fixed, limit = i >= 83 && s > at[12] + 1.1, hot = i === 40 && s > at[11] && s < at[12];
      g.lineWidth = 5; g.strokeStyle = done ? C.good : limit ? C.wrong : C.bad; g.fillStyle = done ? '#12382a' : limit ? '#3a2413' : '#3d1722';
      if (hot) { g.shadowColor = '#fff'; g.shadowBlur = 30; } g.beginPath(); g.arc(x, y, hot ? 33 : 28, 0, 7); g.fill(); g.stroke(); g.shadowBlur = 0;
      if (done) line([[x - 13, y + 1], [x - 3, y + 11], [x + 14, y - 11]], C.good, 5);
    }
    const w = width(`${n}`, 120, { weight: 700 });
    if (n) { text(`${n}`, 120, 890, 120, C.text, { weight: 700 }); text('mistakes found in programs that had passed', 120 + w + 30, 855, 38, C.soft); }
    alpha(p(11, .4) * (1 - p(12, .4)), () => text('One sent replies to the wrong address. A real Linux kernel had not noticed.', 120 + w + 30, 905, 34));
    alpha(p(12, .4), () => mixed([['83 fixed', C.good], ['   2 documented limits', C.wrong]], 120 + w + 30, 905, 38, { weight: 600 }));
    source('docs/firmware-verification.md');
  });
});

// 8. Try it
scenes.push((s, at, end) => {
  const p = (i, d = .7, late = 0) => ease((s - at[i] - late) / d);
  alpha(1 - p(2, .5), () => {
    alpha(p(0, .6) * (1 - p(1, .5)), () => {
      // Today: two tools, and a gap between them
      const step = (at[1] - at[0]) / 5;
      text('Today', W / 2, 150, 62, C.text, { align: 'center', weight: 600 });
      alpha(p(0, .5, step * .8), () => {
        box(100, 250, 620, 420, { edge: C.data, line: 3 }); text('One tool shows the wire', 134, 312, 34, C.text, { weight: 600 });
        wave(SDA, 140, 370, 540, 76, C.data, 1, { line: 4 }); wave(SCL, 140, 500, 540, 76, C.clock, 1, { line: 4 }); mixed([['It says ', C.soft], ['21', C.wrong]], 140, 636, 36);
      });
      alpha(p(0, .5, step * 2), () => {
        box(1200, 250, 620, 420, { edge: C.clock, line: 3 }); text('Another one shows the code', 1234, 312, 34, C.text, { weight: 600 });
        for (let k = 0; k < 7; k++) { text(28 + k, 1272, 372 + k * 44, 24, C.faint, { mono: true, align: 'right' }); g.fillStyle = '#2a3a56'; g.fillRect(1296 + (k % 3 ? 34 : 0), 354 + k * 44, 170 + rand(k + 3) * 280, 18); }
      });
      alpha(p(0, .6, step * 3), () => { text('?', 960, 560, 260, C.wrong, { align: 'center', weight: 700 }); text('and you guess what lies between', 960, 780, 46, C.soft, { align: 'center' }); });
      source('Drawing.');
    });
    alpha(p(1, .6), () => {
      // All 37 recorded waves run into the chip
      DATA.sealed.forEach(([id], i) => { const side = i % 2, k = Math.floor(i / 2), y = 90 + k * 48, x = side ? 1290 : 60, q = clamp((s - at[1] - k * .05) / 1.6); alpha(.75 * (1 - p(1, .8, 5) * .5), () => wave(DATA.waves[id], x, y, 570, 24, [C.data, C.clock, C.wrong, C.good, C.chip][i % 5], q, { line: 2, glow: 5, head: false })); });
      chip(960, 400, 330, { glow: 70 });
      text('37 protocols I did not pick', 960, 720, 46, C.text, { align: 'center', weight: 600 });
      alpha(p(1, .6, 3.4), () => { text('and from a wrong byte', 960, 790, 46, C.wrong, { align: 'center', weight: 600 }); text('to its line of code', 960, 848, 46, C.wrong, { align: 'center', weight: 600 }); });
    });
  });
  alpha(p(2, .6) * (1 - p(5, .6)), () => {
    alpha(1 - p(4, .5), () => {
      box(210, 130, 1500, 740, { r: 18, fill: '#f7f8fa', edge: '#d3dae4' }); g.save(); g.beginPath(); g.roundRect(211, 131, 1498, 738, 17); g.clip();
      g.fillStyle = '#e4e9f0'; g.fillRect(210, 130, 1500, 58); ['#f87171', '#fbbf24', '#34d399'].forEach((c, i) => { g.fillStyle = c; g.beginPath(); g.arc(246 + i * 30, 159, 9, 0, 7); g.fill(); });
      box(380, 142, 1100, 36, { r: 18, fill: '#fff', edge: null }); text('vigneshnagarajan.me/Chameleon-ASIC', 930, 168, 23, '#334155', { align: 'center' });
      g.beginPath(); g.rect(211, 188, 1498, 681); g.clip();
      const t0 = at[2], span = at[4] - .4 - t0, step = [0, .24, .5, .72].map(k => t0 + k * span);
      const k = step.findLastIndex(v => s >= v), im = IMAGES[`site${Math.max(0, k)}`], w = 1498;
      g.drawImage(im, 211, 188, w, w * im.height / im.width);
      const slide = ease((s - step[1] + .35) / .7); if (slide < 1 && k < 1 || k === 1 && slide < 1) { g.fillStyle = '#f7f8fa'; g.fillRect(211, 188, w, 700); g.drawImage(IMAGES.site0, 211, 188 - slide * 690, w, w * im.height / im.width); g.drawImage(IMAGES.site1, 211, 188 + (1 - slide) * 690, w, w * im.height / im.width); }
      const [bx, by] = SITE.stop, [ix, iy] = SITE.input, sc = w / SITE.width;
      const to = [[1300, 700], [211 + bx * sc, 188 + by * sc], [211 + ix * sc, 188 + iy * sc]];
      const m1 = ease((s - step[1] - .1) / Math.max(.4, step[2] - step[1] - .45)), m2 = ease((s - step[2] - .4) / .7);
      const mx = lerp(lerp(to[0][0], to[1][0], m1), to[2][0], m2), my = lerp(lerp(to[0][1], to[1][1], m1), to[2][1], m2);
      const tap = Math.max(0, 1 - Math.abs(s - step[2]) / .25);
      if (tap) alpha(tap * .5, () => { g.fillStyle = C.wrong; g.beginPath(); g.arc(mx, my, 46 * (1.3 - tap * .5), 0, 7); g.fill(); });
      g.fillStyle = '#111827'; g.strokeStyle = '#fff'; g.lineWidth = 3; g.beginPath(); [[0, 0], [0, 34], [9, 26], [15, 40], [21, 37], [15, 24], [26, 23]].forEach(([x, y], i) => i ? g.lineTo(mx + x, my + y) : g.moveTo(mx + x, my + y)); g.closePath(); g.stroke(); g.fill();
      g.restore();
      alpha(p(3, .5), () => { box(560, 896, 800, 84, { fill: '#12382a', edge: C.good, line: 3 }); text('This is the chip, compiled to JavaScript', 960, 950, 36, '#fff', { align: 'center', weight: 600 }); });
    });
    alpha(p(4, .5), () => {
      text('Claims and evidence', 120, 170, 62, C.text, { weight: 600 });
      const rows = [['Learns protocols it was not designed for', '37 of 37', 'A decoder can be more tolerant than a standard'], ['Finds the line behind a byte', '3,358 of 3,364', 'A program that hands the bus to DMA'], ['The hardware does what the model does', '81.9 million clocks', 'What both sides misread in the same way'], ['Answers Linux over a real cable', '2,000 of 2,000 pings', 'A cable driven by the chip\u2019s own pins']];
      ['Claim', 'Measured', 'What it does not prove'].forEach((h, i) => text(h, [120, 800, 1210][i], 262, 28, i === 2 ? C.wrong : C.soft, { weight: 600 }));
      rows.forEach((r, i) => alpha(ease((s - at[4] - .4 - i * .45) / .4), () => { const y = 290 + i * 142; box(100, y, 1720, 124, { r: 12 }); text(r[0], 128, y + 73, 32); text(r[1], 800, y + 75, 38, C.good, { weight: 700 }); text(r[2], 1210, y + 73, 27, C.text); }));
      source('docs/evidence.md has the full table, with a link to the run behind each number.');
    });
  });
  alpha(p(5, .6), () => {
    chip(960, 330, 280, { glow: 60 }); text('Chameleon', 960, 630, 104, C.text, { align: 'center', weight: 700 });
    text('github.com/vignesh-nagarajan-vn/Chameleon-ASIC', 960, 730, 40, C.data, { align: 'center' }); text('vigneshnagarajan.me/Chameleon-ASIC', 960, 790, 40, C.data, { align: 'center' });
    text('Vignesh Nagarajan. Code written by AI agents, decisions by me. Simulation, except the FPGA boards.', 960, 900, 28, C.soft, { align: 'center' });
  });
});

// The film: each scene over its section, with a short fade between them
function draw(t) {
  g.globalAlpha = 1; g.shadowBlur = 0; backdrop(t);
  TIMING.forEach((section, i) => {
    const s = t - section.start, last = i === TIMING.length - 1;
    if (s < 0 || s >= section.total) return;
    const a = Math.min(ease(s / .35), last ? 1 - ease((s - section.total + .5) / .5) : 1 - ease((s - section.total + .3) / .3));
    const z = 1 + .024 * s / section.total;
    g.save(); g.translate(W / 2, H / 2); g.scale(z, z); g.translate(-W / 2, -H / 2);
    alpha(a, () => scenes[i](s, section.beats, section.total)); g.restore();
  });
}
window.frame = (t, quality = .93) => { draw(t); return canvas.toDataURL('image/jpeg', quality).slice(23); };
