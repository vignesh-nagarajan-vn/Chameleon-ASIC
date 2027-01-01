// The editor: a .cham program and its settings on the left, the chip's pins
// below. The page assembles the program (asm.mjs), a worker loads it into the
// compiled chip through the host SPI pins and runs it (try.mjs).
import {assemble, configWords} from './asm.mjs';
import {HZ, LIMITS, PINS, makeJob, tidy, toFragment, fromFragment} from './job.mjs';
import {isOn, toggle} from './edits.mjs';
import {uart, spi, pulses} from './signals.mjs';
import {waves} from './waves.js';

const pinOptions = PINS.map(k => `<option value="${k}">pin ${k}</option>`).join('');
const order = '<option value="low">lowest bit first</option><option value="high">highest bit first</option>';
const sizes = [8, 16, 32].map(n => `<option value="${n}">${n} bits</option>`).join('');
const HTML = `
<div class="ed-starts" role="group" aria-label="Programs to start from"></div>
<p class="ed-about"></p>
<form class="ed-grid" autocomplete="off" novalidate>
  <div class="ed-main">
    <div class="ed-head"><label for="ed-source">Program</label><label class="ed-which" hidden>Run <select id="ed-program"></select></label><span id="ed-count"></span></div>
    <div class="ed-code"><div class="ed-gutter" aria-hidden="true"></div><textarea id="ed-source" wrap="off" spellcheck="false" autocapitalize="off" autocorrect="off" maxlength="${LIMITS.source}" aria-describedby="ed-problem ed-keys"></textarea></div>
    <div class="ed-problem"><span id="ed-problem" role="status"></span><button type="button" id="ed-goto" hidden></button></div>
    <div class="ed-bar">
      <button type="submit" id="ed-run">Run</button><button type="button" id="ed-stop" hidden>Stop</button>
      <button type="button" id="ed-link">Copy link</button><button type="button" id="ed-reset">Start over</button>
      <small id="ed-keys">Ctrl+Enter runs too.</small>
    </div>
    <input id="ed-url" readonly hidden aria-label="Link to this program">
    <p id="ed-checked"></p>
  </div>
  <details class="ed-set" open><summary>Settings</summary>
    <div class="ed-fields">
      <label for="ed-div">Clock divider</label><input id="ed-div" type="number" min="1" max="65535.996" step="any" inputmode="decimal" aria-describedby="ed-tick"><small id="ed-tick"></small>
      <label for="ed-us">Run time in µs</label><input id="ed-us" type="number" min="1" max="${LIMITS.us}" step="any" inputmode="decimal">
      <label for="ed-tx">TX words</label><textarea id="ed-tx" rows="2" spellcheck="false" aria-describedby="ed-txhint"></textarea><small id="ed-txhint">Numbers, or text in quotes. The program gets one word at each pull.</small>
      <h3>Input Pins</h3>
      <div id="ed-inputs"></div>
      <button type="button" id="ed-add">Add a signal</button>
      <label for="ed-pull">A free pin reads</label><select id="ed-pull"><option value="1">high (pull-up)</option><option value="0">low (pull-down)</option></select>
      <h3>Engine</h3>
      <label for="ed-outBase">out starts at</label><select id="ed-outBase">${pinOptions}</select>
      <label for="ed-sideBase">side starts at</label><select id="ed-sideBase">${pinOptions}</select>
      <label for="ed-inBase">in starts at</label><select id="ed-inBase">${pinOptions}</select>
      <label for="ed-outRight">out sends</label><select id="ed-outRight">${order}</select>
      <label for="ed-inRight">in takes</label><select id="ed-inRight">${order}</select>
      <label for="ed-pullBits">A pull loads</label><select id="ed-pullBits">${sizes}</select>
      <label for="ed-pushBits">Autopush after</label><select id="ed-pushBits">${sizes}</select>
      <label class="ed-check"><input type="checkbox" id="ed-autopull"> Autopull</label>
      <label class="ed-check"><input type="checkbox" id="ed-autopush"> Autopush</label>
      <h3>Read the Pins As</h3>
      <label for="ed-kind">Decoder</label><select id="ed-kind"><option value="none">none</option><option value="uart">UART</option><option value="spi">SPI</option><option value="pulses">high pulse lengths</option></select>
      <div class="ed-dec" data-for="uart pulses"><label for="ed-pin">Line</label><select id="ed-pin">${pinOptions}</select></div>
      <div class="ed-dec" data-for="uart"><label for="ed-baud">Baud rate</label><input id="ed-baud" type="number" min="300" max="7500000" step="any" inputmode="decimal"></div>
      <div class="ed-dec" data-for="uart"><label for="ed-parity">Parity</label><select id="ed-parity"><option>none</option><option>even</option><option>odd</option></select></div>
      <div class="ed-dec" data-for="spi"><label for="ed-sck">Clock</label><select id="ed-sck">${pinOptions}</select></div>
      <div class="ed-dec" data-for="spi"><label for="ed-data">Data</label><select id="ed-data">${pinOptions}</select></div>
      <div class="ed-dec" data-for="spi"><label for="ed-cs">Chip select</label><select id="ed-cs"><option value="-1">none</option>${pinOptions}</select></div>
      <div class="ed-dec" data-for="spi"><label for="ed-mode">Mode</label><select id="ed-mode"><option>0</option><option>1</option><option>2</option><option>3</option></select></div>
      <div class="ed-dec" data-for="uart spi"><label for="ed-msb">Bytes come</label><select id="ed-msb">${order}</select></div>
      <div class="ed-dec" data-for="pulses"><label for="ed-unit">Ticks in one step</label><input id="ed-unit" type="number" min="1" max="1000" step="1" inputmode="numeric"></div>
      <details class="ed-more"><summary>Other registers</summary><label for="ed-writes">Writes before the start</label><textarea id="ed-writes" rows="3" spellcheck="false" aria-describedby="ed-writeshint" placeholder="0x1200 0x3C00"></textarea><small id="ed-writeshint">An address and a value on each line, for the lanes, the crossbar and the other engines. <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/main/docs/host-interface.md#3-memory-map">Memory map</a></small></details>
    </div>
  </details>
</form>
<div class="ed-edits"><b id="ed-editslabel">One-click edits</b><div role="group" aria-labelledby="ed-editslabel"></div><p></p></div>
<div class="ed-out">
  <div class="ed-status"><b id="ed-state" role="status"></b><span id="ed-progress"></span></div>
  <ul id="ed-notes"></ul>
  <div id="ed-results" hidden>
    <div class="ed-wavehead"><span id="ed-legend"><i></i>the chip <i class="you"></i>your signal <i class="free"></i>nobody</span>
      <button type="button" id="ed-out" aria-label="Zoom out">−</button><button type="button" id="ed-in" aria-label="Zoom in">+</button><button type="button" id="ed-whole">Whole run</button></div>
    <canvas id="ed-waves" tabindex="0" role="img" aria-describedby="ed-wavekeys"></canvas>
    <div class="ed-readout"><span id="ed-cursor"></span><small id="ed-wavekeys">Drag, or use the arrow keys, + and −.</small></div>
    <div class="ed-lists"><div><h3 id="ed-dectitle"></h3><div id="ed-decoded"></div></div><div><h3>RX Words</h3><div id="ed-rx"></div></div></div>
  </div>
  <details class="ed-more"><summary>Assembled words</summary><pre id="ed-words" tabindex="0" aria-label="Assembled words"></pre></details>
</div>`;

const hex = (v, n = 2) => '0x' + v.toString(16).toUpperCase().padStart(n, '0');
const letter = v => v > 32 && v < 127 ? `'${String.fromCharCode(v)}'` : '';
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};

export async function start(place) {
  const reply = await fetch('starts.json');
  if (!reply.ok) throw Error('no starts');
  const starts = await reply.json();
  place.innerHTML = HTML;
  place.classList.add('ed');
  const $ = id => document.getElementById('ed-' + id), query = q => place.querySelector(q);
  const source = $('source'), gutter = query('.ed-gutter'), form = query('form'), picture = waves($('waves'), $('cursor'));
  const drafts = new Map(), numbers = ['outBase', 'sideBase', 'inBase', 'pullBits', 'pushBits'], flags = ['autopull', 'autopush'];
  let current = null, programs = [], problem = null, worker = null, job = 0, running = false, watchdog, shown = null;

  // Between the form and a state that can be stored, linked and run.
  function read() {
    const value = id => $(id).value, high = id => value(id) === 'high', number = id => $(id).valueAsNumber;
    const settings = {div: Math.round(number('div') * 256), outRight: !high('outRight'), inRight: !high('inRight')};
    for (const k of numbers) settings[k] = Number(value(k));
    for (const k of flags) settings[k] = $(k).checked;
    return {
      source: source.value, program: Math.max(0, $('program').selectedIndex), tx: value('tx'), writes: value('writes'),
      pull: Number(value('pull')), us: number('us'), settings,
      inputs: [...$('inputs').children].map(row => ({
        pin: Number(row.querySelector('.pin').value), kind: row.querySelector('.kind').value, value: row.querySelector('.value').value,
        rate: row.querySelector('.rate').valueAsNumber, repeat: row.querySelector('.repeat').checked})),
      decode: {kind: value('kind'), baud: number('baud'), parity: value('parity'), msb: high('msb'), pin: Number(value('pin')),
               sck: Number(value('sck')), data: Number(value('data')), cs: Number(value('cs')), mode: Number(value('mode')), unit: number('unit')},
    };
  }
  function write(state) {
    const {settings: s, decode: d} = state;
    source.value = state.source;
    source.scrollTop = source.scrollLeft = 0;
    for (const [id, v] of Object.entries({div: s.div / 256, us: state.us, tx: state.tx, writes: state.writes, pull: state.pull,
      outRight: s.outRight ? 'low' : 'high', inRight: s.inRight ? 'low' : 'high', kind: d.kind, baud: d.baud, parity: d.parity,
      msb: d.msb ? 'high' : 'low', pin: d.pin, sck: d.sck, data: d.data, cs: d.cs, mode: d.mode, unit: d.unit})) $(id).value = v;
    for (const k of numbers) $(k).value = s[k];
    for (const k of flags) $(k).checked = s[k];
    $('inputs').replaceChildren(...state.inputs.map(signal));
    $('writes').closest('details').open = !!state.writes.trim();
    check(state.program);
  }

  let serial = 0;
  function signal(i) {
    const row = el('div', {className: 'ed-signal'}), n = ++serial, field = name => row.querySelector('.' + name);
    row.setAttribute('role', 'group');
    row.innerHTML = `<select class="pin" aria-label="Input pin">${pinOptions}</select>
      <select class="kind" aria-label="Kind of signal"><option value="bits">bits</option><option value="uart">UART bytes</option><option value="wire">wire to pin</option></select>
      <button type="button" class="remove" aria-label="Remove this signal">×</button>
      <input class="value" aria-label="Signal" spellcheck="false" autocapitalize="off">
      <label for="ed-rate${n}"></label><input class="rate" id="ed-rate${n}" type="number" min="0.05" step="any" inputmode="decimal">
      <label class="ed-check"><input type="checkbox" class="repeat"> repeat</label>`;
    field('pin').value = i.pin;
    field('kind').value = i.kind;
    field('value').value = i.value;
    field('rate').value = i.rate;
    field('repeat').checked = i.repeat;
    const fit = () => {
      const kind = field('kind').value;
      row.dataset.kind = kind;
      row.setAttribute('aria-label', `Signal on pin ${field('pin').value}`);
      row.querySelector(`[for=ed-rate${n}]`).textContent = kind === 'uart' ? 'Baud' : 'µs a bit';
      field('value').placeholder = {bits: '0 1 1 0 z', uart: '"Hi" 0x55', wire: '1'}[kind];
    };
    field('kind').onchange = () => {
      const kind = field('kind').value;
      field('value').value = {bits: '1 0 1 1 0', uart: '"Hi"', wire: field('pin').value === '1' ? '0' : '1'}[kind];
      field('rate').value = kind === 'uart' ? 250000 : 10;
      fit();
    };
    field('pin').addEventListener('change', fit);
    field('remove').onclick = () => {
      const next = row.nextElementSibling ?? row.previousElementSibling;
      row.remove();
      (next?.querySelector('.remove') ?? $('add')).focus();
      changed();
    };
    fit();
    return row;
  }
  $('add').onclick = () => {
    const used = [...$('inputs').children].map(r => Number(r.querySelector('.pin').value));
    if (used.length === 8) return;
    const row = signal({pin: PINS.find(p => !used.includes(p)), kind: 'bits', value: '1 0 1 1 0', rate: 10, repeat: true});
    $('inputs').append(row);
    row.querySelector('.pin').focus();
    changed();
  };

  // Assemble as the visitor types, and mark the line with a mistake.
  function check(program = $('program').selectedIndex) {
    const text = source.value, lines = text.split('\n').length, known = new Set(current.original.source.split('\n'));
    problem = null;
    try {
      programs = assemble(text);
      const words = programs.reduce((n, p) => n + p.words.length, 0);
      $('count').textContent = `${words.toLocaleString('en-US')} of 1,024 words`;
      if (!programs.length) problem = {message: 'There is no program yet. It starts with a line such as .program mine', line: null};
    } catch (e) {
      programs = [];
      problem = {message: e.reason ? `Line ${e.near}: ${e.reason}` : e.message, line: e.near ?? null};
      $('count').textContent = '';
    }
    gutter.replaceChildren(...text.split('\n').map((line, k) => el('i', {
      textContent: k + 1, className: k + 1 === problem?.line ? 'bad' : known.has(line) ? '' : 'new'})));
    source.setAttribute('aria-invalid', !!problem?.line);
    $('problem').textContent = problem?.message ?? '';
    $('goto').hidden = !problem?.line || lines < 2;
    // Safari drops a click if the text of the button is replaced while it is pressed, even by the same text
    const go = `Go to line ${problem?.line}`;
    if (problem?.line && $('goto').textContent !== go) $('goto').textContent = go;
    if (programs.length) {
      $('program').replaceChildren(...programs.map(p => el('option', {textContent: p.name})));
      $('program').selectedIndex = Math.min(Math.max(program, 0), programs.length - 1);
    }
    query('.ed-which').hidden = programs.length < 2;
    const div = $('div').valueAsNumber;
    $('tick').textContent = div >= 1 ? `One tick is ${(4e6 * div / HZ).toLocaleString('en-US', {maximumFractionDigits: 3})} µs, `
      + `${(4 * div).toLocaleString('en-US', {maximumFractionDigits: 2})} clocks at 60 MHz.` : 'The divider is at least 1.';
    for (const part of place.querySelectorAll('.ed-dec')) part.hidden = !part.dataset.for.split(' ').includes($('kind').value);
    edits();
  }
  // What formal/ontime/gate.py said about a start when this page was built (firmware.py). It looks at the source
  // and at the settings of the engine, so a change of one of them makes the program one that was not checked.
  const looked = s => JSON.stringify([s.source, s.program, s.writes.trim(), Object.entries(s.settings).sort()]);
  function verdict() {
    const late = current.start && looked(read()) === looked(tidy(current.start)) ? current.start.late : null, line = $('checked');
    line.className = late?.length ? 'late' : '';
    line.textContent = (!late ? (current.start ? 'Changed, so not checked' : 'Not checked') + ': whether a pin edge can come late. This page checks only the programs above, as they are. On your computer, formal/ontime/gate.py checks yours.'
      : late.length ? 'Checked, and an edge can come late. ' + late.join(' ')
      : 'Checked: no pin edge can come late, except where the protocol allows a wait.')
      + ' The chip cannot refuse a program, so it runs this one in any case.';
  }
  function edits() {
    verdict();
    const list = current.start?.edits ?? [], state = read(), box = query('.ed-edits');
    box.hidden = !list.length;
    if (!list.length) return;
    const buttons = box.querySelector('div');
    if (buttons.children.length !== list.length) buttons.replaceChildren(...list.map(e => {
      const b = el('button', {type: 'button', textContent: e.name});
      b.onclick = () => {
        const next = toggle(e, read());
        if (!next) { box.querySelector('p').textContent = `“${e.name}” needs lines of the original program that have changed. Start over to use it.`; return; }
        const top = source.scrollTop;
        write(tidy(next));
        source.scrollTop = top;
        changed();
        box.querySelector('p').textContent = isOn(e, read()) ? e.about : '';
        run(true);
      };
      return b;
    }));
    list.forEach((e, k) => buttons.children[k].setAttribute('aria-pressed', isOn(e, state)));
  }
  $('goto').onclick = () => {
    const lines = source.value.split('\n'), before = lines.slice(0, problem.line - 1).join('\n').length + (problem.line > 1);
    source.focus();
    source.setSelectionRange(before, before + lines[problem.line - 1].length);
    source.scrollTop = Math.max(0, (problem.line - 4) * parseFloat(getComputedStyle(source).lineHeight));
  };
  source.onscroll = () => { gutter.scrollTop = source.scrollTop; };

  let pause;
  function changed() {
    current.dirty = true;
    $('reset').textContent = 'Start over';
    current.undo = null;
    $('url').hidden = true;
    $('link').textContent = 'Copy link';
    if (shown) query('.ed-out').classList.add('old');
    if (shown && !running) $('state').textContent = 'Changed. Run it to see the difference.';
    edits();
  }
  form.addEventListener('input', e => {
    changed();
    clearTimeout(pause);
    pause = setTimeout(check, e.target === source ? 200 : 0);
  });
  form.addEventListener('change', () => { check(); });

  // Which program is open. Each keeps the visitor's changes for this visit.
  function choose(entry, state) {
    if (current) current.draft = read();
    current = entry;
    for (const b of query('.ed-starts').children) b.setAttribute('aria-pressed', b.entry === entry);
    query('.ed-about').textContent = entry.about;
    query('.ed-edits p').textContent = '';
    query('.ed-edits div').replaceChildren();
    $('reset').textContent = 'Start over';
    write(state ?? entry.draft ?? entry.original);
  }
  function button(entry, name) {
    const b = el('button', {type: 'button', textContent: name, entry});
    b.onclick = () => { choose(entry); run(true); };
    drafts.set(entry, b);
    return b;
  }
  const entries = starts.map(s => ({start: s, about: s.about, original: tidy(s)}));
  query('.ed-starts').append(...entries.map(e => button(e, e.start.name)));
  $('reset').onclick = () => {
    if (current.undo) { const back = current.undo; write(back); changed(); }
    else {
      const before = read();
      write(current.original);
      changed();
      current.undo = before;
      $('reset').textContent = 'Bring my version back';
    }
    query('.ed-edits p').textContent = '';
    run(true);
  };

  // Running. A new worker replaces one that was stopped.
  function engine() {
    if (worker) return worker;
    worker = new Worker('try-worker.js', {type: 'module'});
    worker.onmessage = ({data}) => {
      if (data.id !== job) return;
      if (data.stage) { alive(); $('progress').textContent = `${data.stage} · ${data.clock.toLocaleString('en-US')} clocks`; return; }
      done();
      if (data.error) return refuse('The simulation failed: ' + data.error);
      show(data.run);
    };
    worker.onerror = () => { if (running) { halt(); refuse('The simulation did not start. Reload the page to try again.'); } };
    return worker;
  }
  const alive = () => {
    clearTimeout(watchdog);
    watchdog = setTimeout(() => { halt(); refuse('The simulation gave no sign of life for 20 seconds, so the page stopped it.'); }, 20_000);
  };
  function done() {
    clearTimeout(watchdog);
    const back = document.activeElement === $('stop');
    running = false;
    $('stop').hidden = true;
    $('run').hidden = false;
    if (back) $('run').focus();
    $('progress').textContent = '';
  }
  function halt() { worker?.terminate(); worker = null; job++; done(); }
  function refuse(message, line) {
    $('state').textContent = message;
    $('state').className = 'bad';
    $('notes').replaceChildren();
    if (line === undefined) return;
    if (shown) query('.ed-out').classList.add('old');
  }
  $('stop').onclick = () => { halt(); refuse('Stopped. The chip did not finish this run.', null); };

  function run(byVisitor) {
    clearTimeout(pause);
    check();
    if (problem) return refuse('Not run. ' + problem.message, problem.line);
    const state = read();
    let next;
    try { next = makeJob(state, programs, configWords); } catch (e) { return refuse('Not run. ' + e.message, null); }
    if (running) { worker?.terminate(); worker = null; }
    running = true;
    const focused = document.activeElement === $('run');
    $('stop').hidden = false;
    $('run').hidden = true;
    if (focused) $('stop').focus();
    $('state').className = '';
    $('state').textContent = 'Running';
    // The program goes into the address, so a reload or a copied address keeps it.
    if (byVisitor) toFragment(state).then(f => history.replaceState(null, '', '#' + f)).catch(() => {});
    job++;
    shown = {...shown, asked: {state, lines: next.lines, words: next.words, tick: state.settings.div / 64}};
    try { engine().postMessage({id: job, job: next}); alive(); } catch (e) { halt(); refuse('The simulation did not start: ' + e.message); }
  }
  form.onsubmit = e => { e.preventDefault(); run(true); };
  form.addEventListener('keydown', e => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run(true); }
  });

  function show(result) {
    const {state, lines, words, tick} = shown.asked, end = result.clocks, d = state.decode;
    query('.ed-out').classList.remove('old');
    const level = k => result.pins[k].map(([t, v]) => [t, v & 1]);
    const found = d.kind === 'uart' ? uart(level(d.pin), end, {bit: HZ / d.baud, parity: d.parity, msb: d.msb})
      : d.kind === 'spi' ? spi(level(d.sck), level(d.data), d.cs < 0 ? null : level(d.cs), end, {mode: d.mode, msb: d.msb})
      : d.kind === 'pulses' ? pulses(level(d.pin), end, d.unit * tick) : [];
    const on = d.kind === 'spi' ? d.data : d.kind === 'none' ? -1 : d.pin;
    const labels = found.map(f => ({...f, short: d.kind === 'pulses' ? '' : hex(f.value).slice(2),
      text: d.kind === 'pulses' ? String(f.value) : `${letter(f.value)} ${hex(f.value)}`.trim() + (f.bad ? ' ' + f.bad : '')}));
    // Pins that somebody drove, and output-only pins that say something else.
    const used = PINS.filter(k => k === on || result.pins[k].some(([, v]) => v & 6)), routed = /\b0x110[0-5]\b/i.test(state.writes);
    const rows = used.map(k => ({name: `pin ${k}`, note: `uio[${k}]`, edges: result.pins[k], labels: k === on ? labels : []}));
    result.outs.forEach((edges, k) => {
      const chip = result.pins[k].some(([, v]) => v & 2);
      if (routed || (!chip && edges.length > 1)) rows.push({name: `out ${k}`, note: `uo_out[${k}]`, edges: edges.map(([t, v]) => [t, v | 2]), labels: []});
    });
    const quiet = Math.max(0, ...rows.map(r => r.edges.at(-1)?.[0] ?? 0));
    $('results').hidden = false;
    $('waves').hidden = !rows.length;
    query('.ed-wavehead').hidden = query('.ed-readout').hidden = !rows.length;
    if (rows.length) {
      picture.show({rows, clocks: end, tick, hz: HZ, end: quiet ? Math.min(end, Math.max(quiet * 1.04, quiet + 6 * tick)) : end});
      $('waves').setAttribute('aria-label', 'Waveform of ' + rows.map(r => `${r.name}, ${r.edges.length - 1} changes`).join('; '));
    }
    const chips = (items, empty, make) => items.length
      ? [...items.slice(0, 64).map(make), ...(items.length > 64 ? [el('span', {textContent: `and ${(items.length - 64).toLocaleString('en-US')} more`})] : [])]
      : [el('small', {textContent: empty})];
    $('dectitle').textContent = {none: 'Decoded', uart: `UART on Pin ${d.pin}`, spi: `SPI on Pin ${d.data}`, pulses: `High Pulses on Pin ${d.pin}, in Steps`}[d.kind];
    $('decoded').replaceChildren(...chips(labels, d.kind === 'none' ? 'Choose a decoder under Settings.' : 'Nothing. Check the line and the rate of the decoder.', l => {
      const b = el('button', {type: 'button', textContent: l.text, className: l.bad ? 'bad' : '', title: 'Show it in the waveform'});
      b.onclick = () => picture.look(l.from, l.to);
      return b;
    }));
    $('rx').replaceChildren(...chips(result.rx, 'None. A program sends them with push, or with autopush.', ({word}) =>
      el('span', {textContent: `${hex(word)}${letter(word) ? ' ' + letter(word) : ''}`})));
    const texts = state.source.split('\n');
    $('words').textContent = words.map((w, k) => `${hex(k, 3)}  ${hex(w, 8)}  ${(texts[lines[k] - 1] ?? '').trim()}`).join('\n');
    $('notes').replaceChildren(...result.notes.map(n => {
      const item = el('li', {className: n.kind, textContent: n.text});
      return item;
    }));
    const good = found.filter(f => !f.bad).length, us = (end / 60).toLocaleString('en-US', {maximumFractionDigits: 0});
    const counted = d.kind === 'pulses' ? `${found.length} pulses` : `${good} byte${good === 1 ? '' : 's'} decoded`;
    $('state').className = '';
    $('state').textContent = `Done. ${us} µs on the chip in ${result.seconds.toFixed(1)} s here`
      + (found.length ? `, ${counted}` : '') + (result.rx.length ? `, ${result.rx.length} RX word${result.rx.length === 1 ? '' : 's'}` : '') + '.';
  }
  $('in').onclick = () => picture.zoom(.5);
  $('out').onclick = () => picture.zoom(2);
  $('whole').onclick = () => picture.whole();

  $('link').onclick = async () => {
    try {
      history.replaceState(null, '', '#' + await toFragment(read()));
    } catch {
      return refuse('This browser cannot make the link.');
    }
    try {
      await navigator.clipboard.writeText(location.href);
      $('link').textContent = 'Link copied';
    } catch {
      $('url').value = location.href;
      $('url').hidden = false;
      $('url').focus();
      $('url').select();
    }
  };

  async function open(link) {
    let state;
    try { state = await fromFragment(link); } catch (e) {
      if (!current) choose(entries[0]);
      return refuse(e.message);
    }
    // A link to an unchanged start, or one with edits, opens that start.
    const same = entries.find(e => e.original.source === state.source);
    let entry = same ?? entries.find(e => e.linked);
    if (!entry) {
      entry = {about: 'The program that came with this link.', original: state, linked: true};
      entries.push(entry);
      query('.ed-starts').append(button(entry, 'From the link'));
    } else if (!same) entry.original = state;
    choose(entry, state);
    run(false);
  }

  if (matchMedia('(max-width:760px)').matches) query('.ed-set').open = false;
  if (!location.hash.startsWith('#try=')) { choose(entries[0]); run(false); }
  return {open};
}
