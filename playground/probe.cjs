// Temporary: where does the page block in the longest run? Patches test_page.cjs in memory.
const fs = require('node:fs'), path = require('node:path'), Module = require('node:module');
let s = fs.readFileSync(path.join(__dirname, 'test_page.cjs'), 'utf8');
const swap = (a, b) => { if (s.split(a).length !== 2) throw Error('not once: ' + a); s = s.replace(a, () => b); };
swap("  const p = await context.newPage();\n  p.faults = [];", `  const p = await context.newPage();
  await p.addInitScript(() => {
    window.marks = [];
    const d = Object.getOwnPropertyDescriptor(Worker.prototype, 'onmessage');
    Object.defineProperty(Worker.prototype, 'onmessage', {configurable: true, set(f) { d.set.call(this, e => {
      const a = performance.now(), x = e.data, b = performance.now(); f(e);
      if (x.run) window.marks.push(['data', a, b - a], ['show', b, performance.now() - b]); else window.marks.push(['stage', a, performance.now() - a]); }); }});
    const post = Worker.prototype.postMessage;
    Worker.prototype.postMessage = function (...a) { const t = performance.now(); post.apply(this, a); window.marks.push(['post', t, performance.now() - t]); };
    const draw = HTMLCanvasElement.prototype.getContext;
  });
  p.faults = [];`);
swap("window.late = Math.max(window.late, now - last - 10); last = now; }, 10);", "const g = now - last - 10; if (g > 60) window.marks.push(['GAP', last, g]); window.late = Math.max(window.late, g); last = now; }, 10); window.marks.length = 0;");
swap("  const said = await p.after(() => p.click('#ed-run'));", `  let mine = 0, lastN = performance.now(); const stalls = [], t0 = lastN;
  const tick = setInterval(() => { const n = performance.now(); if (n - lastN > 60) stalls.push([Math.round(lastN - t0), Math.round(n - lastN)]); lastN = n; }, 10);
  const base = await p.evaluate(() => performance.now());
  const said = await p.after(() => p.click('#ed-run'));
  clearInterval(tick);`);
swap("  assert.match(said, /^Done. 5,000 µs/);", "  console.log('PROBE ' + late + ' | page ' + JSON.stringify((await p.evaluate(() => window.marks)).filter(m => m[0] !== 'stage' || m[2] > 20).map(([n, a, l]) => [n, Math.round(a - base), Math.round(l)])) + ' | node ' + JSON.stringify(stalls) + ' | ' + said);\n  await p.close2(); return;\n  assert.match(said, /^Done. 5,000 µs/);");
const m = new Module(path.join(__dirname, 'test_page.cjs'), null);
m.filename = path.join(__dirname, 'test_page.cjs'); m.paths = Module._nodeModulePaths(__dirname);
m._compile(s, m.filename);
