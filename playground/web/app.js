import {show} from './scope.js';

const $ = id => document.getElementById(id);
const hex = n => n.toString(16).toUpperCase().padStart(2, '0');
let program, result, worker, frame, spi = false;

function display() {
  $('uart').setAttribute('aria-pressed', !spi);
  $('spi').setAttribute('aria-pressed', spi);
  if (!result) return;
  Array.from($('decoded').children).forEach((b,i) => b.setAttribute('aria-pressed', !spi && frame===i));
  show(result, frame, spi, program.hz);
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
  $('bytes').value = Array.from(crypto.getRandomValues(new Uint8Array(2)),hex).join(' ');
  $('bytes').dispatchEvent(new Event('input',{bubbles:true}));
};
$('settings').oninput = () => {
  $('bytes').setCustomValidity('');
  status('Settings changed');
};
$('save').onclick = () => {
  const rows = ['clock,ui_in,uo_out'];
  result.inputs.forEach((ui,c) => rows.push([c,ui,result.outputs[c]].join(',')));
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([rows.join('\n')+'\n'],{type:'text/csv'}));
  a.download = 'uart_tx-' + result.baud + '.csv';
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};

function status(message, state='') {
  $('status').textContent = message;
  $('status').className = state;
  $('loading').querySelector('b').textContent = message;
}
function busy(value) {
  $('fields').disabled = value;
  $('save').disabled = value || !result;
  $('loading').hidden = !value;
  $('decoded').inert = value;
}
function fail(message) {
  worker?.terminate();
  worker = null;
  busy(false);
  status(message, 'error');
}
function receive({data}) {
  if (data.error) return fail(data.error);
  if (data.progress) return status(data.progress);
  result = data.result;
  frame = 0;
  $('decoded').replaceChildren(...result.decoded.map(({value}, i) => {
    const b = document.createElement('button');
    b.textContent = '0x' + hex(value);
    b.title = 'Inspect frame ' + (i+1);
    b.onclick = () => { frame=i; spi=false; display(); };
    return b;
  }));
  busy(false);
  display();
  status('Simulation complete', 'done');
}
function run() {
  const input = $('bytes');
  if (!/^[a-f0-9]{2}( [a-f0-9]{2})?$/i.test(input.value.trim())) {
    input.setCustomValidity('Enter one or two hex bytes, for example 55 A3.');
    input.reportValidity();
    return;
  }
  const settings = {bytes: input.value.trim().split(' ').map(b=>parseInt(b,16)),
                    pin: Number($('pin').value), baud: Number($('baud').value)};
  status('Starting Cyclesim');
  busy(true);
  try {
    if (!worker) {
      worker = new Worker('worker.js', {type:'module'});
      worker.onmessage = receive;
      worker.onerror = e => fail(e.message || 'Worker could not load');
    }
    worker.postMessage({program, settings});
  } catch (e) {
    fail(e.message);
  }
}
$('settings').onsubmit = e => { e.preventDefault(); run(); };

function source(text) {
  text.trimEnd().split('\n').forEach((line, n) => {
    const row = document.createElement('div');
    const number = document.createElement('i');
    number.textContent = n+1;
    row.append(number);
    for (const part of line.split(/(;.*|\.\w+|\b(?:out|pull|set|jmp|nop|side)\b)/)) {
      const tag = part.startsWith(';') ? 'span' : part.startsWith('.') ? 'em' :
        /^(out|pull|set|jmp|nop|side)$/.test(part) ? 'b' : null;
      if (!tag) row.append(part);
      else {
        const node = document.createElement(tag);
        node.textContent = part;
        row.append(node);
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
    $('baud').add(new Option(Number(rate).toLocaleString('en-US'),rate));
  }
  program.config[$('baud').value].frames.forEach((_,i) => {
    $('pin').add(new Option('uo_out['+i+']',i));
  });
  $('pin').value = '4';
  source(program.source);
  run();
} catch (e) {
  fail(e.message);
  $('fields').disabled = true;
}
