// Multi-channel view for the I2C and capture examples. Rows share one time
// axis. Stretches where no row changes for a long time are folded to a fixed
// width and marked with their length, so bus activity stays readable.
import {color as theme, onTheme} from './theme.js';

const canvas = document.querySelector('#logic');
const ctx = canvas.getContext('2d');
const $ = id => document.getElementById(id);
let view, segments, cursor, left, right;

export function showLogic(v) {
  view = v;
  cursor = null;
  segments = fold(v);
  $('signal').textContent = v.title;
  $('scale').textContent = v.scale;
  $('window').textContent = (v.to - v.from).toLocaleString('en-US') + ' clocks';
  draw();
}

function fold({rows, from, to, gap}) {
  const out = [];
  let start = from, quiet = from;
  for (let c = from + 1; c < to; c++) {
    if (rows.some(r => r.line[c] !== r.line[c - 1])) {
      if (gap && c - quiet > gap) {
        out.push({a: start, b: quiet + gap / 4, fold: false});
        out.push({a: quiet + gap / 4, b: c - gap / 4, fold: true});
        start = c - gap / 4;
      }
      quiet = c;
    }
  }
  out.push({a: start, b: to, fold: false});
  return out;
}

const time = c => (c * 1e6 / view.hz).toFixed(2) + ' µs';

function draw() {
  if (!view) return;
  const {ink: green, muted: gray, hit: amber, bad: red} = theme, colors = [green, gray, amber];
  const w = canvas.clientWidth, h = canvas.clientHeight;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = w * ratio;
  canvas.height = h * ratio;
  ctx.scale(ratio, ratio);
  left = w < 520 ? 64 : 92;
  right = w - 16;
  const foldWidth = 28;
  const live = segments.filter(s => !s.fold).reduce((n, s) => n + s.b - s.a, 0);
  const folds = segments.filter(s => s.fold).length;
  const scale = (right - left - folds * foldWidth) / live;
  let px = left;
  for (const s of segments) {
    s.x = px;
    s.w = s.fold ? foldWidth : (s.b - s.a) * scale;
    px += s.w;
  }
  const x = c => {
    const s = segments.find(s => c < s.b) ?? segments[segments.length - 1];
    return s.fold ? s.x + s.w / 2 : s.x + (Math.min(c, s.b) - s.a) * scale;
  };
  const text = (value, a, b, color = gray, size = 12, align = 'center') => {
    ctx.font = size + 'px Consolas, monospace';
    ctx.fillStyle = color;
    ctx.textAlign = align;
    ctx.textBaseline = 'middle';
    ctx.fillText(value, a, b);
  };
  const line = (a, b, c, d, color, width = 1) => {
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.beginPath();
    ctx.moveTo(a, b);
    ctx.lineTo(c, d);
    ctx.stroke();
  };
  const row = (h - 48) / view.rows.length;
  view.rows.forEach((r, k) => {
    const top = 18 + k * row, high = top + row * .38, low = top + row * .78;
    const color = colors[k % colors.length];
    text(r.name, left - 10, (high + low) / 2, color, 12, 'right');
    if (r.note) text(r.note, left - 10, (high + low) / 2 + 14, gray, 10, 'right');
    // Labels above the trace: bytes, ACKs, START and STOP.
    for (const l of r.labels ?? []) {
      const a = x(l.at), b = Math.max(x(l.end), a + 2);
      if (l.end > l.at) {
        ctx.fillStyle = l.bad ? theme.badwash : theme.band;
        ctx.fillRect(a, top + 2, b - a, row * .22);
        text(l.text, (a + b) / 2, top + 2 + row * .11, l.bad ? red : color, 12);
      } else {
        line(a, high - 4, a, low + 4, l.quiet ? gray : amber);
        text(l.text, a, low + 13, l.quiet ? gray : amber, 11);
      }
    }
    ctx.beginPath();
    let last;
    for (const s of segments) {
      if (s.fold) continue;
      for (let c = Math.floor(s.a); c < s.b; c++) {
        const level = r.line[c] ? high : low;
        if (last === undefined || c === Math.floor(s.a)) ctx.moveTo(x(c), level);
        else if (level !== last) { ctx.lineTo(x(c), last); ctx.lineTo(x(c), level); }
        last = level;
      }
      ctx.lineTo(s.x + s.w, last);
    }
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.8;
    ctx.stroke();
  });
  for (const s of segments.filter(s => s.fold)) {
    ctx.fillStyle = theme.faint;
    ctx.fillRect(s.x + 2, 14, s.w - 4, h - 44);
    text('≈', s.x + s.w / 2, h / 2 - 8, gray, 14);
    text(Math.round(s.b - s.a).toLocaleString('en-US'), s.x + s.w / 2, h - 22, gray, 9);
  }
  text(time(0), left, h - 8, gray, 11, 'left');
  text('+' + time(view.to - view.from), right, h - 8, gray, 11, 'right');
  if (cursor == null) {
    $('cursor').textContent = view.caption;
  } else {
    line(x(cursor), 14, x(cursor), h - 30, amber);
    $('cursor').textContent = '+' + (cursor - view.from).toLocaleString('en-US') + ' clk · ' +
      time(cursor - view.from) + ' · ' + view.rows.map(r => r.name + ' ' + r.line[cursor]).join(' · ');
  }
  canvas.setAttribute('aria-label', view.caption);
}

function clockAt(px) {
  const s = segments.find(s => px < s.x + s.w) ?? segments[segments.length - 1];
  if (px < left) return view.from;
  return Math.floor(s.fold ? (s.a + s.b) / 2 : s.a + (px - s.x) / s.w * (s.b - s.a));
}
function move(c) {
  if (!view) return;
  cursor = c == null ? null : Math.min(view.to - 1, Math.max(view.from, c));
  draw();
}
canvas.onpointermove = e => move(clockAt(e.offsetX));
canvas.onpointerleave = canvas.onblur = () => move(null);
canvas.onkeydown = e => {
  if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
    e.preventDefault();
    move((cursor ?? view.from) + (e.key === 'ArrowLeft' ? -1 : 1));
  }
};
onTheme(draw);
new ResizeObserver(() => requestAnimationFrame(draw)).observe(canvas);
