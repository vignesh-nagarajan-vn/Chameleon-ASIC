// "Listen to real devices": recordings of the sigrok project go into the pins of
// the chip in the page (devices-worker.js, devices.mjs, devices.json).
import {el} from './hero.js';

const $ = id => document.getElementById(id);
const WIDTH = 1200, HIGH = 6, LOW = 38;
const ABOUT = {
  charger: ['Phone charger', 'An Aukey charger and a ThinkPad laptop, on one wire of a USB-C cable. Their short receipts are left out, because the chip sends its own'],
  caliper: ['Caliper', 'A digital caliper, opened to 123.45 mm'],
  fob: ['Key fob', 'An RFID key fob on a card reader'],
  remote: ['Remote control', 'The power button of a TV remote control'],
  tv: ['TV', 'A Sony TV that is switched off, on the HDMI cable to its amplifier'],
};

function wire({name, first, edges}, clocks) {
  const box = document.createElement('div'), svg = el('svg', {viewBox: `0 0 ${WIDTH} 44`, preserveAspectRatio: 'none', role: 'img', 'aria-label': `The recorded wire ${name}`}, box);
  let at = 0, level = first, path = `M0 ${level ? HIGH : LOW}`;
  for (const d of edges) {
    at += d;
    level ^= 1;
    path += `H${(at / clocks * WIDTH).toFixed(1)}V${level ? HIGH : LOW}`;
  }
  path += `H${WIDTH}`;
  box.className = 'devicewire';
  box.prepend(Object.assign(document.createElement('span'), {textContent: name}));
  el('path', {d: path, class: 'ghost'}, svg);
  const played = el('svg', {width: 0, height: 44, viewBox: `0 0 0 44`, preserveAspectRatio: 'none'}, svg);
  el('path', {d: path, class: 'trace'}, played);
  return {box, svg, show(part) {
    const x = Math.min(1, part) * WIDTH;
    played.setAttribute('width', x);
    played.setAttribute('viewBox', `0 0 ${Math.max(x, .01)} 44`);
  }};
}

async function start() {
  const devices = await (await fetch('devices.json')).json();
  const worker = new Worker('devices-worker.js', {type: 'module'}), state = $('devicestate'), said = $('devicesaid');
  let id = 0, wires = [];
  const say = (text, bad) => { state.textContent = text; state.className = bad ? 'state held' : 'state'; };
  const buttons = Object.keys(devices).map(name => {
    const b = Object.assign(document.createElement('button'), {type: 'button', textContent: ABOUT[name][0]});
    b.onclick = () => go(name);
    b.dataset.device = name;
    return b;
  });
  $('devicelist').append(...buttons);
  function go(name) {
    const device = devices[name], ms = device.clocks * device.speed / 60_000;
    id++;
    buttons.forEach(b => b.setAttribute('aria-pressed', b.dataset.device === name));
    wires = device.wires.map(w => wire(w, device.clocks));
    $('devicewires').replaceChildren(...wires.map(w => w.box));
    said.replaceChildren();
    $('devicefacts').textContent = `${ABOUT[name][1]}. ${ms < 100 ? ms.toFixed(0) : Math.round(ms / 10) * 10} ms, ${device.speed === 1
      ? 'at the real speed of the wire' : `played ${device.speed} times as fast`}. The program has ${device.writes[0][1].length} words.`;
    say('The chip listens');
    worker.postMessage({id, name, device});
  }
  worker.onerror = () => say('The simulation did not start', true);
  worker.onmessage = ({data}) => {
    if (data.id !== id) return;                 // an older device
    if (data.error) return say('The simulation failed: ' + data.error, true);
    wires.forEach(w => w.show(data.part));
    for (const [who, what] of data.said.slice(said.children.length)) {
      const row = document.createElement('li');
      row.append(Object.assign(document.createElement('b'), {textContent: who}), ' ', Object.assign(document.createElement('span'), {textContent: what}));
      said.append(row);
    }
    data.times.forEach(t => wires.forEach(w => el('path', {d: `M${t * WIDTH} 0V44`, class: 'head'}, w.svg)));
    if (data.done) say(data.right ? 'Every message heard' : 'The chip got it wrong', !data.right);
  };
  go('charger');
}

if (typeof Worker === 'undefined') $('devices').hidden = true;
else new IntersectionObserver(([entry], watch) => {
  if (!entry.isIntersecting) return;
  watch.disconnect();
  start();
}, {rootMargin: '0px 0px -20% 0px'}).observe($('devicelist').parentElement);
