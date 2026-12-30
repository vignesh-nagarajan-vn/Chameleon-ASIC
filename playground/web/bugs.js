// Bugs that others made and repaired, on the stage of code.js. One file for each,
// bug-NAME.json, which realbugs.py makes from a recording of demos/real-bugs.
// The visitor sees the wrong byte first and may guess the line. Then Chameleon
// names it, and then comes what the real fix changed.
// The functions at the top make text and need no browser (test_code.mjs).
import {busHtml, hex, safe, variablesHtml} from './code.js';

const ZEPHYR = 'https://github.com/zephyrproject-rtos/zephyr/blob/';
const OURS = 'https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/';

// The recording up to the wrong byte, or, after the fix, to the end of that message.
// Every data byte gets its place, which busHtml shows.
export function wire(bug, side) {
  const run = bug.runs[side], places = [];
  let device, pointer, index, end = run.parts.length;
  for (const [k, [, , kind, value]] of run.parts.entries()) {
    if (kind === 'to' || kind === 'from') [device, index] = [value, 0];
    else if (kind === 'pointer') pointer = value;
    else if (kind === 'data') places.push({byte: places.length + 1, kind: run.parts.slice(0, k).findLast(p => p[2] === 'to' || p[2] === 'from')[2] === 'to' ? 'write' : 'read',
      address: device << 16 | pointer + index++, value});
    if (places.length === run.at) {
      end = side === 'bug' ? k + 1 : run.parts.findIndex((p, n) => n > k && p[2] === 'stop') + 1;
      break;
    }
  }
  const parts = run.parts.slice(0, end);
  let last = parts.at(-1)[1] + 1;               // where the wrong byte is held: the edge before the longest pause
  if (side === 'bug') for (let k = last; k < Math.min(last + 5, run.edges.length); k++) if (run.edges[k][0] > run.edges[last][0]) last = k;
  const names = Object.fromEntries(parts.filter(p => p[2] === 'to' || p[2] === 'from').map(p => [p[3], bug.device.name]));
  return {names, run: {edges: run.edges.slice(0, last), parts, places, held: run.held}};
}

// The lines of the driver that the page shows, with their numbers in the file
export const rows = bug => bug.pieces.flatMap((piece, k) => [...(k ? [{n: 0, text: '\u22ef'}] : []),
  ...piece.source.split('\n').map((text, i) => ({n: piece.first + i, text}))]);
export const textOf = (bug, line) => rows(bug).find(row => row.n === line).text.trim();

export function listing(bug, {guess, named} = {}) {
  const first = rows(bug)[0].n, calls = bug.stack.filter(frame => frame[3] === 'driver').map(frame => frame[2]);
  return rows(bug).map(({n, text}) => n === 0 ? `<div role="presentation"><i></i><code>${text}</code></div>`
    : `<div role="option" data-line="${n}" tabindex="${n === (guess ?? first) ? 0 : -1}" aria-selected="${n === guess}"${named && n === bug.line ? ' class="on" aria-current="true"' : named && calls.includes(n) ? ' class="call"' : n === guess ? ' class="guess"' : ''}><i>${n}</i><code>${safe(text) || ' '}</code></div>`).join('');
}

// A unified diff, with the numbers of the old file on what goes and of the new one on what comes
export function changes(diff) {
  const out = [];
  let old, now;
  for (const text of diff.trimEnd().split('\n')) {
    const at = /^@@ -(\d+)(?:,\d+)? \+(\d+)/.exec(text);
    if (at) {
      [old, now] = [Number(at[1]), Number(at[2])];
      if (out.length) out.push({sign: '', n: '', text: '\u22ef'});
    } else if (old !== undefined) {
      const sign = text[0] ?? ' ';
      out.push({sign, n: sign === '+' ? now : old, text: text.slice(1)});
      if (sign !== '+') old++;
      if (sign !== '-') now++;
    }
  }
  return out;
}
export const diffHtml = diff => changes(diff).map(({sign, n, text}) =>
  `<div${sign === '-' ? ' class="gone"' : sign === '+' ? ' class="new"' : ''}><i>${n}</i><b aria-hidden="true">${sign.trim()}</b><code>${sign === '-' ? '<span class="vh">removed: </span>' : sign === '+' ? '<span class="vh">added: </span>' : ''}${safe(text) || ' '}</code></div>`).join('');

// main comes first, the innermost call last
export const stackOf = bug => [...bug.stack].reverse().map(([name, path, line, whose]) => {
  const on = whose === 'driver' && line === bug.line, zephyr = whose === 'driver' || whose === 'Zephyr';
  const link = zephyr ? `${ZEPHYR}${whose === 'driver' ? bug.driver : bug.zephyr}/${path}` : OURS + bug.ours + '/' + path;
  const place = `${safe(path.split('/').at(-1))}:${line}`;
  return `<li class="${zephyr ? 'Zephyr' : 'program'}${on ? ' on' : ''}"><b>${safe(name)}</b>${path.startsWith('generated/') ? place : `<a href="${safe(`${link}#L${line}`)}" title="${safe(path)}">${place}</a>`}<span>${zephyr ? whose : 'mine'}</span></li>`;
}).join('');

const SCORES = {
  Line: 'The fix changed this very statement.',
  Function: 'The fix changed the same function, at another line.',
  Definition: 'The fix changed a definition that this line uses.',
};
export function sentence(bug, step, guess) {
  const inner = bug.stack.find(frame => frame[3] === 'driver');
  if (step === 'guess')
    return `${bug.saw} On the wire, the driver sends ${hex(bug.wrong)} to register ${hex(bug.register + bug.index)}. It should be ${hex(bug.right)}. Which line does it? Choose one below, or ask.`;
  if (step === 'named')
    return `${guess === undefined ? '' : guess === bug.line ? 'Right. ' : `You chose line ${guess}. `}${inner[0]}() sends it, at line ${bug.line}. The chip holds the clock, so the driver still waits inside this call.`;
  const had = changes(bug.fix.diff).some(row => row.sign === '-' && row.n === guess) ? 'You had it. ' : '';
  if (bug.score !== 'Elsewhere') return had + SCORES[bug.score];
  if (bug.best === 'Elsewhere') return 'The fix is somewhere else. Here Chameleon leads you to the right byte, and not to the right line.';
  const up = bug.stack.filter(frame => frame[3] === 'driver')[bug.up];
  return `${had}The line that Chameleon names only passes the byte on, so by my strict rule this is a miss. The fix is ${bug.up === 1 ? 'one call' : `${bug.up} calls`} up in the call stack, in ${up[0]}().`;
}

export function open(bug, stage) {
  const $ = id => document.getElementById(id), pane = $('listing-c'), still = matchMedia('(prefers-reduced-motion: reduce)');
  const name = bug.file.split('/').at(-1), real = () => stage.classList.contains('real') && $('cfile').textContent === name;
  let step, guess;
  function center(row) {
    pane.scrollTo({top: row ? row.offsetTop - 4 * parseFloat(getComputedStyle(row).lineHeight) : 0, behavior: still.matches ? 'auto' : 'smooth'});
  }
  function bus(side) {
    const {run, names} = wire(bug, side);
    $('bus').innerHTML = busHtml(run, names, at => at.address & 255);
    $('bus').querySelectorAll('button').forEach(button => {       // here the bytes are a picture, and only one matters
      const span = document.createElement('span');
      span.className = `part${side === 'bug' && Number(button.dataset.n) === run.places.length ? ' bad' : ''}`;
      span.style.cssText = button.style.cssText;
      span.innerHTML = button.innerHTML;
      button.replaceWith(span);
    });
  }
  function show(next) {
    step = next;
    const named = step !== 'guess', fix = step === 'fix';
    if (fix || !$('bus').querySelector('.bad')) bus(fix ? 'fixed' : 'bug');
    $('says').textContent = sentence(bug, step, guess);
    $('theline').innerHTML = !named ? '<i>?</i><code>The line that sends this byte</code>'
      : fix ? `<a href="${safe(bug.fix.url)}">${safe(bug.fix.subject)}</a>` : `<i>${bug.line}</i><code>${safe(textOf(bug, bug.line))}</code>`;
    if (fix) pane.removeAttribute('role');
    else pane.setAttribute('role', 'listbox');
    pane.innerHTML = fix ? diffHtml(bug.fix.diff) : listing(bug, {guess, named});
    center(pane.querySelector(fix ? '.gone,.new' : '.on') ?? (guess === undefined ? null : pane.querySelector('.guess')));
    $('stack').innerHTML = named ? stackOf(bug) : '<li><b>Ask, and GDB will say</b></li>';
    $('variables').innerHTML = named ? variablesHtml({variables: bug.variables}) : '';
    $('gdbdid').textContent = named ? 'backtrace' : '';
    $('when').textContent = fix ? `Repaired: the wire has ${hex(bug.right)}` : 'Now: the bus is paused on the wrong byte';
    $('when').classList.toggle('held', !fix);
    $('ask').textContent = {guess: 'Ask Chameleon', named: 'Show the real fix', fix: 'Start again'}[step];
  }
  stage.classList.remove('repaired');
  stage.classList.add('real');
  $('cfile').textContent = name;
  $('recorded').textContent = `Recorded on ${bug.recorded}`;
  $('bus').replaceChildren();
  $('bus').onclick = $('bus').onkeydown = null;
  $('ask').onclick = () => {
    if (step === 'fix') guess = undefined;
    show({guess: 'named', named: 'fix', fix: 'guess'}[step]);
  };
  const choose = row => {
    if (step !== 'guess' || !row) return;
    guess = Number(row.dataset.line);
    show('named');
  };
  pane.onclick = e => real() && choose(e.target.closest('[data-line]'));
  pane.onkeydown = e => {
    if (!real() || step !== 'guess') return;
    const all = [...pane.querySelectorAll('[data-line]')], at = all.indexOf(e.target.closest('[data-line]') ?? pane.querySelector('[tabindex="0"]'));
    const to = {ArrowDown: all[at + 1], ArrowUp: all[at - 1], Home: all[0], End: all.at(-1)}[e.key];
    if (to) {
      e.preventDefault();
      all[at].tabIndex = -1;
      to.tabIndex = 0;
      to.focus();
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      choose(all[at]);
      $('ask').focus();
    }
  };
  show('guess');
}
