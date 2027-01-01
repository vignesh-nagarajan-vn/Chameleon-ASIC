// The page "Who Computed It?": from a wrong byte back to the statement that made it.
// Three bugs of the exam in demos/author, one file for each, who-NAME.json, which
// who.py writes. Every level, line, call and step below comes from that file.
// The functions at the top make text and need no browser (test_code.mjs).
import {diffHtml, wire} from './bugs.js';
import {busHtml, hex, safe} from './code.js';

const OURS = 'https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/blob/main/demos/author/exam/';

export const fileOf = (bug, step) => bug.pieces[bug.steps[step].piece];
export function codeOf(bug, step) {
  const {first, source} = fileOf(bug, step);
  return source.split('\n')[bug.steps[step].line - first].trim();
}
export const linkOf = (bug, step) => {
  const {file, ours} = fileOf(bug, step);
  return `${ours ? OURS + file.replace('demos/author/exam/', '') : `https://github.com/${bug.repository}/blob/${bug.before}/${file}`}#L${bug.steps[step].line}`;
};

export function listing(bug, step) {
  const {first, source} = fileOf(bug, step), {line} = bug.steps[step];
  return source.split('\n').map((text, k) => `<div${first + k === line ? ' class="on" aria-current="true"' : ''}><i>${first + k}</i><code>${safe(text) || ' '}</code></div>`).join('');
}

// The steps back, as buttons. Before the visitor asks there is only the first: who sends it.
export const stepsHtml = (bug, now, known, fixed) => bug.steps.slice(0, known).map((step, k) =>
  `<li><button type="button" data-step="${k}" aria-pressed="${k === now}"${fixed && k === answer(bug) ? ' class="answer-step"' : ''}><b>${safe(step.did)}</b><span>${safe(fileOf(bug, k).file.split('/').at(-1))}:${step.line}, in ${safe(step.function)}</span></button></li>`).join('');

export const callsHtml = bug => bug.stack.filter(f => f[3] !== 'other').reverse().map(([name, path, line, whose]) =>
  `<li class="${whose === 'driver' ? 'Zephyr' : 'program'}"><b>${safe(name)}</b><span>${safe(path.split('/').at(-1))}:${line}</span></li>`).join('');

// The first step that the fix changed, by the rule of the exam
export const answer = bug => bug.steps.findIndex(s => ['Line', 'Function', 'Definition'].includes(s.result));

const RESULT = {Line: 'The fix changed this line.', Function: 'The fix changed this function.', Definition: 'The fix changed what this line is made from.'};
const count = n => ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine'][n] ?? String(n);

export function sentence(bug, step, known, fixed) {
  const s = bug.steps[step];
  if (fixed) {
    const at = answer(bug), {line, function: name} = bug.steps[at], near = bug.stack.find(f => f[0] === name);
    return `It was step ${at + 1}, line ${line}. ${RESULT[bug.steps[at].result]} ` + (near
      ? `The call stack has ${name}() too, but at line ${near[2]}, where it calls on.`
      : 'The call stack does not show it: a table calls nobody.');
  }
  if (known === 1)
    return `${bug.saw} The chip holds the wire, and this line is sending the ${hex(bug.wrong)}. It should be ${hex(bug.right)}. But the line only passes on what it was given.`;
  const where = fileOf(bug, step).ours ? ' This file is mine, and not part of the driver.' : '';
  const what = s.did.startsWith('sent') ? 'Here the byte left.'
    : s.did.startsWith('chosen') ? 'This condition decided which way the program went, and so which value it took.'
    : s.did.startsWith('from the table') ? 'The value was read from this table.'
    : s.did.startsWith('the number') ? 'The value stands here as a number.' : 'Here the value was made.';
  return `Step ${step + 1} of ${bug.steps.length}. ${what}${where}`;
}

function start() {
  const $ = id => document.getElementById(id), still = matchMedia('(prefers-reduced-motion: reduce)'), pane = $('listing-c');
  let bug, step, known, fixed, wanted;
  function picture(side) {
    const {run, names} = wire(bug, side);
    $('bus').innerHTML = busHtml(run, names, at => at.address & 255);
    $('bus').querySelectorAll('button').forEach(button => {       // a picture here: only one byte matters
      const span = document.createElement('span');
      span.className = `part${side === 'bug' && Number(button.dataset.n) === run.places.length ? ' bad' : ''}`;
      span.style.cssText = button.style.cssText;
      span.innerHTML = button.innerHTML;
      button.replaceWith(span);
    });
  }
  function show(next, how = {}) {
    step = next;
    if (how.known) known = how.known;
    if (fixed !== !!how.fixed || how.first) picture(how.fixed ? 'fixed' : 'bug');
    fixed = !!how.fixed;
    $('says').textContent = sentence(bug, step, known, fixed);
    $('theline').innerHTML = `<i>${bug.steps[step].line}</i><code>${safe(codeOf(bug, step))}</code>`;
    $('cfile').innerHTML = fixed ? `<a href="${safe(bug.fix.url)}">The fix in ${safe(bug.project === 'nuttx' ? 'NuttX' : 'Zephyr')}, ${safe(bug.fix.commit)}</a>`
      : `<a href="${safe(linkOf(bug, step))}">${safe(fileOf(bug, step).file.split('/').at(-1))}</a>`;
    pane.innerHTML = fixed ? diffHtml(bug.fix.diff) : listing(bug, step);
    const row = pane.querySelector(fixed ? '.gone,.new' : '.on');
    pane.scrollTo({top: row ? row.offsetTop - 4 * parseFloat(getComputedStyle(row).lineHeight) : 0, behavior: still.matches || how.first ? 'auto' : 'smooth'});
    const focus = document.activeElement?.dataset?.step;
    $('steps').innerHTML = stepsHtml(bug, step, known, fixed);
    if (focus !== undefined) $('steps').querySelector(`[data-step="${step}"]`).focus();
    $('when').textContent = fixed ? `Repaired: the wire has ${hex(bug.right)}` : 'Now: the bus is paused on the wrong byte';
    $('when').classList.toggle('held', !fixed);
    $('ask').textContent = fixed ? 'Start again' : known === 1 ? 'Who computed it?' : 'Show the real fix';
  }
  $('ask').onclick = () => {
    if (fixed) show(0, {known: 1});
    else if (known === 1) show(1, {known: bug.steps.length});
    else show(answer(bug), {fixed: true});
  };
  $('steps').onclick = e => {
    const button = e.target.closest('button');
    if (button) show(Number(button.dataset.step));
  };
  $('steps').onkeydown = e => {
    const by = {ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1}[e.key];
    const to = Number(e.target.closest('[data-step]').dataset.step) + by;
    if (!by || to < 0 || to >= known) return;
    e.preventDefault();
    show(to);
  };
  async function load(name) {
    wanted = name;
    for (const button of $('cases').querySelectorAll('button')) button.setAttribute('aria-pressed', button.dataset.case === name);
    try {
      const response = await fetch(`who-${name}.json`);
      if (!response.ok) throw new Error(response.status);
      const found = await response.json();
      if (wanted !== name) return;
      bug = found;
      $('calls').innerHTML = callsHtml(bug);
      show(0, {known: 1, first: true});
    } catch (error) {
      console.error(error);
      if (wanted === name) $('says').textContent = 'This recording did not load. Reload the page to try again.';
    }
  }
  $('cases').onclick = e => {
    const button = e.target.closest('button');
    if (button) load(button.dataset.case);
  };
  load($('cases').querySelector('button').dataset.case);
}

if (typeof document !== 'undefined') start();
