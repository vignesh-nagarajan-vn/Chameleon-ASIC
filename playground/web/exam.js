// How 130 decoders became 37 protocols, and what happened to those. The names,
// their classes and the order come from docs/prereg/list.txt, the results from
// docs/prereg.md (playground/site.py writes both into the page). Without this
// script, or with reduced motion, the page shows the end of the story.
const $ = id => document.getElementById(id);
const wait = ms => new Promise(done => setTimeout(done, ms));

function start(list) {
  const items = [...list.children], state = $('examstate'), line = $('examline'), again = $('examplay');
  const end = [state.textContent, line.textContent];
  const listed = items.filter(i => i.dataset.n).sort((a, b) => a.dataset.n - b.dataset.n);
  const rules = [...new Set(items.map(i => i.dataset.rule).filter(Boolean))]
    .map(text => ({text, out: items.filter(i => i.dataset.rule === text)}))
    .sort((a, b) => b.out.length - a.out.length);
  let run = 0;

  async function play() {
    const mine = ++run, over = () => mine !== run;
    let left = items.length;
    again.hidden = true;
    items.forEach(i => { i.className = 'in'; });
    state.textContent = `${left} decoders`;
    line.textContent = 'Every decoder in the sigrok catalogue is a candidate.';
    await wait(1800);
    for (const {text, out} of rules) {
      if (over()) return;
      line.textContent = `Out: ${out.length} ${text}.`;
      out.forEach(i => { i.className = 'now'; });
      await wait(1500);
      if (over()) return;
      out.forEach(i => { i.className = ''; });
      left -= out.length;
      state.textContent = `${left} left`;
      await wait(250);
    }
    if (over()) return;
    listed.forEach(i => { i.className = 'open'; });
    state.textContent = `${listed.length} sealed`;
    line.textContent = `The hash of the list is public, the hardware is frozen. SHA-256 ${list.dataset.hash.slice(0, 16)}\u2026`;
    await wait(2600);
    for (const [k, item] of listed.entries()) {
      if (over()) return;
      item.className = '';
      state.textContent = `${k + 1} of ${listed.length} passed`;
      line.textContent = item.firstChild.title;
      await wait(k < 6 ? 420 : 170);
    }
    if (over()) return;
    [state.textContent, line.textContent] = end;
    again.hidden = false;
  }
  again.onclick = play;
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  new IntersectionObserver(([entry], watch) => {
    if (!entry.isIntersecting) return;
    watch.disconnect();
    play();
  }, {rootMargin: '0px 0px -45% 0px'}).observe(list);
}

const list = $('names');
if (list?.dataset.hash) start(list);
