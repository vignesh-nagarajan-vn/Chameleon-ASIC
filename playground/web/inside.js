// "Look inside": the recorded scenes of stage.js with everything in the visitor's hand.
import {COLORS, Stage, base, loadDie, loadScene} from './stage.js';
import {unpack} from './die.mjs';

const $ = id => document.getElementById('in-' + id);
const LIST = [
  ['uart', 'UART', 'The letters H and i at 1 Mbit/s. One engine counts the time of each bit and puts it on the pin.'],
  ['usb', 'USB', 'A packet of a low-speed device with the letters H and i. The engine hands over the bytes, and lane 0 makes the line code, the stuffed bits and the checksum.'],
  ['pd', 'USB charger', 'USB Power Delivery: a charger offers 5 V and 20 V to a laptop, at four times the real rate. Lane 0 makes the line code, lane 1 the checksum. On the sealed list.'],
  ['break', 'Stop a wire', 'I2C runs through the chip. A sensor sends 21, and a breakpoint waits for that byte. The chip holds the clock line, and the bus waits until you let go.'],
  ['mdio', 'MDIO', 'The line that sets up an Ethernet part. One engine writes and reads its registers. On the sealed list.'],
  ['i2s', 'I2S', 'Sound from a chip to a loudspeaker. On the sealed list.'],
  ['sdcard_sd', 'SD card', 'Commands to an SD card. One engine makes the clock, another one the command, and lane 0 the checksum. On the sealed list.'],
  ['aud', 'AUD', 'The trace port of a Renesas processor. The chip is the processor, and tells where its program jumps. On the sealed list.'],
  ['ir_nec', 'Infrared', 'A key of a remote control, 500 times faster than in life. On the sealed list.'],
  ['dali', 'DALI', 'Lamps in a building, 64 times faster than in life. On the sealed list.'],
];
// The other 30 of the sealed list. What the chip does in each is the chip test that playground/record.py names.
const MORE = [
  ['am230x', 'AM230x', 'The chip asks a sensor for temperature and humidity, over one wire.'],
  ['avr_pdi', 'AVR PDI', 'The chip is a programmer and talks to an AVR microcontroller.'],
  ['caliper', 'Caliper', 'The chip is a digital caliper that sends its reading.'],
  ['cec', 'HDMI-CEC', 'The line in an HDMI cable that lets one remote control serve all devices. The chip sends.'],
  ['cjtag', 'cJTAG', 'A debug port with two wires in place of four. The chip is the debugger.'],
  ['dcf77', 'DCF77', 'The time signal of a German radio transmitter. One engine is the transmitter, another one the clock that hears it.'],
  ['dmx512', 'DMX512', 'Stage lights. The chip is the desk that sets their levels.'],
  ['dsi', 'DSI', 'Lamps again, with the protocol that came before DALI. The chip sends the levels.'],
  ['em4100', 'EM4100', 'The chip is an RFID tag that says its number again and again.'],
  ['em4305', 'EM4305', 'The chip is an RFID reader that writes to a tag. It makes the field and the gaps in it.'],
  ['ir_rc5', 'RC-5', 'A key of a remote control, as Philips codes it.'],
  ['ir_rc6', 'RC-6', 'A key of a remote control, with the newer code of Philips.'],
  ['ir_sirc', 'Sony SIRC', 'A key of a remote control, as Sony codes it.'],
  ['lin', 'LIN', 'The simple bus of a car, for windows and seats. The chip is the commander.'],
  ['microwire', 'Microwire', 'The chip reads and writes a small memory with four wires.'],
  ['modbus', 'Modbus', 'Machines in a factory. One engine sends, another one receives.'],
  ['morse', 'Morse', 'The chip sends Morse code.'],
  ['onewire_link', '1-Wire', 'Sensors and keys on one wire that also powers them. The chip is the controller.'],
  ['pjdl', 'PJDL', 'A link over a single wire between small boards. The chip receives and says that it did.'],
  ['qi', 'Qi', 'Wireless charging. The chip is the phone, and tells the charger what it needs.'],
  ['rc_encode', 'PT2262', 'The button of a radio remote control, for a door or a socket.'],
  ['sae_j1850_vpw', 'J1850 VPW', 'The diagnosis bus of older American cars.'],
  ['sda2506', 'SDA 2506', 'The chip writes and reads an old Siemens memory over three wires.'],
  ['sdq', 'SDQ', 'The chip asks a battery who it is, over one wire.'],
  ['sle44xx', 'SLE 44xx', 'The chip starts a memory card with contacts and reads its first answer.'],
  ['swim', 'SWIM', 'The chip is the debugger of an STM8 microcontroller.'],
  ['t55xx', 'T55xx', 'The chip is an RFID reader. It writes to a tag with gaps in its field.'],
  ['tdm_audio', 'TDM audio', 'Eight channels of sound on one wire, in both directions at once.'],
  ['tlc5620', 'TLC5620', 'The chip sets the four voltages of a converter.'],
  ['wiegand', 'Wiegand', 'A card reader at a door. One engine is the reader, another one the controller behind it.'],
].map(([id, name, text]) => [id, name, `${text} On the sealed list.`]);
const BLOCKS = {none: 'No single block', pipeline: 'Pipeline of the engines', crossbar: 'Pin crossbar', host: 'Host port and registers', memory: 'Program memory', lane0: 'Lane 0', lane1: 'Lane 1'};
const FIELDS = {
  pc: 'program counter', x: 'register X', y: 'register Y', osr: 'output shift register', osr_bits: 'bits left to send', isr: 'input shift register', isr_bits: 'bits received', acc: 'clock divider',
  delay: 'delay counter', state: 'run or stop', stk0: 'return address', stk1: 'return address', sp: 'stack pointer', tmo: 'time limit', wcnt: 'wait counter or loaded word', tcnt: 'time limit counter or loaded word',
  mop: 'waiting load or store', maddr: 'its address', prev_in: 'last value of the pins', lsel: 'chosen lane', Settings: 'settings from the host',
};
let stage, scene, playing = true, frame = 0, last = 0, picked = -1, names, held = false, free = false, index, speed = 0;

const pace = () => { const v = Math.round(4 * 10 ** (+$('speed').value / 100 * 3)); $('pace').textContent = `${v.toLocaleString('en-US')} clocks a second`; return v; };
const holding = () => scene.name === 'break' && !free && stage.at >= scene.cuts[0][0];

async function choose(name) {
  const entry = [...LIST, ...MORE].find(l => l[0] === name) ?? LIST[0];
  $('state').textContent = 'Loading the recording';
  document.querySelectorAll('#in-list button').forEach(b => b.setAttribute('aria-pressed', b.dataset.name === entry[0]));
  $('more').value = MORE.includes(entry) ? entry[0] : '';
  const next = await loadScene(entry[0]);
  scene = next; counted = [-1, 0]; free = held = false; stage.view.dark(); stage.play(scene);
  $('state').textContent = '';
  $('name').textContent = scene.title.replace(/(^|\s)(?!a\s)([a-z])(?=[a-z]*(\s|,|$))/g, (_, gap, first) => gap + first.toUpperCase());  // a heading is in title case
  $('about').replaceChildren(entry[2] + ' ', link(`programs/${scene.program}.cham`, `The program, ${scene.words} words`), '. Hardware changed: 0 lines.');
  $('wave').style.height = `${22 + Math.min(44, 220 / scene.pins.length) * scene.pins.length}px`;
  $('wave').setAttribute('aria-valuemax', scene.clocks - 1);
  history.replaceState(null, '', '#' + entry[0]);
  places(); step(0); go();
}
function link(path, text) { const a = document.createElement('a'); a.href = 'https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/main/' + path; a.textContent = text; return a; }

function places() {
  const box = document.getElementById('ld-places'), e = scene.engines;
  const texts = {memory: ['Program memory', COLORS.memory], crossbar: ['Pin crossbar', COLORS.crossbar], host: ['Host port', COLORS.host], engine: [e.length > 1 ? `Engines ${e.join(' and ')}` : `Engine ${e[0]}`, COLORS.engines[e[0]]], lane0: ['Lane 0', COLORS.lane0], lane1: ['Lane 1', COLORS.lane1]};
  box.replaceChildren(...Object.entries(texts).map(([b, [t, c]]) => { const s = document.createElement('span'), i = document.createElement('i'); s.dataset.block = b; s.className = 'on'; s.style.setProperty('--c', c); s.append(i, t); return s; }));
  put();
}
function put() {
  const {view, die} = stage, w = view.canvas.clientWidth, h = view.canvas.clientHeight, show = view.view.zoom < 2.2;
  for (const s of document.getElementById('ld-places').children) {
    const [x, y] = view.toPage(...die.places[s.dataset.block]);
    s.style.transform = `translate(${x}px,${y}px) translate(-50%,-50%)`; s.hidden = !show || x < 20 || y < 10 || x > w - 20 || y > h - 10;
  }
}

function readout() {
  const k = stage.clock;
  $('clock').textContent = `clock ${(k + 1).toLocaleString('en-US')} of ${scene.clocks.toLocaleString('en-US')}, ${count()} wires switched`;
  $('wave').setAttribute('aria-valuenow', k);
  $('run').textContent = playing ? 'Pause' : 'Run';
  const now = holding();
  if (now !== held) { held = now; $('hold').hidden = !held; }
  if (picked >= 0) $('now')?.replaceChildren(stage.player.sets[stage.player.clock & 3]?.[picked] ? 'switched in this clock' : 'still in this clock');
}
let counted = [-1, 0];
function count() { const k = stage.player.clock; if (counted[0] !== k) { let n = 0; for (const v of stage.player.sets[k & 3] ?? []) n += v; counted = [k, n]; } return counted[1].toLocaleString('en-US'); }

function mark() { if (picked < 0) return; const {view} = stage; view.level[picked] = 1; view.way[picked] = 1; view.color(picked, [255, 255, 255]); }
function paint() { mark(); stage.draw(); readout(); }
function step(by) { stage.still(stage.clock + by); paint(); }
function stop() { playing = false; $('run').textContent = 'Run'; }

function tick(t) {
  frame = 0;
  if (!playing || !scene || document.hidden) return;
  if (stage.view.busy()) { frame = requestAnimationFrame(tick); return; }
  const ms = Math.min(50, t - last || 16);
  last = t;
  let go_ = speed * ms / 1000 + (stage.rest ?? 0);
  const whole = Math.floor(go_); stage.rest = go_ - whole;
  if (holding()) {
    // The recorded clocks of the pause again and again, until the visitor lets go.
    const [[a], [b]] = scene.cuts;
    if (stage.at + whole >= b - 4) { stage.at = a + 4; stage.player.seek(a + 3); }
  }
  stage.run(whole, ms);
  if (stage.at >= scene.clocks) {
    if ((stage.wait = (stage.wait ?? 0) + ms) > 900) { stage.wait = 0; free = false; stage.at = 0; stage.player.rewind(); }
  }
  paint();
  frame = requestAnimationFrame(tick);
}
const go = () => { if (!frame && playing) { last = 0; frame = requestAnimationFrame(tick); } };

// Which wire is under the pointer? The die is cut into squares, each with the pieces that touch it.
const SQUARE = 48;
function squares() {
  const {die} = stage, wide = Math.ceil(die.size[0] / SQUARE) + 1, high = Math.ceil(die.size[1] / SQUARE) + 1, lists = Array.from({length: wide * high}, () => []);
  const {pieces, layer} = die;
  for (let k = 0; k < layer.length; k++) {
    if (layer[k] > 2) continue;
    const j = k * 6, x0 = Math.min(pieces[j], pieces[j + 2]) / SQUARE | 0, x1 = Math.max(pieces[j], pieces[j + 2]) / SQUARE | 0, y0 = Math.min(pieces[j + 1], pieces[j + 3]) / SQUARE | 0, y1 = Math.max(pieces[j + 1], pieces[j + 3]) / SQUARE | 0;
    for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) lists[y * wide + x].push(k);
  }
  return {lists, wide, high};
}
function pick(px, py) {
  index ??= squares();
  const {view, die} = stage, [x, y] = view.toDie(px, py), [gx, gy] = die.grid, reach = 9 / view.perUm, {pieces} = die;
  let best = -1, least = reach;
  const X0 = Math.max(0, (x - reach / gx) / SQUARE | 0), X1 = Math.min(index.wide - 1, (x + reach / gx) / SQUARE | 0), Y0 = Math.max(0, (y - reach / gy) / SQUARE | 0), Y1 = Math.min(index.high - 1, (y + reach / gy) / SQUARE | 0);
  for (let Y = Y0; Y <= Y1; Y++) for (let X = X0; X <= X1; X++) for (const k of index.lists[Y * index.wide + X]) {
    const j = k * 6, a = Math.min(pieces[j], pieces[j + 2]), b = Math.max(pieces[j], pieces[j + 2]), c = Math.min(pieces[j + 1], pieces[j + 3]), d = Math.max(pieces[j + 1], pieces[j + 3]);
    const far = Math.hypot(Math.max(a - x, 0, x - b) * gx, Math.max(c - y, 0, y - d) * gy) * (view.level[pieces[j + 4]] > .05 ? .5 : 1);   // a lit wire is easier to hit
    if (far < least) { least = far; best = pieces[j + 4]; }
  }
  return best;
}
async function tell(net) {
  picked = net;
  if (net < 0) { $('wire').innerHTML = '<dt></dt><dd>Touch or click a wire to read what it is.</dd>'; stage.view.level.fill(0); step(0); return; }
  names ??= fetch(new URL('names.bin', base)).then(unpack).then(b => new TextDecoder().decode(b).split('\n').map(l => l.split('\t')));
  const [name, cell, pin, fan, what] = (await names)[net];
  if (picked !== net) return;
  const {die} = stage, block = die.blocks[die.block[net]], ring = block.startsWith('ring'), engine = block.startsWith('engine');
  const rows = [['Name', name], ['Block', engine ? `Engine ${block[6]}` : ring ? `Ring of the engines, stage ${block[4]}` : BLOCKS[block]]];
  if (what) rows.push(['Register', ring ? FIELDS[what] ?? what : what.replaceAll('_', ' ')]);
  rows.push(['Length', `${die.length[net] < 10 ? die.length[net].toFixed(1) : Math.round(die.length[net]).toLocaleString('en-US')} µm`], ['Driven by', cell === 'pad' ? 'a pin of the chip' : cell === 'memory' ? `the memory, ${pin}` : `${cell}, pin ${pin}`], ['Goes to', `${fan} pin${fan === '1' ? '' : 's'}`], ['Now', '']);
  $('wire').replaceChildren(...rows.flatMap(([a, b]) => { const dt = document.createElement('dt'), dd = document.createElement('dd'); dt.textContent = a; dd.textContent = b; if (a === 'Now') dd.id = 'in-now'; return [dt, dd]; }));
  if (!playing) stage.still(stage.clock);
  paint();
}

function zoom(by, px, py) {
  const {view} = stage, c = view.canvas; px ??= c.clientWidth / 2; py ??= c.clientHeight / 2;
  const before = view.toDie(px, py), z = Math.min(7, Math.max(0, view.view.zoom + by));
  view.show({zoom: z});
  const after = view.toDie(px, py);
  move(before[0] - after[0], before[1] - after[1]);
}
function move(dx, dy) {
  const {view, die} = stage, v = view.view;
  view.show(v.zoom === 0 && matchMedia('(min-width:761px)').matches ? {x: die.size[0] / 2, y: die.size[1] / 2} : {x: Math.min(die.size[0], Math.max(0, v.x + dx)), y: Math.min(die.size[1], Math.max(0, v.y + dy))});
  put(); if (!playing) paint();
}
function hands() {
  const c = $('die'), at = new Map();
  let moved = 0, gap = 0;
  const spot = e => { const r = c.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  c.onpointerdown = e => { c.setPointerCapture(e.pointerId); at.set(e.pointerId, spot(e)); moved = 0; gap = 0; };
  c.onpointermove = e => {
    if (!at.has(e.pointerId)) return;
    const [x, y] = spot(e), [a, b] = at.get(e.pointerId); moved += Math.hypot(x - a, y - b);
    if (at.size === 1 && moved > 4) { const p = stage.view.toDie(a, b), q = stage.view.toDie(x, y); move(p[0] - q[0], p[1] - q[1]); }
    at.set(e.pointerId, [x, y]);
    if (at.size === 2) { const [p, q] = [...at.values()], d = Math.hypot(p[0] - q[0], p[1] - q[1]); if (gap) zoom(Math.log2(d / gap), (p[0] + q[0]) / 2, (p[1] + q[1]) / 2); gap = d; }
  };
  c.onpointerup = e => { const [x, y] = spot(e), one = at.size === 1; at.delete(e.pointerId); if (one && moved <= 4) tell(pick(x, y)); };
  c.onpointercancel = e => at.delete(e.pointerId);
  // The page scrolls as always. With Ctrl, or a pinch on a touchpad, the wheel zooms.
  c.addEventListener('wheel', e => { if (!e.ctrlKey && !e.metaKey) return; e.preventDefault(); zoom(-e.deltaY / 220, ...spot(e)); }, {passive: false});
  c.ondblclick = e => zoom(1.2, ...spot(e));
  const w = $('wave'); let drag = false;
  const seek = e => { const r = w.getBoundingClientRect(), left = stage.left ?? 62, [a, b] = stage.window(r.width - left); free = free || a + (e.clientX - r.left - left) / (r.width - left) * (b - a) > (scene.cuts[1]?.[0] ?? 1e9); stop(); stage.still(a + (e.clientX - r.left - left) / (r.width - left) * (b - a)); paint(); };
  w.onpointerdown = e => { drag = true; w.setPointerCapture(e.pointerId); seek(e); };
  w.onpointermove = e => { if (drag) seek(e); };
  w.onpointerup = w.onpointercancel = () => { drag = false; };
  w.onkeydown = e => { const by = {ArrowRight: 1, ArrowLeft: -1, PageUp: 100, PageDown: -100}[e.key]; if (by) { e.preventDefault(); stop(); step(by); } };
}

async function start() {
  $('list').append(...LIST.map(([name, text]) => { const b = document.createElement('button'); b.type = 'button'; b.dataset.name = name; b.textContent = text; b.onclick = () => choose(name).catch(e => { $('state').textContent = `The recording did not load: ${e.message}`; }); return b; }));
  $('more').append(...MORE.map(([name, text]) => new Option(text, name)));
  $('more').onchange = () => { if ($('more').value) choose($('more').value).catch(e => { $('state').textContent = `The recording did not load: ${e.message}`; }); };
  $('colors').append(...[['Engine 0', COLORS.engines[0]], ['Engine 1', COLORS.engines[1]], ['Engine 2', COLORS.engines[2]], ['Engine 3', COLORS.engines[3]], ['Lane 0', COLORS.lane0], ['Lane 1', COLORS.lane1], ['Pins, memory', COLORS.crossbar], ['Host port', COLORS.host], ['No single block', COLORS.none]]
    .map(([t, c]) => { const li = document.createElement('li'), i = document.createElement('i'); i.style.background = c; li.append(i, t); return li; }));
  const die = await loadDie();
  stage = new Stage(die, $('die'), $('wave'), {room: 1.04}); stage.dense = 40;
  playing = !matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (!matchMedia('(min-width:761px)').matches) stage.view.show({zoom: .9, x: die.size[0] * .45});
  $('note').textContent = `The finished layout, recorded from a simulation of its netlist with the pins of the chip test, and slowed down. Many slow protocols run faster here than in life, as in that test. Each light is a wire that switched. ${die.clocks_left_out.toLocaleString('en-US')} wires of the clock are left out: they switch in every clock. ${die.unplaced.toLocaleString('en-US')} of the ${die.nets.toLocaleString('en-US')} other wires connect several blocks and have no color of their own. The four engines take turns on one pipeline, so its wires have the color of the engine that has the turn. How fast the light runs along a wire is drawn, not measured. Drag to move. Ctrl and the wheel, or two fingers, zoom. No chip has been made yet.`;
  $('speed').oninput = () => { speed = pace(); }; speed = pace();
  $('run').onclick = () => { playing = !playing; if (playing && stage.at >= scene.clocks - 1) { stage.at = 0; stage.player.rewind(); free = false; } readout(); go(); };
  $('next').onclick = () => { stop(); step(1); }; $('back').onclick = () => { stop(); step(-1); };
  $('in').onclick = () => zoom(.8); $('out').onclick = () => zoom(-.8);
  $('all').onclick = () => { stage.view.show({zoom: 0, x: die.size[0] / 2, y: die.size[1] / 2}); put(); if (!playing) paint(); };
  $('release').onclick = () => { free = true; stage.at = scene.cuts[1][0]; stage.player.seek(stage.at - 1); playing = true; readout(); go(); };
  document.addEventListener('visibilitychange', go);
  new ResizeObserver(() => { if (scene) { put(); paint(); } }).observe($('die'));
  hands(); await choose(location.hash.slice(1));
}
start().catch(e => { $('state').textContent = `This browser cannot draw the layout: ${e.message}`; });
