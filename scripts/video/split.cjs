// Render a run saved by split.py to a 1920x1080 video, in real time:
// Linux on the left, GDB on the right, and the state of the bus above.
//   node scripts/video/split.cjs in.json out.webm [title of the left column] [longest wait]
// With a longest wait in seconds, a longer one is cut to that, and the picture says so.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const [src, out, title = 'Linux and its own sensor driver', cut] = process.argv.slice(2);
const panes = JSON.parse(fs.readFileSync(src, 'utf8'));
if (cut) {
  const times = [...new Set(Object.values(panes).flat().map(([t]) => t))].sort((a, b) => a - b);
  const at = new Map();
  let last = 0, now = 0;
  for (const t of times) { now += Math.min(t - last, +cut); last = t; at.set(t, now); }
  for (const lines of Object.values(panes)) for (const line of lines) line[0] = at.get(line[0]);
}

const page = `<!doctype html><style>
  * { box-sizing: border-box; }
  body { margin: 0; background: #fff; color: #15181c; font: 27px/1.5 "Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace; }
  header { height: 130px; padding: 0 60px; display: flex; align-items: center; justify-content: space-between;
           border-bottom: 2px solid #15181c; }
  #state { padding: 8px 20px; font-size: 34px; border: 2px solid #15181c; }
  #state.held { background: #c2410c; border-color: #c2410c; color: #fff; }
  #note { color: #59616b; font-size: 24px; }
  main { display: grid; grid-template-columns: 850px 1070px; height: 950px; }
  section { padding: 36px 0 0 60px; overflow: hidden; }
  section + section { border-left: 2px solid #d5d9de; padding-left: 44px; }
  h1 { font: 600 34px system-ui, sans-serif; margin: 0 0 22px; }
  .lines { height: 769.5px; overflow: hidden; display: flex; flex-direction: column; justify-content: flex-end; }
  .lines.top { justify-content: flex-start; }
  .lines div { white-space: pre-wrap; min-height: 1.5em; flex: none; }
  i { font-style: normal; color: #59616b; }
  /* The cursor also keeps frames coming: the recorder drops a still start. */
  #state::after { content: ''; display: inline-block; width: .5em; height: .9em; margin-left: .5em;
                  vertical-align: -.08em; background: currentColor; animation: blink 1s steps(2, jump-none) infinite; }
  @keyframes blink { from { opacity: 1; } to { opacity: 0; } }
  .hit { color: #c2410c; font-weight: 700; }
</style><header><span id=state>Bus running</span><span id=note>Chameleon sits on the wires between them. ${cut ? `Waits cut to ${cut} s` : 'Real time'}, chip in simulation.</span></header>
<main><section><h1>${title}</h1><div class="lines top" id=linux></div></section>
<section><h1>GDB</h1><div class="lines top" id=gdb></div></section></main>`;

(async () => {
  const dir = fs.mkdtempSync(path.join(path.dirname(path.resolve(out)), 'rec-'));
  const browser = await chromium.launch();
  const context = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    recordVideo: { dir, size: { width: 1920, height: 1080 } },
  });
  const tab = await context.newPage();
  await tab.setContent(page);
  await tab.evaluate((panes) => new Promise((done) => {
    const state = document.getElementById('state');
    const events = Object.entries(panes).flatMap(([pane, lines]) => lines.map(([t, text]) => ({ t, pane, text })))
      .sort((a, b) => a.t - b.t);
    const set = (held) => {
      state.textContent = held ? 'Bus stopped' : 'Bus running';
      state.className = held ? 'held' : '';
    };
    let past = false;           // GDB looks at bytes that have passed; the bus stands
    const add = ({ pane, text }) => {
      const box = document.getElementById(pane), row = document.createElement('div');
      const prompt = text.match(/^(\(gdb\) |linux: )/);
      if (prompt) row.append(Object.assign(document.createElement('i'), { textContent: prompt[0] }));
      row.append(prompt ? text.slice(prompt[0].length) : text);
      if (/^(New v|V)alue = |= 91|'9'|temp=91|GDB was here| -> |^in the past|^write 0x500020/.test(text)) row.className = 'hit';
      box.append(row);
      if (box.scrollHeight > box.clientHeight) box.classList.remove('top');
      // The bus stands from the moment GDB shows the byte until it goes on.
      if (!past && /^(New v|V)alue = /.test(text)) set(true);
      if (/^\(gdb\) reverse-/.test(text)) { past = true; state.textContent = 'Bus stopped, GDB goes back'; }
      else if (past && /^\(gdb\) continue/.test(text)) { past = false; set(true); }
      else if (/^\(gdb\) (continue|detach)/.test(text)) set(false);
    };
    const start = performance.now();
    const tick = () => {
      const now = (performance.now() - start) / 1000;
      while (events.length && events[0].t <= now) add(events.shift());
      if (events.length) requestAnimationFrame(tick); else setTimeout(done, 3000);
    };
    tick();
  }), panes);
  await context.close();
  await browser.close();
  fs.renameSync(path.join(dir, fs.readdirSync(dir)[0]), out);
  fs.rmdirSync(dir);
  console.log(out);
})();
