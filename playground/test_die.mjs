// The picture of the chip at work (playground/die, stage.js): is every light a net of the layout that switched, and
// does the waveform say what the page says? The numbers to compare with come from the DEF and the VCD, read by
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
const scenes = {};
for (const name of Object.keys(checks.scenes)) {
  const scene = scenes[name] = readScene(load(`${name}.bin`));
  for (const n of scene.change) if (n >= die.nets) { failed.push(`${name}: net ${n} is not in the layout`); break; }
  expect(`the lights of ${name}`, lights(scene, name));
  if (SAYS[name]) expect(`the waveform of ${name}`, says(scene, name));
}
const page = readFileSync(new URL('./web/index.html', import.meta.url), 'utf8');
for (const name of Object.keys(SAYS)) {
  const words = page.match(new RegExp(`data-scene="${name}"[^>]*>[^<]*<span>(\\d+) words`))?.[1];
  if (+words !== scenes[name].words) failed.push(`the page says ${words} words for ${name}, the program has ${scenes[name].words}`);
}

// Planted faults.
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
