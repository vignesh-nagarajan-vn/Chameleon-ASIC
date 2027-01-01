// The opening of the page: from a byte on the bus to the line of C behind it.
// A recorded run of demos/wire-to-code (code.json, written by its export.py).
// Every level, value, line, call and variable below comes from that file.
// The functions at the top make text from it and need no browser, so
// test_code.mjs can check what the page says about every byte.
const REPO = 'https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/main/demos/wire-to-code/zephyr/';
const ZEPHYR = 'https://github.com/zephyrproject-rtos/zephyr/blob/';
const DEVICES = {0x48: 'sensor', 0x50: 'memory'};
const LONG = 900, HOLD = 9000;          // clocks: a longer quiet time is cut to this, and what the last stop gets
export const hex = n => '0x' + n.toString(16).toUpperCase().padStart(2, '0');
export const safe = text => String(text).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'})[c]);

export const register = at => (device(at) === 'memory' ? at.address : at.address >> 8) & 0xFF;
export const device = at => DEVICES[at.address >> 16];

// The bus as transfers, each made of the bytes that sigrok read. A byte owns the
// time from the clock pulse before it to its own last one.
export function transfers(run, names = DEVICES) {
  const {edges, parts} = run, out = [];
  let x = 0, n = 0, transfer;
  const points = edges.map(([gap, level], k) => ({x: x += k ? Math.min(gap, LONG) : 0, level}));
  const lows = points.map((p, k) => k).filter(k => k && !(points[k].level & 1) && points[k - 1].level & 1);
  const starts = parts.filter(p => p[2] !== 'repeat' && p[2] !== 'stop');
  const cut = k => {                              // where part k begins
    const [first, , kind] = starts[k];
    if (kind === 'start') return first - 1;
    return starts[k - 1][2] === 'start' ? null : lows.findLast(low => low <= first);
  };
  for (const [k, [, , kind, value]] of starts.entries()) {
    if (kind === 'start') {
      out.push(transfer = {parts: []});
      continue;
    }
    const from = cut(k) ?? starts[k - 1][0] - 1, next = starts[k + 1];
    const to = next ? next[2] === 'start' ? next[0] - 1 : cut(k + 1) : points.length - 1;
    transfer.parts.push({kind, value, ...slice(points, from, to), ...(kind === 'data' && {n: ++n})});
  }
  const last = points.at(-1);
  if (run.held) transfer.parts.push({kind: 'held', ...slice([{x: 0, level: last.level}, {x: HOLD, level: last.level}], 0, 1)});
  for (const t of out) {
    t.device = names[t.parts[0].value];
    t.read = t.parts.some(p => p.kind === 'from');
  }
  return out;
}

function slice(points, from, to) {
  const start = points[from].x, width = points[to].x - start;
  const path = (bit, top) => {
    const y = level => top + (level >> bit & 1 ? 0 : 22);
    let last = points[from].level, d = `M0 ${y(last)}`;
    for (let k = from + 1; k <= to; k++) {
      if ((points[k].level ^ last) >> bit & 1) d += `H${points[k].x - start}V${y(points[k].level)}`;
      last = points[k].level;
    }
    return d + `H${width}`;
  };
  return {width, sda: path(1, 4), scl: path(0, 42)};
}

// Where the program was when a byte was on the wire. main comes first.
export function behind(run, n, zephyr) {
  const at = run.places[n - 1], stack = at.stack.map(([name, path, line, whose]) => {
    const here = path.startsWith('shim/') || path === 'thermostat.c';
    return {name, path, line, whose, file: path.split('/').at(-1),
            link: (here ? REPO : ZEPHYR + zephyr + '/') + `${path}#L${line}`};
  });
  const mine = stack.find(frame => frame.whose === 'program');
  return {at, line: mine.line, name: mine.name, stack: stack.reverse(), variables: at.variables};
}

// What the page says. `asked`: the visitor asked who wrote the wrong byte.
export function sentence(run, n, {asked, repaired, source} = {}) {
  const {at, name} = behind(run, n), last = run.places.length;
  if (repaired && n === last) {
    const from = hex(register(run.places[2]));
    const line = source.split('\n').findIndex(text => new RegExp(`#define READING +${from}`).test(text)) + 1;
    return `The repaired program saves its readings from ${from} on, see line ${line}. Now the memory answers ${at.value}, as it should.`;
  }
  if (!repaired && n === last)
    return `The memory answers ${at.value}. It should be ${run.places[0].value}. The chip holds the clock, and this line of the program waits for it.`;
  const text = `${name}() ${at.kind === 'read' ? 'reads' : 'writes'} ${at.value} ${at.kind === 'read' ? 'from' : 'to'} `
    + (device(at) === 'sensor' ? 'the sensor.' : `${hex(register(at))} in the memory.`);
  if (!repaired && n === run.who) {
    const before = run.places[n - 2];
    return `${asked ? `${name}() did. ` : text + ' '}It saves the time and the temperature, ${at.value} degrees, as four bytes from ${hex(register(run.places[n - 4]))} on. A page of this memory ends at `
      + `${hex(register(before))}, so the fourth byte goes back to its start, ${hex(register(at))}. That is the limit.`;
  }
  return text;
}

export function busHtml(run, names = DEVICES, reg = register) {
  return '<div class="lines" aria-hidden="true"><span>SDA</span><span>SCL</span></div>' + transfers(run, names).map(t => {
    const units = t.parts.reduce((sum, p) => sum + p.width, 0);
    const parts = t.parts.map(p => {
      const wave = `<svg viewBox="0 0 ${p.width} 68" preserveAspectRatio="none" aria-hidden="true"><path d="${p.sda}"/><path d="${p.scl}"/></svg>`;
      const style = `style="flex-grow:${p.width}"`;
      if (p.kind === 'held') return `<span class="part held" ${style}>${wave}<b>held</b><small>${Math.round(run.held)} ms</small></span>`;
      if (p.kind !== 'data') {
        const name = p.kind === 'pointer' ? hex(p.value) : `${hex(p.value)} ${p.kind === 'to' ? 'W' : 'R'}`;
        return `<span class="part" ${style}>${wave}<i>${name}</i></span>`;
      }
      const at = run.places[p.n - 1], place = hex(reg(at)), who = names[at.address >> 16];
      const label = `Byte ${p.n}: ${at.kind} ${p.value}, ${who}, ${place}`;
      return `<button class="part" type="button" data-n="${p.n}" ${style} aria-label="${label}">${wave}<b>${names === DEVICES ? p.value : hex(p.value)}</b><small>${names !== DEVICES || t.device === 'memory' ? '<span>at </span>' + place : ''}</small></button>`;
    }).join('');
    return `<div class="transfer" style="--units:${Math.round(units)}"><span class="what">${t.read ? 'Read' : 'Write'} ${t.device}</span><div class="parts">${parts}</div></div>`;
  }).join('');
}

export function sourceHtml(source, line) {
  return source.trimEnd().split('\n').map((text, k) =>
    `<div${k + 1 === line ? ' class="on" aria-current="true"' : ''}><i>${k + 1}</i><code>${safe(text) || ' '}</code></div>`).join('');
}

export function lineHtml(source, line) {
  return `<i>${line}</i><code>${safe(source.split('\n')[line - 1].trim())}</code>`;
}

export function stackHtml({stack, line}) {
  return stack.map(f => `<li class="${f.whose}${f.whose === 'program' && f.line === line ? ' on' : ''}"><b>${safe(f.name)}</b><a href="${safe(f.link)}" title="${safe(f.path)}">${safe(f.file)}:${f.line}</a><span>${f.whose === 'program' ? 'mine' : f.path.startsWith('shim/') ? 'mine, for Zephyr' : f.whose}</span></li>`).join('');
}

export function variablesHtml({variables}) {
  return Object.entries(variables).map(([name, value]) =>
    `<div><dt>${safe(name)}</dt><dd>${value === null ? '<i>optimized out</i>' : safe(value)}</dd></div>`).join('');
}

function start(data) {
  const $ = id => document.getElementById(id), stage = $('code');
  const last = data.runs.bug.places.length;
  const wrong = data.runs.bug.places[last - 1].value;
  let run, view;
  const still = matchMedia('(prefers-reduced-motion: reduce)');

  function show(n, how = {}) {
    view = {n, repaired: view?.repaired, ...how};
    const now = behind(run, n, data.zephyr), live = n === last;
    stage.classList.toggle('repaired', !!view.repaired);
    for (const button of $('bus').querySelectorAll('button')) {
      const k = Number(button.dataset.n);
      button.setAttribute('aria-pressed', k === n);
      button.classList.toggle('later', k > n);
      button.classList.toggle('wrong', !view.repaired && (k === last || view.asked && k === run.who));
    }
    $('bus').querySelector('.part.held').classList.toggle('later', !live);
    $('says').textContent = sentence(run, n, {...view, source: data.source});
    $('theline').innerHTML = lineHtml(data.source, now.line);
    $('listing-c').innerHTML = sourceHtml(data.source, now.line);
    $('stack').innerHTML = stackHtml(now);
    $('variables').innerHTML = variablesHtml(now);
    $('gdbdid').textContent = live ? 'backtrace' : view.asked ? 'reverse-continue' : `reverse-stepi${last - n > 1 ? ' ' + (last - n) : ''}`;
    $('when').textContent = view.repaired ? live ? 'The repaired program, recorded too' : 'The repaired program, earlier'
      : live ? 'Now: the bus is paused on the wrong byte' : 'The past: GDB went back to this byte';
    $('when').classList.toggle('held', !view.repaired && live);
    $('ask').textContent = view.repaired ? 'Start again' : view.asked ? 'Show the repaired program' : `Who wrote the ${wrong}?`;
    // Only the listing scrolls, never the page
    const pane = $('listing-c'), row = pane.querySelector('.on');
    pane.scrollTo({top: row.offsetTop - 4 * parseFloat(getComputedStyle(row).lineHeight), behavior: still.matches || how.first ? 'auto' : 'smooth'});
  }
  function load(name, how) {
    run = data.runs[name];
    $('bus').innerHTML = busHtml(run);
    show(last, {repaired: name === 'fixed', asked: false, ...how});
  }
  const mine = () => {
    $('ask').onclick = ask;
    $('bus').onclick = choose;
    $('bus').onkeydown = step;
    $('cfile').textContent = data.file;
    $('recorded').textContent = `Recorded on ${data.recorded}`;
    stage.classList.remove('real');
    $('listing-c').onclick = $('listing-c').onkeydown = null;
    $('listing-c').removeAttribute('role');
  };
  const ask = () => {
    if (view.repaired) load('bug');
    else if (view.asked) load('fixed');
    else show(run.who, {asked: true});
  };
  const choose = e => {
    const button = e.target.closest('button');
    if (button) show(Number(button.dataset.n), {asked: !view.repaired && view.asked && Number(button.dataset.n) === run.who});
  };
  const step = e => {
    const by = {ArrowLeft: -1, ArrowRight: 1}[e.key], from = Number(e.target.dataset?.n);
    if (!by || !from || from + by < 1 || from + by > last) return;
    e.preventDefault();
    $('bus').querySelector(`[data-n="${from + by}"]`).focus();
    show(from + by, {asked: false});
  };
  // Bugs that others made and repaired. Their code and recordings load on a click.
  // The page about them starts with the one that data-first names.
  let wanted;
  $('cases')?.addEventListener('click', e => {
    const button = e.target.closest('button');
    if (button) turn(button);
  });
  async function turn(button) {
    const name = button.dataset.case;
    wanted = name;
    for (const other of $('cases').querySelectorAll('button')) other.setAttribute('aria-pressed', other === button);
    if (!name) {
      mine();
      load('bug');
      return;
    }
    try {
      const [{open}, bug] = await Promise.all([import('./bugs.js'), fetch(`bug-${name}.json`).then(r => r.ok ? r.json() : Promise.reject(r.status))]);
      if (wanted === name) open(bug, stage);
    } catch (error) {
      console.error(error);
      if (wanted === name) $('says').textContent = 'This recording did not load. Reload the page to try again.';
    }
  }
  mine();
  const first = $('cases')?.dataset.first;
  if (first) turn($('cases').querySelector(`[data-case="${first}"]`));
  else load('bug', {first: true});
}

if (typeof document !== 'undefined' && document.getElementById('variables')) {        // not on the page of who.js
  fetch('code.json').then(r => {
    if (!r.ok) throw new Error(r.status);
    return r.json();
  }).then(start).catch(error => {
    console.error(error);
    document.getElementById('code').hidden = true;
    document.getElementById('codepicture').hidden = false;
  });
}
