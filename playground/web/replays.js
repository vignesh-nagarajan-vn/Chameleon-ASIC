// Runs a sealed protocol's program on the chip in the page: the input pins are
// a recording of its chip test, and every output pin is compared with the same
// recording on every clock (replay.mjs, in a worker). Loaded with the first
// name that a visitor chooses.
import {assemble} from './asm.mjs';
import {HZ} from './job.mjs';
import {waves} from './waves.js';

const REPO = 'https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/main/';
const NOP = assemble('.program none\nnop')[0].words[0];
const HTML = `
<div class="rp-head"><h3 id="rp-title"></h3><button type="button" id="rp-close">Close</button></div>
<p id="rp-about"></p>
<div class="rp-bar"><button type="button" id="rp-run">Run again</button>
  <label for="rp-line">Program</label><select id="rp-line"></select>
  <span id="rp-links"></span></div>
<p id="rp-state" role="status"></p>
<p id="rp-note"></p>
<div id="rp-picture" hidden>
  <div class="rp-tools"><span id="rp-legend"><i></i>the chip <i class="rec"></i>the recording</span>
    <button type="button" id="rp-out" aria-label="Zoom out">−</button><button type="button" id="rp-in" aria-label="Zoom in">+</button><button type="button" id="rp-first" hidden>First difference</button><button type="button" id="rp-whole">Whole run</button></div>
  <canvas id="rp-waves" tabindex="0" role="img" aria-describedby="rp-keys"></canvas>
  <div class="rp-readout"><span id="rp-cursor"></span><small id="rp-keys">Drag, or use the arrow keys, + and −.</small></div>
</div>
<p class="rp-plain">The inputs are a recording of the pins from this test, which passed on the RTL. They play back the same whatever the chip does, so the other side does not react if you change the program. The host's own pins are left out of the picture.</p>`;

const $ = id => document.getElementById('rp-' + id);
const count = (n, word) => `${n.toLocaleString('en-US')} ${word}${n === 1 ? '' : 's'}`;
let panel, picture, current = null, worker = null, serial = 0;

function build() {
  const css = Object.assign(document.createElement('link'), {rel: 'stylesheet', href: 'replays.css'});
  document.head.append(css);
  panel = Object.assign(document.createElement('div'), {id: 'sealed', innerHTML: HTML});
  document.getElementById('names').after(panel);
  picture = waves($('waves'), $('cursor'));
  $('run').onclick = $('line').onchange = () => run();
  $('close').onclick = () => {
    stop();
    serial++;
    panel.hidden = true;
    current?.removeAttribute('aria-current');
    current?.focus();
    current = null;
  };
  $('out').onclick = () => picture.zoom(2);
  $('in').onclick = () => picture.zoom(.5);
  $('whole').onclick = () => picture.whole();
  return new Promise((done, failed) => { css.onload = done; css.onerror = failed; });
}
function stop() {
  worker?.terminate();
  worker = null;
}

export async function open(link) {
  const mine = ++serial, id = link.textContent;
  if (!panel) await build();
  stop();
  $('state').className = $('note').textContent = '';
  $('state').textContent = 'Loading the recording';
  const reply = await fetch(`replays/${id}.json`);
  if (!reply.ok) throw Error('no recording');
  const {test, about, programs} = await reply.json();
  if (mine !== serial) return;
  current?.removeAttribute('aria-current');
  current = link;
  link.setAttribute('aria-current', 'true');
  panel.hidden = false;
  panel.dataset.id = id;
  $('title').replaceChildren(Object.assign(document.createElement('code'), {textContent: id}));
  $('about').textContent = `${link.title}. From the test: “${about}”`;
  $('links').replaceChildren(...[...new Set(programs.map(p => p.file))].map(file => anchor(file.split('/').pop(), file)),
    anchor('the test', `test/test_${id}_chip.py`));
  // Every instruction can be taken out: a nop goes to its address instead.
  const choices = programs.map(({file, base, names, source}) => {
    const group = Object.assign(document.createElement('optgroup'), {label: file.split('/').pop()}), text = source.split('\n');
    for (const {name, words, srcLines: lines, base: from} of assemble(source, base)) {
      if (!names.includes(name)) continue;
      words.forEach((word, k) => {
        const code = text[lines[k] - 1].replace(/(;|\/\/).*/, '').replace(/^\s*\w+:/, '').trim().replace(/\s+/g, ' ');
        if (/^\.word/.test(code) || word === NOP) return;
        const option = new Option(`without line ${lines[k]}: ${code}`, from + k);
        option.dataset.what = `line ${lines[k]} of ${group.label}`;
        group.append(option);
      });
    }
    return group;
  });
  $('line').replaceChildren(new Option('as it is', ''), ...choices);
  $('picture').hidden = true;
  run();
  panel.scrollIntoView({block: 'nearest'});
}
const anchor = (textContent, path) => Object.assign(document.createElement('a'), {textContent, href: REPO + path});

function run() {
  const mine = ++serial, chosen = $('line').selectedOptions[0], change = chosen.value === '' ? null : [Number(chosen.value), NOP];
  // The worker keeps the recording. One that is still busy is thrown away.
  if (!worker || worker.busy) {
    stop();
    worker = new Worker('replay-worker.js', {type: 'module'});
  }
  worker.busy = true;
  $('state').className = '';
  $('state').textContent = 'Running on the chip in this page';
  $('note').textContent = '';
  worker.onerror = () => fail('The simulation could not start in this browser.');
  worker.onmessage = ({data}) => {
    if (mine !== serial) return;
    if (data.error) return fail(data.error);
    if (data.run) return show(data.run, change && chosen.dataset.what);
    $('note').textContent = `${data.clock.toLocaleString('en-US')} of ${count(data.clocks, 'clock')}`;
  };
  worker.postMessage({url: new URL(`replays/${panel.dataset.id}.rec`, document.baseURI).href, change});
}
function fail(text) {
  stop();
  $('state').className = 'bad';
  $('state').textContent = text;
  $('note').textContent = '';
}

function show(run, without) {
  worker.busy = false;
  const {begin} = run, us = clocks => (clocks / (HZ / 1e6)).toLocaleString('en-US', {maximumFractionDigits: 1}) + ' µs';
  const masked = run.masked ? ` MISO is not compared on ${count(run.masked, 'clock')}, where it shows a bit of a memory word that nobody wrote.` : '';
  $('state').className = run.wrong ? 'bad' : 'good';
  const subject = without ? `Without ${without}, ` : '';
  const pins = run.rows.filter(r => r.bad.length).map(r => r.name);
  $('state').textContent = run.wrong
    ? `${subject}${without ? 'the' : 'The'} chip differs from the recording on ${count(run.wrong, 'clock')}, first at ${us(run.first - begin)}. `
      + (pins.join() === 'MISO' ? 'Only MISO differs: the host reads other words.' : `Pins: ${pins.join(', ')}.`)
    : without ? `${subject}all 24 output pins still equal the recording on ${count(run.compared, 'clock')}.`
    : `The chip sends what its test recorded: all 24 output pins are equal on ${count(run.compared, 'clock')}.`;
  $('note').textContent = `${us(run.clocks)} on the chip, ${run.seconds.toFixed(1)} s here.` + masked
    + (without && !run.wrong ? ' This test does not need that line.' : '');
  const shift = ([t, v]) => [Math.max(t - begin, 0), v], clocks = run.clocks - begin;
  const rows = run.rows.map(({name, edges, bad}) => ({
    name, note: '', edges: edges.map(shift),
    labels: bad.map(([from, to]) => ({from: from - begin, to: to - begin, text: 'differs', short: '≠', bad: true})),
  }));
  $('picture').hidden = !rows.length;
  $('waves').setAttribute('aria-label', 'Waveform of ' + rows.map(r => `${r.name}, ${count(r.edges.length - 1, 'change')}`).join('; '));
  picture.show({hz: HZ, clocks, end: clocks, rows});
  $('first').hidden = !run.wrong;
  $('first').onclick = () => picture.look(run.first - begin - 300, run.first - begin + 900);
}
