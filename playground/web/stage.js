// One picture of the chip at work: the layout (dieview.js), a recorded scene (die.mjs) and the waveform of its pins
// under it, all at the same clock. Used by the top of the page (livedie.js) and by the page "Look inside".
import {Player, readDie, readScene, unpack} from './die.mjs';
import {levels, read} from './die_decode.mjs';
import {DieView} from './dieview.js';

export const COLORS = {
  engines: ['#2f8bff', '#38cda2', '#f7bf08', '#ff7d3b'], lane0: '#f23fbd', lane1: '#b29ff8', crossbar: '#e6edf6', memory: '#e6edf6', host: '#93a9c6',
  none: '#66707f', clock: '#000000',
};
const rgb = c => [1, 3, 5].map(k => parseInt(c.slice(k, k + 2), 16));

// The color of each block, for each of the four turns. The engines take turns on one pipeline, and what they
// remember moves in a ring of four stages. So the same wires work for another engine in every clock.
export function colorTable(die, scene) {
  const {engines, slot} = scene, own = e => rgb(COLORS.engines[e]);
  return [0, 1, 2, 3].map(k => die.blocks.map(b => {
    if (b.startsWith('engine')) return own(+b[6]);
    if (!b.startsWith('ring') && b !== 'pipeline') return rgb(COLORS[b]);
    const e = slot + k + (b === 'pipeline' ? 0 : +b[4]) & 3, next = e + 1 & 3;
    return own(engines.includes(e) ? e : engines.includes(next) ? next : engines[0] ?? 0);
  }));
}

export const base = new URL('die/', import.meta.url);
const get = async name => {
  const reply = await fetch(new URL(name, base));
  if (!reply.ok) throw new Error(`${name}: ${reply.status}`);
  return unpack(reply);
};
let theDie;
export const loadDie = () => theDie ??= get('die.bin').then(readDie);
const scenes = new Map();
export const loadScene = name => {
  if (!scenes.has(name)) scenes.set(name, get(`${name}.bin`).then(readScene).then(s => ({...s, name, says: read(name, s)})));
  return scenes.get(name);
};

export class Stage {
  constructor(die, canvas, wave, look) {
    this.die = die; this.view = new DieView(canvas, die, look); this.wave = wave; this.pen = wave?.getContext('2d');
    this.at = 0;
  }
  play(scene) {
    this.scene = scene; this.player = new Player(scene, this.die.nets); this.colors = colorTable(this.die, scene); this.at = 0;
    scene.levels ??= levels(scene);
    scene.edges ??= scene.levels.map(l => { const e = []; for (let k = 1; k < l.length; k++) if (l[k] !== l[k - 1]) e.push(k); return e; });
  }
  // `at` is how many clocks have gone by, `clock` the last one of them
  get clock() { return Math.max(0, Math.min(Math.ceil(this.at), this.scene.clocks) - 1); }
  // `clocks` of the chip go by in `ms` of the picture
  run(clocks, ms) {
    const {player, view, die} = this, to = Math.min(this.at + clocks, this.scene.clocks), from = Math.floor(this.at), steps = Math.floor(to) - from;
    view.fade(ms);
    for (let k = 0; k < steps; k++) {
      const set = player.step();
      if (!set) break;
      const c = this.colors[player.clock & 3];
      view.switched(set, n => c[die.block[n]]);
    }
    this.at = to;
  }
  // Shows one clock alone: the nets that switched in it, at full light.
  still(clock) {
    const {player, view, die} = this;
    const k = Math.floor(Math.max(0, Math.min(clock, this.scene.clocks - 1)));
    this.at = k + 1;
    const set = player.seek(k), c = this.colors[player.clock & 3];
    view.dark(); view.switched(set, n => c[die.block[n]]); view.way.fill(1);
  }
  // One picture at a time: a resize, a drag or a key may ask for many while a slow machine still draws. Then one more
  // follows, with what is true by then. `whole` draws each one, for a recording.
  draw() {
    this.drawWave();
    if (this.whole || !this.view.busy()) { this.view.draw(); return; }
    this.later ||= requestAnimationFrame(() => { this.later = 0; this.draw(); });
  }
  // The part of the scene that the waveform shows: all of it, or a window that moves along if it would be too dense
  window(width) {
    const {scene} = this, most = Math.max(400, width * (this.dense ?? 9)), n = scene.clocks;
    if (n <= most) return [0, n];
    const a = Math.max(0, Math.min(n - most, this.at - most * .6));
    return [a, a + most];
  }
  drawWave() {
    const {wave, pen, scene} = this;
    if (!wave || !scene) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 2.5), W = wave.clientWidth, H = wave.clientHeight;
    if (wave.width !== Math.round(W * ratio) || wave.height !== Math.round(H * ratio)) { wave.width = Math.round(W * ratio); wave.height = Math.round(H * ratio); }
    pen.setTransform(ratio, 0, 0, ratio, 0, 0); pen.clearRect(0, 0, W, H);
    const left = this.left ?? 62, rows = scene.pins.length, top = 17, high = (H - top) / rows, [a, b] = this.window(W - left), x = k => left + (k - a) / (b - a) * (W - left - 1);
    const now = x(this.at), color = COLORS.engines[scene.engines[0] ?? 0], mono = 'ui-monospace,"SF Mono",Consolas,monospace';
    const tall = Math.min(high - 6, 26), y = (r, v) => top + high * r + (high - tall) / 2 + (v ? 0 : tall);
    pen.lineWidth = 1.5; pen.lineJoin = 'round'; pen.textBaseline = 'middle';
    pen.save(); pen.beginPath(); pen.rect(left, 0, W - left, H); pen.clip();
    for (const m of scene.says) if (m.held) {
      const r0 = 0, x0 = x(m.from), x1 = Math.min(x(m.to), now);
      if (x1 > x0) { pen.fillStyle = '#ff7d3b2e'; pen.fillRect(x0, top + high * r0, x1 - x0, H - top); }
    }
    for (const done of [false, true]) {
      pen.save(); pen.beginPath(); if (done) pen.rect(left, 0, Math.max(0, now - left), H); else pen.rect(Math.max(left, now), 0, W, H); pen.clip();
      pen.strokeStyle = done ? color : '#66758d';
      scene.levels.forEach((l, r) => {
        const edges = scene.edges[r];
        let i = 0; while (i < edges.length && edges[i] <= a) i++;
        let v = l[Math.floor(a)];
        pen.beginPath(); pen.moveTo(x(a), y(r, v));
        for (; i < edges.length && edges[i] < b; i++) { pen.lineTo(x(edges[i]), y(r, v)); v ^= 1; pen.lineTo(x(edges[i]), y(r, v)); }
        pen.lineTo(x(b), y(r, v)); pen.stroke();
      });
      pen.restore();
    }
    pen.fillStyle = '#e6edf6'; pen.globalAlpha = .8; pen.fillRect(Math.round(now) - .5, top - 4, 1, H - top + 4); pen.globalAlpha = 1;
    pen.font = `600 12px ${mono}`; pen.textAlign = 'center';
    let used = -1;
    for (const m of scene.says) {
      const x0 = x(m.from), x1 = x(m.to);
      if (x1 < left || x0 > W) continue;
      const seen = this.at >= (m.held ? m.from : m.to), wide = pen.measureText(m.text).width, mid = Math.min(Math.max((x0 + x1) / 2, left + wide / 2), W - wide / 2 - 1);
      if (mid - wide / 2 < used + 6) continue;
      used = mid + wide / 2;
      pen.fillStyle = seen ? m.held ? '#ff9a63' : '#ffffff' : '#66748a'; pen.fillText(m.text, mid, 8);
      pen.strokeStyle = seen ? '#8fa1bb' : '#36404f'; pen.lineWidth = 1; pen.beginPath(); pen.moveTo(x0 + 1.5, top - 1.5); pen.lineTo(x1 - 1.5, top - 1.5); pen.stroke();
    }
    for (const [k, gone] of scene.cuts) {
      const at = x(k); pen.strokeStyle = '#0a0d12'; pen.lineWidth = 4; pen.beginPath(); pen.moveTo(at - 3, H); pen.lineTo(at + 3, top); pen.stroke();
      pen.strokeStyle = '#8fa1bb'; pen.lineWidth = 1; for (const d of [-3, 3]) { pen.beginPath(); pen.moveTo(at - 3 + d, H); pen.lineTo(at + 3 + d, top); pen.stroke(); }
    }
    pen.restore();
    pen.font = `11px ${mono}`; pen.textAlign = 'left'; pen.fillStyle = '#9fb0c8';
    scene.pins.forEach(([label], r) => pen.fillText(label, 0, top + high * (r + .5)));
  }
}
