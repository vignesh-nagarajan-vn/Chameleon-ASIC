// "Let two protocols talk": two data sheets from words, one program between them, and
// the chip in the page runs it (translate-worker.js, translate.mjs).
import {any, draw, FIRST, hex, SECOND, which} from './invent.js';

const $ = id => document.getElementById(id);

function start() {
  const form = $('transform'), state = $('transstate'), out = $('transresult');
  const worker = new Worker('translate-worker.js', {type: 'module'});
  let id = 0, last;
  const say = (text, bad) => { state.textContent = text; state.className = bad ? 'state held' : 'state'; };
  const line = (name, text) => {
    const row = document.createElement('div');
    row.append(Object.assign(document.createElement('dt'), {textContent: name}), Object.assign(document.createElement('dd'), {textContent: text}));
    return row;
  };
  const go = () => {
    id++;
    say('Compiling');
    out.replaceChildren();
    worker.postMessage({id, from: which($('transfrom').value.trim()), to: which($('transto').value.trim())});
  };
  form.onsubmit = e => { e.preventDefault(); go(); };
  $('transany').onclick = () => {
    for (const box of ['transfrom', 'transto']) $(box).value = `${any(FIRST)} ${any(SECOND)}`;
    go();
  };
  worker.onerror = () => say('The simulation did not start', true);
  worker.onmessage = ({data}) => {
    if (data.id !== id) return;                 // an older question
    if (data.error) return say('The simulation failed: ' + data.error, true);
    if (data.done) {
      draw($('transout'), {...last.said[0], chips: data.line ?? ''}, true);
      say(data.right ? 'Translated' : 'The chip got it wrong', !data.right);
      out.append(line('Wire', data.right ? 'every level as the second data sheet wants it' : 'differs from the data sheet'));
      return;
    }
    last = data;
    draw($('transin'), data.heard, true);
    draw($('transout'), data.said[0], false);
    $('transsaid').textContent = data.said.length > 1 ? `The chip says, first of ${data.said.length} frames` : 'The chip says';
    for (const svg of ['transin', 'transout']) $(svg).parentElement.scrollLeft = 0;
    out.append(line('From', data.names[0]), line('To', data.names[1]), line('Heard', data.words.map(hex).join(' ')));
    if (data.refused) {
      say('Does not fit this chip', true);
      return out.append(line('Reason', data.refused));
    }
    say('The chip translates');
    out.append(line('Said', data.values.map(f => f.map(hex).join(' ')).join(' / ')), line('Program', `${data.size} of 1,024 words on three engines`));
  };
  go();
}

if (typeof Worker === 'undefined') $('translate').hidden = true;
else new IntersectionObserver(([entry], watch) => {
  if (!entry.isIntersecting) return;
  watch.disconnect();
  start();
}, {rootMargin: '0px 0px -20% 0px'}).observe($('transform'));
