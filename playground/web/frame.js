// The frame of every page: the sidebar, the theme, "On This Page" and the search.
// The links work without it. The search loads its index when it opens for the first time.
const root = document.documentElement, $ = id => document.getElementById(id);
const keep = (name, value) => { try { localStorage.setItem(name, value); } catch {} };
const narrow = matchMedia('(max-width:1023px)');

// The theme starts with that of the system (in the head of the page) and is remembered
const theme = $('theme');
const said = () => { theme.setAttribute('aria-pressed', root.dataset.theme === 'dark'); };
said();
theme.onclick = () => {
  root.dataset.theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
  keep('theme', root.dataset.theme);
  said();
};
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', e => {
  let own;
  try { own = localStorage.getItem('theme'); } catch {}
  if (!own) { root.dataset.theme = e.matches ? 'dark' : 'light'; said(); }
});

// The sidebar: a drawer on a small screen, and on a large one it can be folded away
const menu = $('menu'), side = $('sidebar'), body = document.querySelector('.body'), shade = $('shade');
const open = () => narrow.matches ? 'drawer' in root.dataset : root.dataset.side !== 'folded';
const state = () => menu.setAttribute('aria-expanded', open());
function drawer(on) {
  if (on) root.dataset.drawer = '';
  else delete root.dataset.drawer;
  body.inert = on;
  shade.hidden = !on;
  state();
  (on ? $('close') : menu).focus({preventScroll: true});
}
menu.onclick = () => {
  if (narrow.matches) return drawer(true);
  root.dataset.side = open() ? 'folded' : 'open';
  keep('side', root.dataset.side);
  state();
  dispatchEvent(new Event('resize'));
};
$('close').onclick = shade.onclick = () => drawer(false);
side.addEventListener('keydown', e => {
  if (!('drawer' in root.dataset)) return;
  if (e.key === 'Escape') { e.preventDefault(); drawer(false); }
  if (e.key !== 'Tab') return;                  // the focus stays in the drawer while it is open
  const all = [...side.querySelectorAll('a,button')].filter(n => n.offsetParent), end = e.shiftKey ? all[0] : all.at(-1);
  if (document.activeElement === end) { e.preventDefault(); (e.shiftKey ? all.at(-1) : all[0]).focus(); }
});
narrow.addEventListener('change', () => {
  if ('drawer' in root.dataset) { delete root.dataset.drawer; body.inert = false; shade.hidden = true; }
  state();
});
state();
const here = side.querySelector('[aria-current]');
if (here) side.scrollTop = here.offsetTop - innerHeight / 2;

// On This Page: the last heading above the middle of the upper half is the one in view
const list = document.querySelector('.toc');
if (list) {
  const links = [...list.querySelectorAll('a')], heads = links.map(a => $(decodeURIComponent(a.hash.slice(1))));
  const box = list.querySelector('details'), wide = matchMedia(`(min-width:${list.parentElement.classList.contains('demo') ? 1500 : 1240}px)`);
  let waiting = false, last;
  const mark = () => {
    waiting = false;
    let at = heads.findLastIndex(h => h.getBoundingClientRect().top < 140);
    if (innerHeight + scrollY >= document.documentElement.scrollHeight - 4) at = heads.length - 1;
    const now = links[at];
    if (now === last) return;
    last?.classList.remove('here');
    last?.removeAttribute('aria-current');
    now?.classList.add('here');
    now?.setAttribute('aria-current', 'location');
    last = now;
    if (now && wide.matches) {
      const top = now.offsetTop - box.offsetTop;
      if (top < box.scrollTop + 40 || top > box.scrollTop + box.clientHeight - 60) box.scrollTop = top - box.clientHeight / 2;
    }
  };
  addEventListener('scroll', () => { if (!waiting) { waiting = true; requestAnimationFrame(mark); } }, {passive: true});
  const place = () => { box.open = wide.matches; list.classList.toggle('column', wide.matches); box.querySelector('summary').tabIndex = wide.matches ? -1 : 0; };
  wide.addEventListener('change', place);
  place();
  box.querySelector('summary').addEventListener('click', e => { if (wide.matches) e.preventDefault(); });
  mark();
}

// The search
const safe = text => text.replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'})[c]);
let box, index, found = [], chosen = 0;

export function find(rows, asked) {
  const words = asked.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const out = [];
  for (const [address, page, name, text] of rows) {
    const title = (page + ' ' + name).toLowerCase(), all = title + ' ' + text.toLowerCase();
    if (!words.every(w => all.includes(w))) continue;
    let score = 0;
    for (const w of words) {
      const start = new RegExp('(^|[^a-z0-9])' + w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
      score += start.test(name.toLowerCase()) ? 12 : start.test(page.toLowerCase()) ? name ? 5 : 14 : title.includes(w) ? 4 : start.test(all) ? 2 : 1;
    }
    if (all.includes(asked.toLowerCase().trim())) score += 3;
    out.push({address, page, name, text, score});
  }
  return out.sort((a, b) => b.score - a.score).slice(0, 24);
}
function piece(text, words) {
  const low = text.toLowerCase(), at = Math.min(...words.map(w => low.indexOf(w)).filter(k => k >= 0), text.length);
  const from = at === text.length || at < 50 ? 0 : low.indexOf(' ', at - 50) + 1;
  return (from ? '… ' : '') + text.slice(from, from + 190);
}
function light(text, words) {
  const sign = new RegExp('(' + words.map(w => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|') + ')', 'gi');
  return text.split(sign).map((part, k) => k % 2 ? `<mark>${safe(part)}</mark>` : safe(part)).join('');
}
function show() {
  const input = box.querySelector('input'), rows = box.querySelector('ul'), say = box.querySelector('p');
  const words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
  found = index ? find(index, input.value) : [];
  chosen = 0;
  rows.innerHTML = found.map((f, k) => `<li role="option" id="hit-${k}" aria-selected="${k === 0}"><a tabindex="-1" href="${safe((root.dataset.root || './') + f.address.replace(/^index\.html/, ''))}"><b>${light(f.name || f.page, words)}${f.name ? ` <i>in ${safe(f.page)}</i>` : ''}</b><span>${light(piece(f.text, words), words)}</span></a></li>`).join('');
  rows.hidden = !found.length;
  say.textContent = !index ? 'Loading the index' : !words.length ? 'Search in every page of this site.' : found.length ? '' : 'Nothing found. Try fewer or shorter words.';
  say.hidden = !say.textContent;
  input.setAttribute('aria-expanded', !!found.length);
  if (found.length) input.setAttribute('aria-activedescendant', 'hit-0');
  else input.removeAttribute('aria-activedescendant');
}
function go(by) {
  const all = box.querySelectorAll('li');
  if (!all.length) return;
  all[chosen].setAttribute('aria-selected', false);
  chosen = (chosen + by + all.length) % all.length;
  all[chosen].setAttribute('aria-selected', true);
  all[chosen].scrollIntoView({block: 'nearest'});
  box.querySelector('input').setAttribute('aria-activedescendant', `hit-${chosen}`);
}
function search() {
  if (!box) {
    box = Object.assign(document.createElement('dialog'), {id: 'search', innerHTML: `<form><input type="search" role="combobox" aria-label="Search" aria-controls="hits" aria-expanded="false" aria-autocomplete="list" placeholder="Search" autocomplete="off" autocapitalize="off" spellcheck="false"><button type="button">Esc</button></form><p role="status"></p><ul id="hits" role="listbox" aria-label="Results"></ul>`});
    document.body.append(box);
    const input = box.querySelector('input');
    input.oninput = show;
    box.querySelector('button').onclick = () => box.close();
    box.querySelector('form').onsubmit = e => { e.preventDefault(); box.querySelectorAll('li a')[chosen]?.click(); };
    box.onkeydown = e => {
      const by = {ArrowDown: 1, ArrowUp: -1}[e.key];
      if (by) { e.preventDefault(); go(by); }
    };
    box.onclick = e => { if (e.target === box || e.target.closest('li a')) box.close(); };
    fetch(new URL((root.dataset.root || './') + 'search.json', location.href)).then(r => r.ok ? r.json() : Promise.reject(r.status))
      .then(rows => { index = rows; show(); }).catch(() => { box.querySelector('p').textContent = 'The index did not load. Reload the page to try again.'; });
  }
  if ('drawer' in root.dataset) drawer(false);
  if (!box.open) box.showModal();
  box.querySelector('input').select();
  show();
}
document.querySelectorAll('[data-search]').forEach(button => { button.onclick = search; });
addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'k') { e.preventDefault(); search(); }
});
