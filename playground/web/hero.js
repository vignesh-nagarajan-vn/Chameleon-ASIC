// Plays one recorded transfer of demos/breakpoints: both sides of the chip,
// from the pins. Nothing here is drawn by hand; the levels, the bytes and the
// length of each stop come from run.json (scripts/figures/breakpoint.json).
const $ = id => document.getElementById(id);
const NS = 'http://www.w3.org/2000/svg';
const HZ = 60e6;
const STOP = 20000;             // a longer quiet time is a stop, not a slow bit
const STOP_WIDTH = 2600;        // clocks of page width that a stop gets
const LEFT = 92, RIGHT = 1160, WIDTH = 1176;

const el = (name, attrs, parent, text) => {
  const node = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text != null) node.textContent = text;
  return parent.appendChild(node);
};

// Bytes and START clocks on one bus. Bit 0 of a sample is SCL, bit 1 SDA.
export function decode(run, shift) {
  const bytes = [], starts = [];
  let bits = [], prev = 3;
  for (const [clock, lines] of run) {
    const now = lines >> shift & 3;
    if (now & prev & 1 && (now ^ prev) & 2) {
      if (!(now & 2)) starts.push(clock);
      bits = [];
    } else if (now & 1 && !(prev & 1)) {
      bits.push([clock, now >> 1]);
      if (bits.length === 9) {
        const value = bits.slice(0, 8).reduce((v, b) => v << 1 | b[1], 0);
        bytes.push({from: bits[0][0], to: clock, value});
        bits = [];
      }
    }
    prev = now;
  }
  return {bytes, starts};
}

// The read half of the transfer, with page positions and the stops cut short.
export function layout(run) {
  const linux = decode(run, 0), sensor = decode(run, 2);
  const start = linux.starts[1] - 500;
  const points = [], stops = [];
  let at = start, x = 0;
  for (const [clock, lines] of run) {
    if (clock < start) continue;
    const gap = clock - at;
    if (gap > STOP) {
      stops.push({x, end: x + STOP_WIDTH, ms: gap / HZ * 1000});
      x += STOP_WIDTH;
    } else x += gap;
    points.push({clock, lines, x});
    at = clock;
  }
  const scale = (RIGHT - LEFT) / x;
  const px = v => LEFT + v * scale;
  for (const p of points) p.x = px(p.x);
  for (const s of stops) { s.x = px(s.x); s.end = px(s.end); }
  const place = clock => points.find(p => p.clock === clock).x;
  const seen = side => side.bytes.filter(b => b.from >= start)
    .map(b => ({...b, x: place(b.from), end: place(b.to)}));
  return {points, stops, linux: seen(linux), sensor: seen(sensor)};
}

function draw(svg, view) {
  svg.replaceChildren();
  const clip = el('clipPath', {id: 'played'}, el('defs', {}, svg));
  const window_ = el('rect', {x: 0, y: 0, width: LEFT, height: 300}, clip);
  const shades = view.stops.map(s => {
    const g = el('g', {class: 'stop'}, svg);
    el('rect', {x: s.x, y: 8, width: s.end - s.x, height: 252}, g);
    el('text', {x: (s.x + s.end) / 2, y: 282, 'text-anchor': 'middle'}, g, s.ms.toFixed(1) + ' ms');
    return g;
  });
  const values = [];
  for (const [name, shift, top, bytes] of [['Linux', 0, 26, view.linux], ['Sensor', 2, 154, view.sensor]]) {
    el('text', {x: 0, y: top + 42, class: 'side'}, svg, name);
    for (const [k, wire] of ['SCL', 'SDA'].entries()) {
      const y = top + 40 * k, level = lines => y + 24 * (1 - (lines >> shift + k & 1));
      el('text', {x: LEFT - 10, y: y + 17, 'text-anchor': 'end', class: 'wire'}, svg, wire);
      let last = level(view.points[0].lines), path = `M${LEFT} ${last}`;
      for (const p of view.points) {
        const next = level(p.lines);
        if (next !== last) path += `H${p.x.toFixed(1)}V${next}`;
        last = next;
      }
      path += `H${RIGHT}`;
      el('path', {d: path, class: 'ghost'}, svg);
      el('path', {d: path, class: 'trace', 'clip-path': 'url(#played)'}, svg);
    }
    bytes.forEach((b, i) => {
      const text = i === 0 ? `0x${(b.value >> 1).toString(16)} read` : String(b.value);
      const node = el('text', {x: (b.x + b.end) / 2, y: top + 92, 'text-anchor': 'middle',
                               class: i === 1 ? 'byte edited' : 'byte'}, svg, text);
      // A byte is known when its eighth bit is in, before the acknowledge.
      values.push({node, x: b.x + (b.end - b.x) * (i && name === 'Sensor' ? .25 : 1)});
    });
  }
  const head = el('line', {x1: LEFT, x2: LEFT, y1: 8, y2: 260, class: 'head'}, svg);
  return x => {
    window_.setAttribute('width', x);
    head.setAttribute('x1', x);
    head.setAttribute('x2', x);
    head.style.opacity = x < RIGHT ? 1 : 0;
    shades.forEach((g, i) => g.classList.toggle('on', x >= view.stops[i].x - .01));
    values.forEach(v => v.node.classList.toggle('on', x >= v.x));
  };
}

// The transcript, by the moment each line appears.
const ADDRESS = '*(unsigned char *) 0x480000';
function script(view) {
  const [first, second] = view.stops;
  const sent = view.sensor[1].value, got = view.linux[1].value;
  return {
    before: [`(gdb) rwatch ${ADDRESS}`, '(gdb) continue'],
    stops: [
      {hold: 5200, lines: [[0, `Hardware read watchpoint 1: ${ADDRESS}`], [300, `Value = ${sent}`],
                           [1900, `(gdb) set var ${ADDRESS} = ${got}`], [4000, '(gdb) stepi']]},
      {hold: 2200, lines: [[0, '0x00480001 in ?? ()'], [1100, '(gdb) continue']]}],
    result: `${got}000`, first, second,
  };
}

export function start(run) {
  const view = layout(run), svg = $('wires'), to = draw(svg, view), text = script(view);
  svg.setAttribute('viewBox', `0 0 ${WIDTH} 292`);
  const log = $('gdb'), answer = $('answer'), state = $('state'), button = $('replay');
  const still = matchMedia('(prefers-reduced-motion: reduce)');
  const pane = svg.parentElement;
  const follow = x => {                            // on a narrow screen
    pane.scrollLeft = x / WIDTH * svg.clientWidth - pane.clientWidth * .7;
  };
  const speed = (RIGHT - LEFT) / 7000;            // page units in a millisecond
  let frame = 0;

  const say = line => {
    const row = document.createElement('div');
    const typed = line.startsWith('(gdb) ');
    if (typed) row.append(Object.assign(document.createElement('i'), {textContent: '(gdb) '}));
    row.append(typed ? line.slice(6) : line);
    log.append(row);
  };
  const finish = () => {
    to(RIGHT);
    answer.textContent = text.result;
    state.textContent = 'Bus idle, no error';
    state.className = '';
    button.textContent = 'Play again';
  };
  const reset = () => {
    cancelAnimationFrame(frame);
    log.replaceChildren();
    text.before.forEach(say);
    answer.textContent = '';
    state.textContent = 'Bus running';
    state.className = '';
  };

  function play() {
    reset();
    if (still.matches) {
      text.stops.flatMap(s => s.lines).forEach(l => say(l[1]));
      finish();
      return;
    }
    button.textContent = 'Restart';
    let x = LEFT, stop = 0, held = 0, said = 0, before = performance.now();
    const step = now => {
      const passed = Math.min(now - before, 50);  // a hidden tab does not skip ahead
      before = now;
      const at = view.stops[stop], moving = !at || x < at.x;
      if (at && x >= at.x) {
        const {hold, lines} = text.stops[stop];
        x = at.x;
        state.textContent = 'Bus stopped by GDB';
        state.className = 'held';
        held += passed;
        while (said < lines.length && held >= lines[said][0]) say(lines[said++][1]);
        if (held >= hold) {
          x = at.end;
          stop++;
          held = said = 0;
          state.textContent = 'Bus running';
          state.className = '';
        }
      } else {
        x += speed * passed;
        if (at) x = Math.min(x, at.x);
      }
      to(Math.min(x, RIGHT));
      if (moving) follow(x);
      if (x < RIGHT) frame = requestAnimationFrame(step);
      else finish();
    };
    frame = requestAnimationFrame(step);
  }
  button.onclick = play;
  play();
}

if (typeof document !== 'undefined') {
  fetch('run.json').then(r => {
    if (!r.ok) throw new Error(r.status);
    return r.json();
  }).then(start).catch(() => { $('stage').hidden = true; });
}
