// The layout at work, at the top of the page: four programs one after the other on the same chip. Everything
// that moves here is recorded (stage.js, docs/images/README.md). It rests when nobody can see it.
import {COLORS, Stage, loadDie, loadScene} from './stage.js';

const $ = id => document.getElementById('ld-' + id), box = document.getElementById('livedie');
// How long a part of a scene takes: up to this clock of the scene, in ms. `x` is where a narrow screen looks.
const SHOW = [
  {name: 'uart', say: ['A program of 6 words: one engine sends the letters H and i.'], parts: [[1, 3400]], rest: 450, x: .42},
  {name: 'usb', say: ['The same chip, another program: USB. Lane 0 makes the checksum.'], parts: [[1, 3900]], rest: 400, x: .66},
  {name: 'pd', say: ['And another: a charger offers 5 V and 20 V. Both lanes work.'], parts: [[1, 4200]], rest: 400, x: .66},
  {name: 'break', say: ['Two devices talk through the chip. One sends 21, the wrong byte.', 'The chip holds the clock line, and the bus waits.', 'The chip lets go, and the 21 goes on.'], parts: [['cut', 2000], ['cut', 1900], [1, 2200]], rest: 800, x: .4},
];
const FIRST = 3;                                         // the page opens with the stopped wire, as its headline does
const LEAN = 1.18;                                        // how far the die leans back at most, in radians
const calm = matchMedia('(prefers-reduced-motion: reduce)');
let stage, now = 0, scene, part, waited, playing = !calm.matches, seen = false, last = 0, frame = 0, slow = 0;

function button() { $('pause').textContent = playing ? 'Pause' : 'Play'; }
const parts = () => { let c = 0; return SHOW[now].parts.map(([to, ms]) => [to === 'cut' ? scene.cuts[c++][0] : scene.clocks, ms]); };

async function choose(k) {
  now = k;
  const next = await loadScene(SHOW[k].name);
  if (now !== k) return;
  scene = next; part = 0; waited = 0;
  stage.play(scene); stage.goal = SHOW[k].x;
  box.querySelectorAll('[data-scene]').forEach(b => b.setAttribute('aria-pressed', b.dataset.scene === SHOW[k].name));
  say(); places();
  loadScene(SHOW[(k + 1) % SHOW.length].name).catch(() => {});
}

const say = () => { const s = SHOW[now].say; $('say').textContent = s[Math.min(part, s.length - 1)]; };

// The names on the die. The ones that work now are bright.
function places() {
  const {engines} = scene, lanes = {uart: [], usb: [0], pd: [0, 1], break: []}[SHOW[now].name];
  const on = {engine: true, lane0: lanes.includes(0), lane1: lanes.includes(1)};
  for (const s of $('places').children) {
    const b = s.dataset.block;
    s.classList.toggle('on', on[b] ?? true);
    if (b === 'engine') { s.lastChild.textContent = `Engine ${engines[0]}`; s.style.setProperty('--c', COLORS.engines[engines[0]]); }
  }
  put();
}
function put() {
  const {die, view} = stage, w = view.canvas.clientWidth, h = view.canvas.clientHeight;
  for (const s of $('places').children) {
    const [x, y] = view.toPage(...die.places[s.dataset.block]);
    s.style.transform = `translate(${x}px,${y}px) translate(-50%,-50%)`; s.hidden = x < 24 || x > w - 24 || y < 6 || y > h - 4;
  }
}

function look() {
  const {view, die} = stage, w = view.canvas.clientWidth, narrow = w < 700;
  const x = narrow ? die.size[0] * (stage.x ??= stage.goal ?? .42) : die.size[0] / 2;
  view.show({x, y: die.size[1] / 2, zoom: 0, tilt: narrow ? 0 : view.leanToFill(LEAN), fit: narrow ? view.canvas.height / (die.size[1] * die.grid[1] * 1.06) : undefined});
}

// One step of `ms` milliseconds. True at the end of a scene.
function advance(ms) {
  if (stage.view.canvas.clientWidth < 700 && Math.abs(stage.goal - stage.x) > .002) { stage.x += (stage.goal - stage.x) * Math.min(1, ms / 350); look(); put(); }
  const list = parts();
  if (part < list.length) {
    const [to, time] = list[part], from = part ? list[part - 1][0] : 0;
    stage.run((to - from) * ms / time, ms);
    if (stage.at >= to - .5) { part++; say(); }
  } else {
    stage.run(0, ms);
    if ((waited += ms) > SHOW[now].rest) return true;
  }
  return false;
}
function tick(t) {
  frame = 0;
  if (!seen || !playing || !scene) return;
  const ms = Math.min(250, t - last || 16), end = advance(ms);
  last = t;
  if (end) { waited = -5000; choose((now + 1) % SHOW.length).catch(() => {}); }           // no network: the scene rests, then tries again
  const begin = performance.now();
  stage.draw();
  slow = slow * .95 + (performance.now() - begin) * .05;
  if (slow > 20 && stage.view.look.ratio !== 1) stage.view.look.ratio = 1;      // a slow machine gets fewer pixels
  frame = requestAnimationFrame(tick);
}
const go = () => { if (!frame && playing && seen && scene) { last = 0; frame = requestAnimationFrame(tick); } };

async function start() {
  const die = await loadDie();
  stage = new Stage(die, $('die'), $('wave'), {far: 3000, room: 1.03, glow: [1.15, .3, .2], floor: .3, tire: .1});
  look(); await choose(location.search === '?film' ? 0 : FIRST);
  if (!playing) { stage.run(scene.clocks * .55, 16); }
  stage.draw(); box.classList.add('live');
  new ResizeObserver(() => { look(); put(); stage.draw(); }).observe($('die'));
  new IntersectionObserver(e => { seen = e.at(-1).isIntersecting; go(); }, {threshold: .05}).observe(box);
  document.addEventListener('visibilitychange', () => { last = 0; });
  // scripts/livedie/film.cjs takes its pictures one by one, so that none depends on the speed of the machine.
  if (location.search === '?film') { playing = false; $('pause').hidden = true; box.film = {choose, scenes: SHOW.length, step: ms => { const end = advance(ms); stage.draw(); return end; }}; await choose(0); return; }
  $('pause').hidden = false; button();
  $('pause').onclick = () => { playing = !playing; button(); go(); };
  calm.addEventListener('change', () => { if (calm.matches) { playing = false; button(); } });
  box.querySelectorAll('[data-scene]').forEach(b => { b.disabled = false; b.onclick = async () => { await choose(SHOW.findIndex(s => s.name === b.dataset.scene)); if (!playing) { stage.run(scene.clocks * .55, 16); stage.draw(); } go(); }; });
}
// Without WebGL 2 or without the data the still picture stays.
if (box) start().catch(e => { box.classList.add('still'); console.info('The layout stays a picture:', e.message); });
