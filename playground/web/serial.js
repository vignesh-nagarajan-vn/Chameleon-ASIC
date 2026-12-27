// A command on a serial line, stopped in the chip that runs in this page
// (serial.mjs). Every edge comes from the chip's pins, every letter is decoded
// from the edges, and only the length of the rest is cut short.
import {el, LEFT, pin, RIGHT, WIDTH} from './hero.js';
import {letters} from './serial.mjs';

const $ = id => document.getElementById(id);
const REST = 5200;                      // clocks of page width for the rest

// Page positions for a line of `length` letters. The first part must not move
// when the second arrives, so the scale depends on the length alone.
export function place(run, bit, length) {
  const moves = [...run.sent, ...run.got].map(e => e[0]);
  const first = run.sent[1][0], sent = letters(run.sent, bit), got = letters(run.got, bit);
  const rest = sent.at(-1).to, again = got.length ? got[0].from : run.clock;
  const scale = (RIGHT - LEFT) / (length * 10.2 * bit * 2 + REST);
  const x = clock => LEFT + scale * (clock < rest ? clock - first
    : rest - first + Math.min(clock - rest, REST) * (clock < again ? 1 : 0)
      + (clock >= again ? REST + clock - again : 0));
  return {x, sent, got, rest: x(rest), again: LEFT + scale * (rest - first + REST),
          ms: (again - rest) / 60e3, end: Math.max(...moves)};
}

function draw(svg, run, bit, length) {
  const at = place(run, bit, length), done = at.got.length > 0;
  svg.replaceChildren();
  svg.setAttribute('viewBox', `0 0 ${WIDTH} 214`);
  const shade = el('g', {class: 'stop'}, svg);
  el('rect', {x: at.rest, y: 8, width: at.again - at.rest, height: 176}, shade);
  if (done) el('text', {x: (at.rest + at.again) / 2, y: 205, 'text-anchor': 'middle'}, shade, at.ms.toFixed(1) + ' ms');
  const clip = el('rect', {x: 0, y: 0, width: LEFT, height: 214},
                  el('clipPath', {id: 'sofar'}, el('defs', {}, svg)));
  const stop = done ? RIGHT : at.again, shown = [];
  for (const [name, top, edges, text, other] of [['Laptop', 24, run.sent, at.sent, at.got],
                                                 ['Server', 114, run.got, at.got, at.sent]]) {
    let path = `M${LEFT} ${top}`;
    for (const [clock, level] of edges.slice(1)) path += `H${at.x(clock).toFixed(1)}V${top + 26 * (1 - level)}`;
    path += `H${stop.toFixed(1)}`;
    el('path', {d: path, class: 'ghost'}, svg);
    el('path', {d: path, class: 'trace', 'clip-path': 'url(#sofar)'}, svg);
    text.forEach((l, i) => {
      const kind = l.letter === ' ' ? ' space' : '';
      const edited = done && other[i]?.letter !== l.letter ? ' edited' : '';
      const node = el('text', {x: (at.x(l.from) + Math.min(at.x(l.to - 1), RIGHT)) / 2, y: top + 56,
        'text-anchor': 'middle', class: `byte letter${kind}${edited}`}, svg,
        {' ': '\u00b7', '\n': '\u21b5'}[l.letter] || l.letter);
      shown.push({node, x: at.x(l.to - 1) - .5});
    });
  }
  const labels = el('g', {class: 'labels'}, svg);
  el('rect', {x: 0, y: 0, width: LEFT - 4, height: 214}, labels);
  for (const [name, top] of [['Laptop', 24], ['Server', 114]])
    el('text', {x: 0, y: top + 19, class: 'side'}, labels, name);
  pin(svg, labels);
  return {at, stop, to(x) {
    clip.setAttribute('width', x);
    shade.classList.toggle('on', x >= at.rest);
    shown.forEach(s => s.node.classList.toggle('on', x >= s.x));
  }};
}

function start(program) {
  const bit = program.examples.serial.bit, svg = $('linewires'), state = $('linestate');
  const type = $('type'), typed = $('typed'), send = type.querySelector('button');
  const change = $('change'), changed = $('changed'), log = $('linelog'), pane = svg.parentElement;
  const still = matchMedia('(prefers-reduced-motion: reduce)');
  const worker = new Worker('serial-worker.js', {type: 'module'});
  let text = '', asked = false, reached = LEFT;

  const say = line => {
    const row = document.createElement('div'), mine = line.startsWith('(gdb) ');
    if (mine) row.append(Object.assign(document.createElement('i'), {textContent: '(gdb) '}));
    row.append(mine ? line.slice(6) : line);
    log.append(row);
    log.parentElement.scrollTop = log.parentElement.scrollHeight;
  };
  const show = (words, held = false) => { state.textContent = words; state.className = held ? 'state held' : 'state'; };
  const play = (view, until, done) => {
    if (still.matches) { view.to(until); return done(); }
    let before = performance.now();
    const speed = (RIGHT - LEFT) / 4200;
    const step = now => {
      reached = Math.min(reached + speed * Math.min(now - before, 50), until);
      before = now;
      view.to(reached);
      pane.scrollLeft = reached / WIDTH * svg.clientWidth - pane.clientWidth * .7;
      pane.onscroll();                               // the names, in the same frame
      if (reached < until) requestAnimationFrame(step);
      else done();
    };
    view.to(reached);
    requestAnimationFrame(step);
  };
  const go = byVisitor => {
    text = typed.value;
    asked = byVisitor;
    send.disabled = true;
    log.replaceChildren();
    $('got').textContent = $('typedline').textContent = '';
    show('Line running');
    worker.postMessage({text});
  };
  type.onsubmit = e => { e.preventDefault(); go(true); };
  change.onsubmit = e => {
    e.preventDefault();
    const now = changed.value.padEnd(text.length);
    change.hidden = true;
    [...now].forEach((c, i) => {
      if (c !== text[i]) say(`(gdb) set var ((char *) $pc)[${i}] = '${c.replace(/['\\]/, '\\$&')}'`);
    });
    say('(gdb) continue');
    worker.postMessage({change: now});
  };
  worker.onerror = () => show('The simulation did not start');
  worker.onmessage = ({data}) => {
    if (data.error) { send.disabled = false; return show('The simulation failed: ' + data.error); }
    if (data.ready) go(false);
    if (data.held) {
      const {run, waiting} = data.held, letter = text[0].charCodeAt(0).toString(16).padStart(2, '0');
      const view = draw(svg, run, bit, text.length + 1);
      reached = LEFT;
      say(`(gdb) rwatch *(char *) 0x0a${letter}`);
      say('(gdb) continue');
      play(view, view.at.again, () => {
        show('Line stopped, your turn', true);
        say(`Hardware read watchpoint 1: *(char *) 0x0a${letter}`);
        say('(gdb) x/s $pc');
        say(JSON.stringify(waiting));
        changed.maxLength = text.length;
        changed.value = text === 'rm -rf /data' ? 'ls -rl /data' : text;
        change.hidden = false;
        if (asked) { changed.focus({preventScroll: true}); changed.select(); }
        log.parentElement.scrollTop = log.parentElement.scrollHeight;
      });
    }
    if (data.went) {
      const {run, got} = data.went, view = draw(svg, run, bit, text.length + 1);
      show('Line running');
      play(view, RIGHT, () => {
        $('got').textContent = got.trimEnd();
        $('typedline').textContent = `The laptop typed ${text}`;
        // On a narrow screen: the end of the one command and the start of the other.
        pane.scrollLeft = (view.at.rest + view.at.again) / 2 / WIDTH * svg.clientWidth - pane.clientWidth / 2;
        show('Line idle, no error');
        send.disabled = false;
      });
    }
  };
  worker.postMessage({program});
}

if (typeof document !== 'undefined') {
  const section = $('line');
  if (typeof Worker === 'undefined') section.hidden = true;
  else {
    // The second chip starts when somebody gets there.
    const watch = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      watch.disconnect();
      fetch('program.json').then(r => r.json()).then(start).catch(() => { section.hidden = true; });
    }, {rootMargin: '0px 0px -30% 0px'});
    watch.observe($('type'));
  }
}
