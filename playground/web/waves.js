// The pins of a run on a canvas: edges in, one row a pin, with zoom.
import {at} from './signals.mjs';
import {color as theme, onTheme} from './theme.js';

const ROW = 58, TOP = 10, AXIS = 26;

export function waves(canvas, readout) {
  const ctx = canvas.getContext('2d');
  let view = null, from = 0, to = 1, cursor = null, left = 60, right = 100, drag = null;

  const us = c => (c / (view.hz / 1e6));
  const time = c => us(c).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2}) + ' µs';
  const x = c => left + (c - from) / (to - from) * (right - left);
  const clock = px => from + (px - left) / (right - left) * (to - from);

  function draw() {
    if (!view) return;
    const {ink: INK, muted: GRAY, edge: LIGHT, hit: HIT, bad: RED} = theme;
    const w = canvas.clientWidth, h = canvas.clientHeight, ratio = window.devicePixelRatio || 1;
    if (!w) return;
    canvas.width = w * ratio;
    canvas.height = h * ratio;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    left = Math.max(w < 520 ? 52 : 74, 14 + 8 * Math.max(...view.rows.map(r => r.name.length)));
    right = w - 10;
    const text = (value, a, b, color = GRAY, size = 12, align = 'center') => {
      ctx.font = `${size}px ui-monospace, "SF Mono", Consolas, monospace`;
      ctx.fillStyle = color;
      ctx.textAlign = align;
      ctx.textBaseline = 'middle';
      ctx.fillText(value, a, b);
    };
    // Time lines at round numbers.
    const span = us(to - from), raw = span / Math.max(2, (right - left) / (w < 520 ? 70 : 120)), power = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 5, 10].map(k => k * power).find(s => s >= raw), digits = Math.max(0, -Math.floor(Math.log10(step)));
    ctx.lineWidth = 1;
    for (let k = Math.ceil(us(from) / step); k * step <= us(to); k++) {
      const px = Math.round(x(k * step * view.hz / 1e6)) + .5;
      ctx.strokeStyle = theme.grid;
      ctx.beginPath();
      ctx.moveTo(px, TOP);
      ctx.lineTo(px, h - AXIS);
      ctx.stroke();
      if (px > left + 8 && px < right - 24) text((k * step).toFixed(digits), px, h - AXIS / 2, GRAY, 11);
    }
    text('µs', right, h - AXIS / 2, GRAY, 11, 'right');
    view.rows.forEach((row, r) => {
      const top = TOP + r * ROW, high = top + 22, low = top + 44;
      text(row.name, left - 10, high + 5, INK, 13, 'right');
      text(row.note, left - 10, high + 19, GRAY, 10, 'right');
      ctx.save();
      ctx.beginPath();
      ctx.rect(left, top, right - left, ROW);
      ctx.clip();
      for (const l of row.labels) {
        if (l.to < from || l.from > to) continue;
        const a = Math.max(x(l.from), left), b = Math.min(x(l.to), right);
        ctx.fillStyle = l.bad ? theme.badwash : theme.band;
        ctx.fillRect(a + .5, top + 1, Math.max(b - a - 1, 1), 16);
        ctx.font = '12px ui-monospace, "SF Mono", Consolas, monospace';
        const fits = [l.text, l.short].find(t => t && ctx.measureText(t).width < b - a - 3);
        if (fits) text(fits, (a + b) / 2, top + 9, l.bad ? RED : INK);
      }
      // Entries that are on the canvas, with the one before them.
      const edges = row.edges;
      let k = 0, end = edges.length;
      for (let low2 = 0, high2 = end; low2 < high2;) {
        const mid = (low2 + high2) >> 1;
        if (edges[mid][0] <= from) { k = mid; low2 = mid + 1; } else high2 = mid;
      }
      let last = null, column = -1, inColumn = 0;
      for (; k < end && edges[k][0] < to; k++) {
        const [t, v] = edges[k], y = v & 1 ? high : low, a = Math.max(x(t), left - 2);
        const b = k + 1 < end ? Math.min(x(edges[k + 1][0]), right + 2) : x(Math.min(view.clocks, to));
        // More than a few edges in one pixel look like a solid bar anyway.
        inColumn = Math.floor(a) === column ? inColumn + 1 : 0;
        column = Math.floor(a);
        if (inColumn > 3 && Math.floor(b) === column) { last = y; continue; }
        ctx.beginPath();
        ctx.strokeStyle = v & 2 ? INK : v & 4 ? GRAY : LIGHT;
        ctx.lineWidth = v & 2 ? 2 : 1.4;
        ctx.setLineDash(v & 6 ? [] : [3, 3]);
        if (last !== null && last !== y) { ctx.moveTo(a, last); ctx.lineTo(a, y); } else ctx.moveTo(a, y);
        ctx.lineTo(Math.max(b, a + .5), y);
        ctx.stroke();
        last = y;
      }
      ctx.setLineDash([]);
      ctx.restore();
    });
    if (cursor === null) {
      readout.textContent = `${time(from)} to ${time(to)}`;
    } else {
      ctx.strokeStyle = HIT;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x(cursor), TOP);
      ctx.lineTo(x(cursor), h - AXIS);
      ctx.stroke();
      const place = view.tick ? `tick ${Math.floor(cursor / view.tick).toLocaleString('en-US')}` : `clock ${cursor.toLocaleString('en-US')}`;
      readout.textContent = `${time(cursor)} · ${place} · `
        + view.rows.map(r => `${r.name} ${at(r.edges, cursor) & 1}`).join(' · ');
    }
  }
  const limit = () => {
    const width = Math.min(Math.max(to - from, 24), view.clocks);
    from = Math.min(Math.max(from, 0), view.clocks - width);
    to = from + width;
  };
  const move = c => { cursor = c === null ? null : Math.min(Math.max(Math.round(c), 0), view.clocks - 1); draw(); };
  const zoom = (factor, middle = cursor ?? (from + to) / 2) => {
    if (!view) return;
    const place = (middle - from) / (to - from), width = (to - from) * factor;
    from = middle - place * width;
    to = from + width;
    limit();
    draw();
  };

  canvas.onpointerdown = e => { if (view) drag = {px: e.offsetX, from, to}; };
  canvas.onpointermove = e => {
    if (!view) return;
    if (drag && e.buttons) {
      const shift = (drag.px - e.offsetX) / (right - left) * (drag.to - drag.from);
      [from, to] = [drag.from + shift, drag.to + shift];
      limit();
    }
    move(clock(e.offsetX));
  };
  canvas.onpointerup = canvas.onpointercancel = () => { drag = null; };
  canvas.onpointerleave = canvas.onblur = () => { drag = null; if (view) move(null); };
  canvas.onkeydown = e => {
    if (!view || e.ctrlKey || e.metaKey || e.altKey) return;
    const by = Math.max(1, (to - from) / (e.shiftKey ? 10 : 100));
    const keys = {
      ArrowLeft: () => step(-by), ArrowRight: () => step(by), Home: () => step(-Infinity), End: () => step(Infinity),
      '+': () => zoom(.5), '=': () => zoom(.5), '-': () => zoom(2),
    };
    if (!keys[e.key]) return;
    e.preventDefault();
    keys[e.key]();
  };
  function step(by) {
    move(Math.min(Math.max((cursor ?? from) + by, 0), view.clocks - 1));
    if (cursor < from || cursor > to) {
      const width = to - from;
      from = cursor - width / 2;
      to = from + width;
      limit();
      draw();
    }
  }
  onTheme(draw);
  new ResizeObserver(() => requestAnimationFrame(draw)).observe(canvas);

  return {
    zoom,
    show(next) {
      view = next;
      cursor = null;
      canvas.style.height = TOP + AXIS + ROW * next.rows.length + 'px';
      this.whole();
    },
    whole() { if (view) { [from, to] = [0, view.end]; limit(); draw(); } },
    look(a, b) { const m = (b - a) * .3; [from, to] = [a - m, b + m]; limit(); draw(); },
  };
}
