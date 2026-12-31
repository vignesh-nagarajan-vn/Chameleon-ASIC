// "Invent a protocol": any words make a data sheet, the page compiles it, and the
// chip in the page speaks it to itself (invent-worker.js, sheet.mjs, invent.mjs).
import {el} from './hero.js';

const $ = id => document.getElementById(id);
const CHIP = 9, TOP = 26, LOW = 62;             // pixels
// The number of docs/random-protocols/beacon.json, which made the 1,000 of the test
export const THOUSAND = '0457dd308d3e174ac74adeed65441ce39666db8883216cdb286645d115f99781';
export const which = words => /^\d+$/.test(words) && words >= 1 && words <= 1000 ? [THOUSAND, Number(words)] : [words, 1];

export const FIRST = ['paper', 'copper', 'quiet', 'seventh', 'winter', 'orange', 'hollow', 'northern', 'plain', 'amber', 'late', 'small'];
export const SECOND = ['lantern', 'harbor', 'signal', 'ladder', 'comet', 'violin', 'bridge', 'kettle', 'meadow', 'engine', 'letter', 'sparrow'];
export const any = list => list[Math.floor(Math.random() * list.length)];
export const hex = v => v.toString(16).toUpperCase().padStart(2, '0');
const PART = {const: 'fixed', user: 'value', length: 'length', payload: '', crc: 'CRC', sum: 'sum', xor: 'XOR', head: 'head'};

export function draw(svg, {chips, spans, idle}, live) {
  const rest = 6, width = (chips.length + 2 * rest) * CHIP, y = level => level === '1' ? TOP : LOW;
  svg.replaceChildren();
  svg.setAttribute('viewBox', `0 0 ${width} 104`);
  svg.style.width = width + 'px';
  spans.forEach(({type, value, from, to}, i) => {
    const x = (from + rest) * CHIP, w = (to - from) * CHIP, part = el('g', {class: `part-${type}${i % 2 ? ' odd' : ''}`}, svg);
    el('rect', {x, y: 8, width: w, height: 88}, part);
    const words = value === undefined ? PART[type] : `${PART[type]} ${hex(value)}`.trim();
    el('title', {}, part, `${words}, ${to - from} symbols`);
    const short = words.length * 8 < w ? words : value !== undefined && hex(value).length * 8 < w ? hex(value) : '';
    if (short) el('text', {x: x + w / 2, y: 86, 'text-anchor': 'middle'}, part, short);
  });
  let path = `M0 ${y(String(idle))}`;
  [...chips, String(idle)].forEach((c, i) => { path += `H${(i + rest) * CHIP}V${y(c)}`; });
  el('path', {d: path + `H${width}`, class: live ? 'trace' : 'ghost'}, svg);
  const pane = svg.parentElement;
  pane.classList.toggle('more', pane.scrollWidth > pane.clientWidth + 4);
  svg.setAttribute('aria-label', `One frame of ${chips.length} symbols: ${spans.map(s => s.type).join(', ')}`);
}

function start() {
  const form = $('inventform'), words = $('inventwords'), state = $('inventstate'), svg = $('inventwire');
  const worker = new Worker('invent-worker.js', {type: 'module'});
  let id = 0, sheet;
  const say = (text, bad) => { state.textContent = text; state.className = bad ? 'state held' : 'state'; };
  const go = () => {
    const [key, index] = which(words.value.trim());
    id++;
    say('Compiling');
    $('inventresult').replaceChildren();
    worker.postMessage({key, index, id});
  };
  const line = (name, text) => {
    const row = document.createElement('div');
    row.append(Object.assign(document.createElement('dt'), {textContent: name}), Object.assign(document.createElement('dd'), {textContent: text}));
    return row;
  };
  form.onsubmit = e => { e.preventDefault(); go(); };
  $('inventany').onclick = () => { words.value = `${any(FIRST)} ${any(SECOND)}`; go(); };
  worker.onerror = () => say('The simulation did not start', true);
  worker.onmessage = ({data}) => {
    if (data.id !== id) return;                 // an older question
    if (data.error) return say('The simulation failed: ' + data.error, true);
    const out = $('inventresult'), hexes = f => f.map(hex).join(' ');
    if (data.done) {
      const heard = JSON.stringify(data.got) === JSON.stringify(data.frames);
      draw(svg, {...sheet, chips: data.line ?? ''}, true);
      say(data.right && heard ? 'Sent and heard, twice' : 'The chip got it wrong', !(data.right && heard));
      out.append(...data.got.map((f, i) => line(`Frame ${i + 1} heard`, hexes(f))),
                 line('Wire', data.right ? 'every level as the data sheet wants it' : 'differs from the data sheet'));
      return;
    }
    sheet = data;
    $('inventsheet').replaceChildren(...data.rows.map(([name, text]) => line(name, text)));
    draw(svg, data, false);
    svg.parentElement.scrollLeft = 0;
    if (data.refused) {
      say('Does not fit this chip', true);
      return out.append(line('Reason', data.refused), line('What now', 'The grey line is what the data sheet asks for. In the test, 73 of 1,000 protocols were too fast.'));
    }
    say('The chip speaks');
    out.append(line('Program', `${data.size} of 1,024 words, compiled in ${Math.max(1, Math.round(data.took))} ms`),
               ...data.frames.map((f, i) => line(`Frame ${i + 1} sent`, hexes(f))));
  };
  go();
}

if (typeof document !== 'undefined' && $('invent')) {
  if (typeof Worker === 'undefined') $('invent').hidden = true;
  else new IntersectionObserver(([entry], watch) => {
    if (!entry.isIntersecting) return;
    watch.disconnect();
    start();
  }, {rootMargin: '0px 0px -20% 0px'}).observe($('inventform'));
}
