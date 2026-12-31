// The page around the board. The board itself runs in worker.js.
import {GPIO, uiOf, uoOf, uioOf} from './board.mjs';
import {Terminal} from './terminal.mjs';

const $ = id => document.getElementById(id);
const steps = fetch('steps.json').then(r => r.json());
const PINS = [];
for (const [port, name] of [['ui', 'ui_in, to the chip'], ['uio', 'uio, both ways'], ['uo', 'uo_out, from the chip']]) {
  const box = document.createElement('fieldset');
  box.innerHTML = `<legend>${name}</legend>`;
  for (let n = 0; n < 8; n++) {
    const pin = {name: port + n, gpio: GPIO[port][n], button: document.createElement('button')};
    pin.button.type = 'button';
    pin.button.className = 'b-pin';
    pin.button.innerHTML = `<i></i>${n}`;
    pin.button.setAttribute('aria-label', `${port}[${n}], show it below`);
    pin.button.addEventListener('click', () => choose(pin.name));
    box.append(pin.button);
    PINS.push(pin);
  }
  $('headers').append(box);
}
const pinOf = name => PINS.find(p => p.name === name);

// ---------------------------------------------------------------- the digit
const SEGMENTS = ['M14 8h28l-5 7H19z', 'M44 11v32l-6-4V18z', 'M43 49v32l-6-7V53z', 'M14 88h28l-5-7H19z',
  'M12 49v32l6-7V53z', 'M12 11v32l6-4V18z', 'M16 46l5-4h14l5 4-5 4H21z'];
$('digit').innerHTML = SEGMENTS.map(d => `<path d="${d}"/>`).join('') + '<circle cx="54" cy="84" r="5"/>';

// ---------------------------------------------------------------- the pins in the picture
let chosen = ['ui7', 'ui6', 'ui5', 'uo7'];
function choose(name) {
  chosen = chosen.includes(name) ? chosen.filter(p => p !== name) : [...chosen, name].slice(-8);
  mark();
}
function mark() {
  for (const p of PINS) p.button.setAttribute('aria-pressed', chosen.includes(p.name));
  $('wave').style.height = Math.max(3, chosen.length) * 46 + 34 + 'px';
  $('wave').setAttribute('aria-label', 'Levels over time of ' + (chosen.join(', ') || 'no pin'));
  draw();
}

// ---------------------------------------------------------------- break a pin
for (const [level, label] of [[0, '0 V'], [1, '3.3 V']]) {
  const group = document.createElement('optgroup');
  group.label = 'Held at ' + label;
  for (const p of PINS) group.append(new Option(`${p.name.slice(0, -1)}[${p.name.slice(-1)}] at ${label}`, `${p.name}=${level}`));
  $('broken').append(group);
}
// All projects share the ui and uo pins, and the board needs them to find this one. So the
// break is behind the pin, on the project's side. See board/README.md.
const wire = name => name.startsWith('uio') || !name ? name : 'project.' + name;
$('broken').addEventListener('change', () => {
  const [name, level] = $('broken').value.split('=');
  for (const p of PINS) p.button.classList.toggle('broken', p.name === name);
  worker?.postMessage({stick: [wire(name), +level]});
});

// ---------------------------------------------------------------- the console
const terminal = new Terminal();
function show() {
  const box = $('console'), low = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  box.replaceChildren(...terminal.lines.map((text, k) => {
    const line = document.createElement('span');
    const verdict = /^\S.*? +(PASS|FAIL)\b/.exec(text);
    if (verdict && !text.startsWith('===')) line.className = verdict[1].toLowerCase();
    line.textContent = text + (k < terminal.lines.length - 1 ? '\n' : '');
    return line;
  }));
  if (low) box.scrollTop = box.scrollHeight;
}

// ---------------------------------------------------------------- running
const TITLES = {protocol: 'Protocol', selftest: 'Self-test', uart: 'UART', thermometer: 'Thermometer', stopbus: 'Breakpoint', strip: 'LEDs'};
const SHOWN = {protocol: ['uio0', 'uo7'], selftest: ['ui7', 'ui6', 'ui5', 'uo7'], uart: ['uio0', 'uo7'], thermometer: ['uio0', 'uio1', 'uo7'], stopbus: ['uio0', 'uio1', 'uio2', 'uio3', 'uo6'], strip: ['uio0', 'uo7']};
const LAST = {protocol: 'uio0', selftest: 'ui6', thermometer: 'uio0', strip: 'uio0'};     // the pin to look at afterwards
const ROWS = 38;                                         // of the self-test
const typists = document.querySelectorAll('.b-type button');  // each types what is written on it
const JOBS = ['selftest', 'uart', 'thermometer', 'stopbus', 'strip', 'load'];           // the buttons
let spoken = null;                                       // what the chip speaks: about in a file of p/
let worker = null, atPrompt = false, job = null, waiting = null;
function turnOn() {
  if (worker) return;
  $('state').textContent = 'Loading the board';
  worker = new Worker('worker.js', {type: 'module'});
  worker.onmessage = ({data}) => {
    if (data.serial) heard(data.serial);
    if (data.state) state(data.state);
    if (data.picture) { picture = data.picture; asked = false; draw(); if (again) { again = false; look(); } }
    if (data.moved) { span = SPANS.find(s => s >= data.moved.span * 1.15) ?? SPANS.at(-1); hold(true); end = data.moved.end + span * .06; look(); }
    if (data.byte) { span = 2e5; hold(true); end = data.byte + 4e4; look(); }
    if (data.ready) { $('state').textContent = 'MicroPython starts'; $('stop').disabled = false; busy(true); }
    if (data.error) failed(data.error);
  };
  worker.onerror = event => failed(event.message || 'this browser cannot run it');
  const [name, level] = $('broken').value.split('=');
  if (name) worker.postMessage({stick: [wire(name), +level]});
  worker.postMessage({start: true});
}
function failed(why) {
  $('state').textContent = 'The board could not start: ' + why;
  for (const id of [...JOBS, 'stop']) $(id).disabled = true;
}
function busy(on) { worker.postMessage({busy: on}); }

function heard(text) {
  terminal.write(text);
  show();
  const last = terminal.lines.at(-1);
  const before = atPrompt;
  atPrompt = last === '>>> ';
  if (job) {
    const rows = terminal.lines.slice(job.from).filter(t => !t.startsWith('===')).map(t => /^\S.*? +(PASS|FAIL)\b/.exec(t)?.[1]).filter(Boolean);
    const bad = rows.filter(r => r === 'FAIL').length;
    job.rows = rows.length;
    $('score').textContent = rows.length ? `${rows.length - bad} PASS, ${bad} FAIL` : '';
  }
  if (atPrompt && !before) idle();
}
function idle() {
  busy(false);
  for (const id of JOBS) $(id).disabled = false;
  for (const e of [...$('prompt').elements, ...typists]) e.disabled = false;
  if (waiting) { const next = waiting; waiting = null; run(next); return; }
  $('stop').disabled = true;
  const well = job?.name === 'uart' && $('score').textContent === '2 PASS, 0 FAIL' ? '. The chip sent Hello and read it back' : '';
  $('state').textContent = job ? `${job.title}: done in ${((now - job.began) / 1e9).toFixed(0)} s of the board${well}` : 'Ready';
  const last = {uart: 'uio0', stopbus: 'uio2'}[job?.name];
  if (last) worker.postMessage({last: pinOf(last).gpio});         // show the last letter, or how the bus stopped
  else if (job) worker.postMessage({busiest: pinOf(LAST[job.name]).gpio});        // or the last thing that moved
  else if (!$('on-stopbus').hidden) worker.postMessage({busiest: pinOf('uio0').gpio});        // what MicroPython reads after go(91)
  job = null;
}
let now = 0;
async function run(name) {
  turnOn();
  for (const id of JOBS) $(id).disabled = true;
  if (!atPrompt) { waiting = name; return; }
  const code = name === 'protocol' ? (await steps).start + spoken.code : (await steps)[name];
  chosen = SHOWN[name]; mark();
  const device = {thermometer: 'thermometer', stopbus: 'behind', strip: 'strip'}[name] || '';
  $('on-reader').hidden = name !== 'protocol';
  heardFrames([]);
  $('on-thermometer').hidden = name !== 'thermometer' && name !== 'stopbus';
  $('its-wires').textContent = name === 'stopbus' ? 'uio[2] SCL, uio[3] SDA' : 'uio[0] SCL, uio[1] SDA';
  for (const id of ['strip', 'stopbus']) $('on-' + id).hidden = name !== id;
  worker.postMessage(name === 'protocol' ? {reader: spoken.name} : {attach: device});
  if (name === 'thermometer' || name === 'stopbus') warm();
  if (held) hold(false);
  span = 2e8;
  job = {name, title: TITLES[name], began: now, from: terminal.lines.length, rows: 0};
  $('stop').disabled = false;
  $('score').textContent = '';
  atPrompt = false;
  busy(true);
  worker.postMessage({type: '\x05' + code.replaceAll('\n', '\r') + '\x04'});
}
for (const id of JOBS) if (id !== 'load') $(id).addEventListener('click', () => run(id));

// ---------------------------------------------------------------- a protocol, and a circuit that reads it
const pick = () => { $('number').hidden = $('number').disabled = $('protocol').value !== ''; };
$('protocol').addEventListener('change', pick);
pick();
$('speak').addEventListener('submit', async event => {
  event.preventDefault();
  const name = $('protocol').value || String(+$('number').value);
  let about;
  try { ({about} = await import(`./p/${name}.mjs`)); }
  catch { $('state').textContent = `Protocol ${name} could not be loaded`; return; }
  if (about.refused) {
    $('state').textContent = `${about.title}: the compiler refuses it, ${about.refused}. A circuit of its own could speak it. The chip cannot.`;
    return;
  }
  spoken = about;
  $('reader-title').textContent = 'A circuit that reads only: ' + about.title;
  $('sheet').textContent = about.sheet;
  run('protocol');
});
let shownFrames = '';
function heardFrames(frames) {
  const text = JSON.stringify(frames);
  if (text === shownFrames) return;
  shownFrames = text;
  $('reads').replaceChildren(...(frames.length ? frames : [null]).map(f => {
    const line = document.createElement('li');
    line.className = !f ? '' : f.ok ? 'pass' : 'fail';
    line.textContent = !f ? 'It has read nothing yet' : f.ok ? 'It reads ' + f.values.join(' ') : 'A frame with a mistake in it';
    return line;
  }));
}
function warm() {
  const celsius = +$('celsius').value;
  $('degrees').textContent = celsius.toFixed(1) + ' °C';
  worker?.postMessage({celsius});
}
$('celsius').addEventListener('input', warm);
$('stop').addEventListener('click', () => { waiting = null; worker.postMessage({type: '\x03'}); });
const past = [];
let back = 0;
for (const b of typists) b.addEventListener('click', () => {
  if (held) hold(false);
  if (atPrompt) { $('command').value = b.textContent; $('prompt').requestSubmit(); }
});
$('prompt').addEventListener('submit', event => {
  event.preventDefault();
  const text = $('command').value;
  if (text) past.push(text);
  back = past.length;
  $('command').value = '';
  atPrompt = false;
  for (const b of typists) b.disabled = true;            // until the prompt is back
  $('stop').disabled = false;
  worker.postMessage({type: text + '\r'});
});
$('command').addEventListener('keydown', event => {
  if (event.ctrlKey && 'cd'.includes(event.key) && !getSelection().toString()) {
    event.preventDefault();
    atPrompt = false;
    worker.postMessage({type: event.key === 'c' ? '\x03' : '\x04'});
  } else if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
    event.preventDefault();
    back = Math.max(0, Math.min(past.length, back + (event.key === 'ArrowUp' ? -1 : 1)));
    $('command').value = past[back] || '';
  }
});

function state(s) {
  now = s.now;
  for (const p of PINS) p.button.classList.toggle('high', !!(s.levels >> p.gpio & 1));
  const digit = uoOf(s.levels);
  [...$('digit').children].forEach((e, k) => e.classList.toggle('on', !!(digit >> k & 1)));
  if (s.lights) {
    const colors = s.lights.map(v => [v >> 8 & 255, v >> 16, v & 255]);       // GRB on the wire
    // The colors are dim so that a strip on USB is not too bright. On a screen they are not.
    colors.forEach(([r, g, b], k) => { $('lights').children[k].style.background = r + g + b ? `rgb(${[r, g, b].map(x => Math.min(255, x * 6)).join()})` : ''; });
    $('lights').setAttribute('aria-label', 'Four lights, red green blue: ' + colors.map(c => c.join(' ')).join(', '));
  }
  if (s.frames && spoken) heardFrames(s.frames.slice(-3));
  $('heart').textContent = (s.now / 1e9).toFixed(1) + ' s';
  $('clock').textContent = s.clock ? (s.clock / 1e6).toFixed(1) + ' MHz' : 'no clock';
  $('chipstate').textContent = s.selected ? (s.clocks / 1e6).toFixed(0) + ' M clocks' : 'not selected';
  $('asic').classList.toggle('on', s.selected);
  if (s.speed && job) $('state').textContent = `${job.title} runs${job.name === 'selftest' ? `, row ${Math.min(ROWS, job.rows + 1)} of ${ROWS}` : ''}, at ${s.speed.toFixed(1)} times the speed of a real board`;
  if (!held) look();
}

// ---------------------------------------------------------------- the picture
const canvas = $('wave');
let picture = null, asked = false, again = false, held = false, span = 2e8, end = 0;
const LEFT = 58;
const SPANS = [2e4, 5e4, 1e5, 2e5, 5e5, 1e6, 2e6, 5e6, 1e7, 2e7, 5e7, 1e8, 2e8, 5e8, 1e9, 2e9, 5e9, 1e10];
function look() {
  if (!worker) return;
  if (asked) { again = true; return; }
  asked = true;
  if (!held) end = now;
  worker.postMessage({look: {end, span, width: Math.max(10, Math.round((canvas.clientWidth - LEFT) * ratio()))}});
}
const ratio = () => Math.min(2, devicePixelRatio || 1);
function time(ns) { return ns >= 1e9 ? ns / 1e9 + ' s' : ns >= 1e6 ? ns / 1e6 + ' ms' : ns / 1e3 + ' µs'; }
function draw() {
  const r = ratio(), width = canvas.clientWidth, height = canvas.clientHeight;
  canvas.width = width * r; canvas.height = height * r;
  const c = canvas.getContext('2d'), style = getComputedStyle(document.documentElement);
  const ink = style.getPropertyValue('--ink'), muted = style.getPropertyValue('--muted'), line = style.getPropertyValue('--line');
  c.scale(r, r);
  c.font = '13px ' + style.getPropertyValue('--mono');
  $('span').textContent = time(span);
  // The grid: ten parts of the span
  c.fillStyle = muted; c.strokeStyle = line; c.lineWidth = 1;
  for (let k = 0; k <= 10; k++) {
    const x = LEFT + Math.round((width - LEFT - 1) * k / 10) + .5;
    c.beginPath(); c.moveTo(x, 0); c.lineTo(x, height - 24); c.stroke();
  }
  c.textAlign = 'right';
  c.fillText(picture ? (picture.end / 1e9).toFixed(span < 1e6 ? 6 : 4) + ' s' : '', width - 6, height - 7);
  c.textAlign = 'left';
  c.fillText(picture ? ((picture.end - picture.span) / 1e9).toFixed(span < 1e6 ? 6 : 4) + ' s' : '', LEFT, height - 7);
  chosen.forEach((name, row) => {
    const top = 12 + row * 46, bit = pinOf(name).gpio;
    c.fillStyle = ink;
    c.fillText(name, 10, top + 19);
    if (!picture) return;
    const {low, high} = picture, columns = low.length, y = [top + 28, top];
    c.strokeStyle = ink; c.lineWidth = 1.4;
    c.beginPath();
    let before = null;
    for (let k = 0; k < columns; k++) {
      const x = LEFT + k * (width - LEFT) / columns, up = high[k] >> bit & 1, down = low[k] >> bit & 1;
      if (up && down) { c.moveTo(x, y[0]); c.lineTo(x, y[1]); before = null; continue; }
      if (before === null || before !== up) c.moveTo(x, y[up]);
      c.lineTo(x + (width - LEFT) / columns, y[up]);
      before = up;
    }
    c.stroke();
  });
}
function zoom(by) {
  const k = Math.max(0, Math.min(SPANS.length - 1, SPANS.findIndex(s => s >= span) + by)), middle = end - span / 2;
  span = SPANS[k];
  if (held) end = middle + span / 2;
  look(); draw();
}
function hold(on) {
  held = on;
  $('hold').setAttribute('aria-pressed', on);
  $('hold').textContent = on ? 'Held' : 'Hold';
  look();
}
function move(ns) { if (!held) hold(true); end = Math.min(now, Math.max(span, end + ns)); look(); }
$('wider').addEventListener('click', () => zoom(1));
$('closer').addEventListener('click', () => zoom(-1));
$('hold').addEventListener('click', () => hold(!held));
canvas.addEventListener('keydown', event => {
  if (event.key === 'ArrowLeft') move(-span / 10);
  else if (event.key === 'ArrowRight') move(span / 10);
  else if (event.key === '+' || event.key === '=') zoom(-1);
  else if (event.key === '-') zoom(1);
  else return;
  event.preventDefault();
});
canvas.addEventListener('pointerdown', event => {
  let x = event.clientX;
  canvas.setPointerCapture(event.pointerId);
  canvas.onpointermove = e => { move((x - e.clientX) * span / (canvas.clientWidth - LEFT)); x = e.clientX; };
  canvas.onpointerup = canvas.onpointercancel = () => { canvas.onpointermove = null; };
});
addEventListener('resize', () => { draw(); look(); });
new MutationObserver(draw).observe(document.documentElement, {attributes: true, attributeFilter: ['data-theme']});
mark();

if (TITLES[location.hash.slice(1)] && location.hash !== '#protocol') run(location.hash.slice(1));    // a link such as #stopbus runs by itself
