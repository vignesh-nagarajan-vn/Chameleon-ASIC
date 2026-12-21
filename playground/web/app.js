import {show} from './scope.js';
import {showLogic} from './logic.js';
import {uartFrames, I2C_ADDRESS} from './decode.mjs';

const $ = id => document.getElementById(id);
const hex = n => n.toString(16).toUpperCase().padStart(2, '0');
let program, result, worker, frame, spi = false, example = 'uart', started = 0;

const EXAMPLES = {
  uart: {title: 'UART transmitter', engines: 'Engine 0',
         blurb: 'Send bytes through the Hardcaml chip and inspect the output pin, clock by clock.'},
  hex: {title: 'Hex printer with a lookup table', engines: 'Engine 0',
        blurb: 'Engine 0 prints 16-bit values as hex on a UART. Each digit comes from a table in program memory (LD); a counter in program memory (ST) is read back over SPI.'},
  i2c: {title: 'I2C register read', engines: 'Engine 1',
        blurb: 'Engine 1 runs the I2C controller program against a target model: pointer write, repeated START, then reads. The host polls the FIFOs over SPI.'},
  capture: {title: 'Capture, then replay', engines: 'Engines 2 and 0',
            blurb: 'Engine 2 samples a UART line into program memory with ST. The host reads the buffer over SPI. Engine 0 plays it back with LD.'},
};

function display() {
  $('uart').setAttribute('aria-pressed', !spi);
  $('spi').setAttribute('aria-pressed', spi);
  if (!result) return;
  const frames = result.kind === 'uart' || !result.kind;
  $('trace').hidden = !frames;
  $('logic').hidden = frames;
  $('modes').hidden = !frames;
  if (frames) {
    Array.from($('decoded').children).forEach((b, i) => b.setAttribute('aria-pressed', !spi && frame === i));
    show(result, frame, spi, program.hz);
  } else if (result.kind === 'logic') {
    showLogic(i2cView(result));
  } else {
    showLogic(captureView(result));
  }
}

function i2cView(r) {
  const labels = r.events.map(e => e.end > e.at
    ? {at: e.at, end: e.end, text: e.text + (e.ack ? ' A' : ' N'), bad: !e.ack}
    : {at: e.at, end: e.at, text: e.text, color: e.kind === 'stop' ? '#ff8f8f' : '#ffc381'});
  const from = Math.max(0, r.events[0].at - 120), to = Math.min(r.inputs.length, r.events.at(-1).at + 160);
  return {title: 'I2C · uio[1:0]', scale: '≈375 kHz · open drain', hz: program.hz, from, to, gap: 600,
          caption: `Read "${r.text}" from target 0x${hex(I2C_ADDRESS)} · A = ACK, N = NACK, Sr = repeated START`,
          rows: [{name: 'SCL', line: r.channels[0].samples},
                 {name: 'SDA', line: r.channels[1].samples, labels}]};
}

function captureView(r) {
  // Align the three lines on their first start bit. A replayed edge can move
  // by up to one sample period: edges are stored at 16-clock resolution.
  const lead = 2 * r.bit, len = lead + 10 * r.bit * r.bytes.length + r.bit;
  const stored = [1, 1, ...r.samples].flatMap(s => new Array(r.period).fill(s));
  const storedStart = stored.indexOf(0);
  const slice = (line, start) => Uint8Array.from({length: len}, (_, c) => line[start - lead + c] ?? 1);
  const rows = [['Sent', 'ui_in[0]', slice(r.sent, r.sentStart)],
                ['Stored', 'read back', slice(stored, storedStart)],
                ['Replay', 'uo_out[0]', slice(r.replay, r.replayStart)]].map(([name, note, line]) => ({
    name, note, line,
    labels: uartFrames(line, 0, r.bit).map(f => ({
      at: f.start, end: f.start + 10 * r.bit,
      text: (f.value >= 32 && f.value < 127 ? `'${String.fromCharCode(f.value)}' ` : '') + '0x' + hex(f.value)})),
  }));
  return {title: 'Capture · replay', scale: '1 Mbaud · 16 clocks a sample', hz: program.hz,
          from: 0, to: len, gap: 0, rows,
          caption: `${r.words} words, ${r.samples.length} samples at 0x200 · each line aligned on its first start bit`};
}

$('uart').onclick = () => { spi = false; display(); };
$('spi').onclick = () => { spi = true; display(); };
$('toggle').onclick = () => {
  const pre = $('listing');
  pre.hidden = !pre.hidden;
  $('toggle').textContent = pre.hidden ? 'Show source' : 'Hide source';
  $('toggle').setAttribute('aria-expanded', !pre.hidden);
};
$('random').onclick = () => {
  $('bytes').value = Array.from(crypto.getRandomValues(new Uint8Array(2)), hex).join(' ');
  $('bytes').dispatchEvent(new Event('input', {bubbles: true}));
};
$('settings').oninput = e => {
  e.target.setCustomValidity?.('');
  status('Settings changed');
};
$('save').onclick = () => {
  const rows = ['clock,ui_in,uo_out,uio_out,uio_oe'];
  result.inputs.forEach((ui, c) => {
    const out = result.outputs[c];
    rows.push([c, ui, out & 255, (out >> 8) & 255, (out >> 16) & 255].join(','));
  });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([rows.join('\n') + '\n'], {type: 'text/csv'}));
  a.download = example + '-pins.csv';
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
for (const tab of $('tabs').children) {
  tab.onclick = () => {
    if (tab.dataset.example === example || $('fields').disabled) return;
    choose(tab.dataset.example);
    run();
  };
}

function status(message, state = '') {
  $('status').textContent = message;
  $('status').className = state;
  $('loading').querySelector('b').textContent = message;
}
function busy(value) {
  $('fields').disabled = value;
  $('save').disabled = value || !result;
  $('loading').hidden = !value;
  $('decoded').inert = value;
  for (const tab of $('tabs').children) tab.disabled = value;
  $('progress').textContent = '';
}
function fail(message) {
  worker?.terminate();
  worker = null;
  busy(false);
  status(message, 'error');
}

function decodedList(r) {
  if (r.kind === 'logic') {
    return r.events.map(e => {
      const s = document.createElement('span');
      s.className = 'ev' + (e.end > e.at && !e.ack ? ' nack' : '');
      s.textContent = e.end > e.at ? e.text + (e.ack ? ' ACK' : ' NACK') : e.text;
      return s;
    });
  }
  if (r.kind === 'capture') {
    const s = document.createElement('span');
    s.className = 'ev';
    s.textContent = `"${String.fromCharCode(...r.bytes)}" sent, stored and replayed`;
    return [s];
  }
  return r.decoded.map(({value}, i) => {
    const b = document.createElement('button');
    b.textContent = example === 'hex' ? String.fromCharCode(value) : '0x' + hex(value);
    b.title = 'Inspect frame ' + (i + 1);
    b.onclick = () => { frame = i; spi = false; display(); };
    return b;
  });
}

const FORMAT = {
  uart: () => '8N1 · LSB first',
  hex: r => `ST counter at 0x${r.counter.toString(16).toUpperCase().padStart(3, '0')} reads ${r.printed}`,
  i2c: r => 'engine 1 RX words ' + r.received.map(w => w.toString(16).padStart(3, '0')).join(' '),
  capture: () => '1 Mbaud · 8N1',
};

function receive({data}) {
  if (data.error) return fail(data.error);
  if (data.progress) {
    status(data.progress);
    if (data.clock) {
      const rate = data.clock / ((performance.now() - started) / 1000);
      $('progress').textContent = `${data.clock.toLocaleString('en-US')} clocks · ${Math.round(rate).toLocaleString('en-US')} clocks/s`;
    }
    return;
  }
  result = data.result;
  frame = 0;
  spi = false;
  $('decoded').replaceChildren(...decodedList(result));
  $('format').textContent = FORMAT[example](result);
  $('decodedtitle').textContent = {uart: 'Decoded bytes', hex: 'Decoded text', i2c: 'Bus', capture: 'Result'}[example];
  busy(false);
  display();
  status(`Simulation complete · ${result.inputs.length.toLocaleString('en-US')} clocks in ${result.seconds.toFixed(1)} s`, 'done');
}

function settings() {
  if (example === 'uart') {
    const input = $('bytes');
    if (!/^[a-f0-9]{2}( [a-f0-9]{2})?$/i.test(input.value.trim())) {
      return invalid(input, 'Enter one or two hex bytes, for example 55 A3.');
    }
    return {bytes: input.value.trim().split(' ').map(b => parseInt(b, 16)),
            pin: Number($('pin').value), baud: Number($('baud').value)};
  }
  if (example === 'hex') {
    const input = $('values');
    if (!/^[a-f0-9]{1,4}( [a-f0-9]{1,4})?$/i.test(input.value.trim())) {
      return invalid(input, 'Enter one or two 16-bit hex values, for example BEEF 2026.');
    }
    return {values: input.value.trim().split(' ').map(v => parseInt(v, 16)), baud: Number($('hexbaud').value)};
  }
  if (example === 'i2c') {
    const input = $('reg');
    if (!/^[a-f0-9]{1,2}$/i.test(input.value.trim())) return invalid(input, 'Enter a register from 00 to FF.');
    return {reg: parseInt(input.value.trim(), 16), count: Number($('count').value)};
  }
  const input = $('text');
  if (!/^[\x20-\x7e]{1,2}$/.test(input.value)) return invalid(input, 'Enter one or two printable ASCII characters.');
  return {bytes: Array.from(input.value, ch => ch.charCodeAt(0))};
}
function invalid(input, message) {
  input.setCustomValidity(message);
  input.reportValidity();
  return null;
}

function run() {
  const values = settings();
  if (!values) return;
  status('Starting Cyclesim');
  busy(true);
  started = performance.now();
  try {
    if (!worker) {
      worker = new Worker('worker.js', {type: 'module'});
      worker.onmessage = receive;
      worker.onerror = e => fail(e.message || 'Worker could not load');
    }
    worker.postMessage({example, program, settings: values});
  } catch (e) {
    fail(e.message);
  }
}
$('settings').onsubmit = e => { e.preventDefault(); run(); };

function choose(name) {
  example = name;
  result = null;
  for (const tab of $('tabs').children) tab.setAttribute('aria-pressed', tab.dataset.example === name);
  for (const group of document.querySelectorAll('.opts')) group.hidden = group.dataset.for !== name;
  const info = EXAMPLES[name];
  $('title').textContent = info.title;
  $('blurb').textContent = info.blurb;
  $('engines').textContent = info.engines;
  $('decoded').replaceChildren();
  const files = name === 'uart' ? [{name: 'uart_tx.cham', source: program.source}] : program.examples[name].files;
  $('file').textContent = files.map(f => f.name).join(' + ');
  $('listing').replaceChildren();
  for (const f of files) source(f, files.length > 1);
}

const KEYWORD = '\\b(?:out|pull|push|set|jmp|nop|side|in|ld|st|wait|mov|or|and|add|sub|shr|shl|cmp|evt|halt)\\b';
function source({name, source: text}, heading) {
  if (heading) {
    const row = document.createElement('div');
    row.className = 'file';
    row.textContent = name;
    $('listing').append(row);
  }
  text.trimEnd().split('\n').forEach((line, n) => {
    const row = document.createElement('div');
    const number = document.createElement('i');
    number.textContent = n + 1;
    // One inline element per line: a flex row would drop whitespace-only text.
    const code = document.createElement('code');
    row.append(number, code);
    for (const part of line.split(new RegExp(`(;.*|\\.\\w+|${KEYWORD})`))) {
      const tag = part.startsWith(';') ? 'span' : part.startsWith('.') ? 'em' :
        new RegExp(`^${KEYWORD}$`).test(part) ? 'b' : null;
      if (!tag) code.append(part);
      else {
        const node = document.createElement(tag);
        node.textContent = part;
        code.append(node);
      }
    }
    $('listing').append(row);
  });
}

try {
  const response = await fetch('program.json');
  if (!response.ok) throw Error('Program unavailable');
  program = await response.json();
  for (const rate of Object.keys(program.config).reverse()) {
    $('baud').add(new Option(Number(rate).toLocaleString('en-US'), rate));
    $('hexbaud').add(new Option(Number(rate).toLocaleString('en-US'), rate));
  }
  program.config[$('baud').value].frames.forEach((_, i) => {
    $('pin').add(new Option('uo_out[' + i + ']', i));
  });
  $('pin').value = '4';
  const first = new URLSearchParams(location.search).get('example');
  choose(EXAMPLES[first] ? first : 'uart');
  run();
} catch (e) {
  fail(e.message);
  $('fields').disabled = true;
}
