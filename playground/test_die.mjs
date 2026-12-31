// The picture of the chip at work (playground/die, stage.js): is every light a net of the layout that switched, and
// does the waveform say what the page says? Is each wire where the DEF has it, and does its color belong to a block
// that works in this scene? The numbers to compare with come from the DEF and the VCD, read by
// other code (scripts/livedie/check.py). Then a fault is planted in each part, and each check has to notice.
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {Player, readDie, readScene} from './die.mjs';
import {read} from './die_decode.mjs';

const folder = new URL('./die/', import.meta.url), load = name => { const b = gunzipSync(readFileSync(new URL(name, folder))); return b.buffer.slice(b.byteOffset, b.byteOffset + b.length); };
const checks = JSON.parse(readFileSync(new URL('checks.json', folder))), die = readDie(load('die.bin'));
const names = new TextDecoder().decode(load('names.bin')).split('\n').map(l => l.split('\t')[0]);
const sha = text => createHash('sha256').update(text).digest('hex');
const fnv = text => { let h = 0x811c9dc5; for (const b of Buffer.from(text)) h = Math.imul(h ^ b, 0x01000193) >>> 0; return h; };
const hashes = names.map(fnv);

// What the page says about each scene of the top, by hand. The waveform has to say the same.
const SAYS = {
  uart: ['H', 'i'],
  usb: ['sync', 'DATA0', 'H', 'i', 'checksum', 'end'],
  pd: ['start', 'offer', '5 V, 3 A', '20 V, 5 A', 'checksum'],
  break: ['21', 'held', '21'],
};

function layout(list, d) {
  if (list.length !== d.nets || list.length !== checks.nets) return `${list.length} nets, and ${checks.nets} in the DEF`;
  if (sha([...list].sort().join('\n')) !== checks.names) return 'the names are not those of the DEF';
  for (let n = 0; n < d.nets; n++) if (d.first[n + 1] === d.first[n]) bare++;
  return '';
}
let bare = 0;

// The box around each wire, as check.py reads it from the DEF.
function boxes(d) {
  const lines = names.map((name, n) => {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (let p = d.first[n]; p < d.first[n + 1]; p++) if (d.layer[p] < 3) {
      const j = p * 6;
      x0 = Math.min(x0, d.pieces[j], d.pieces[j + 2]); x1 = Math.max(x1, d.pieces[j], d.pieces[j + 2]);
      y0 = Math.min(y0, d.pieces[j + 1], d.pieces[j + 3]); y1 = Math.max(y1, d.pieces[j + 1], d.pieces[j + 3]);
    }
    return x0 === Infinity || x0 === x1 && y0 === y1 ? name : `${name} ${x0} ${y0} ${x1} ${y1}`;
  });
  return sha(lines.sort().join('\n')) === checks.boxes ? '' : 'the wires are not where the DEF has them';
}

// The colors, without the names: an engine or a lane that does nothing in a scene stays dark. The lanes of each scene
// are written here by hand, from the programs.
const LANES = {usb: [0], pd: [0, 1], sdcard_sd: [0]};
// These engines have much to do. The others that run can wait for long in what is shown, and then they are as dark as
// one that does not run. So for them only a light in a wrong engine is a fault.
const BUSY = {uart: [0], usb: [1], break: [3], mdio: [1], i2s: [0], sdcard_sd: [0], aud: [0], ir_nec: [0], dali: [0], swim: [1], pjdl: [2], sae_j1850_vpw: [0, 1]};
function colors(scene, name, d) {
  const player = new Player(scene, d.nets), seen = new Uint8Array(d.nets), count = {};
  for (let k = 0; k < scene.clocks; k++) player.step().forEach((v, n) => { seen[n] |= v; });
  seen.forEach((v, n) => { if (v) count[d.blocks[d.block[n]]] = (count[d.blocks[d.block[n]]] ?? 0) + 1; });
  for (let e = 0; e < 4; e++) if ((count['engine' + e] ?? 0) > 22 ? !scene.engines.includes(e) : BUSY[name]?.includes(e)) return `engine ${e} has ${count['engine' + e] ?? 0} lit wires, and ${scene.engines.includes(e) ? 'it runs' : 'it does not run'}`;
  for (let l = 0; l < 2; l++) if ((count['lane' + l] ?? 0) > 500 !== (LANES[name] ?? []).includes(l)) return `lane ${l} has ${count['lane' + l] ?? 0} lit wires, and ${(LANES[name] ?? []).includes(l) ? 'it works' : 'nobody uses it'}`;
  return '';
}

function lights(scene, name) {
  const player = new Player(scene, die.nets);
  let text = '', from = scene.from, cut = 0;
  for (let k = 0; k < scene.clocks; k++) {
    if (scene.cuts[cut]?.[0] === k) from += scene.cuts[cut++][1];
    const set = player.step();
    let sum = 0;
    for (let n = 0; n < set.length; n++) if (set[n]) sum = sum + hashes[n] >>> 0;
    text += `${from + k} ${sum}\n`;
  }
  return sha(text) === checks.scenes[name] ? '' : 'the lit nets are not those of the VCD';
}

function says(scene, name) {
  const got = read(name, scene).map(m => m.text);
  return JSON.stringify(got) === JSON.stringify(SAYS[name]) ? '' : `the waveform says ${got.join(', ') || 'nothing'}`;
}

const failed = [];
const expect = (what, bad, planted = false) => {
  if (planted ? !bad : bad) failed.push(`${what}: ${planted ? 'not noticed' : bad}`);
  else if (planted) console.log(`planted fault noticed, ${what}: ${bad}`);
};

expect('the layout', layout(names, die));
expect('the places of the wires', boxes(die));
// Every protocol that the page "Look inside" offers has to be here, and nothing else.
const offered = [...readFileSync(new URL('./web/inside.js', import.meta.url), 'utf8').matchAll(/^  \['(\w+)', /gm)].map(m => m[1]).sort().join();
if (offered !== Object.keys(checks.scenes).sort().join()) failed.push(`the page offers ${offered}, and checks.json has ${Object.keys(checks.scenes).sort().join()}`);
const scenes = {};
for (const name of Object.keys(checks.scenes)) {
  const scene = scenes[name] = readScene(load(`${name}.bin`));
  for (const n of scene.change) if (n >= die.nets) { failed.push(`${name}: net ${n} is not in the layout`); break; }
  expect(`the lights of ${name}`, lights(scene, name));
  expect(`the colors of ${name}`, colors(scene, name, die));
  if (SAYS[name]) expect(`the waveform of ${name}`, says(scene, name));
}
const page = readFileSync(new URL('./pages/index.html', import.meta.url), 'utf8');
for (const name of Object.keys(SAYS)) {
  const words = page.match(new RegExp(`data-scene="${name}"[^>]*>[^<]*<span>(\\d+) words`))?.[1];
  if (+words !== scenes[name].words) failed.push(`the page says ${words} words for ${name}, the program has ${scenes[name].words}`);
}

// Planted faults.
const swapped = die.first.map((v, n) => n > 0 && n < 1000 ? v + 1 : v);
expect('the wires of the first 999 nets end one piece later', boxes({...die, first: swapped}), true);
const block = die.block.slice(), [l0, l1] = ['lane0', 'lane1'].map(b => die.blocks.indexOf(b));
block.forEach((b, n) => { if (b === l0) block[n] = l1; else if (b === l1) block[n] = l0; });
expect('the colors of the two lanes swapped', colors(scenes.usb, 'usb', {...die, block}), true);
const mixed = die.block.slice(); for (let n = 0; n < mixed.length; n++) mixed[n] = die.block[(n * 7919) % mixed.length];
expect('the colors mixed', colors(scenes.uart, 'uart', {...die, block: mixed}), true);
const wrong = [...names]; wrong[1234] += 'x';
expect('a net with a name that the DEF does not have', layout(wrong, die), true);
for (const name of Object.keys(checks.scenes)) {
  const s = scenes[name], k = s.clocks >> 1, change = s.change.slice();
  change[s.first[k]] = change[s.first[k]] ? change[s.first[k]] - 1 : 1;                 // its neighbor lights up instead
  expect(`another net lit once in ${name}`, lights({...s, change}, name), true);
}
for (const name of Object.keys(SAYS)) {
  const s = scenes[name], clocks = s.clocks;
  // One edge on a pin goes missing, in the middle of what the caption names.
  const m = read(name, s).find(x => /^(H|5 V|21)/.test(x.text)), first = s.pinFirst.slice(), pin = m.pin === 0 ? 1 : 0;
  let at = m.from + 1; while (!(first[at + 1] > first[at] && [...s.pinChange.slice(first[at], first[at + 1])].includes(pin))) at++;
  const pinChange = [...s.pinChange]; pinChange.splice(first[at] + s.pinChange.slice(first[at], first[at + 1]).indexOf(pin), 1);
  for (let k = at + 1; k <= clocks; k++) first[k]--;
  expect(`an edge missing on the pins of ${name}`, says({...s, pinFirst: first, pinChange}, name), true);
}
if (failed.length) { console.error(failed.join('\n')); process.exit(1); }
console.log(`${die.nets} nets of the DEF, ${bare} of them without a wire on Metal2 or higher. ${Object.keys(scenes).length} scenes with ${Object.values(scenes).reduce((a, s) => a + s.clocks, 0)} clocks: every light is a net that switched in the VCD`);
