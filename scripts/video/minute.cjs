// Render the silent film (demos/video/film/minute.js).
//   node scripts/video/minute.cjs [ffmpeg]                 all of the files below
//   node scripts/video/minute.cjs stills FOLDER 3,12.5     single pictures
//   node scripts/video/minute.cjs check                    the data behind it, without a browser
//   playground/web/minute.mp4, minute.png   the website: the film and the picture before it
//   docs/images/minute.gif                  the README, because GitHub plays no MP4 from a repository
// Everything drawn comes from files of this repository, collected in run().
const { spawnSync, spawn } = require('child_process');
const { createHash } = require('crypto'), assert = require('assert'), fs = require('fs'), path = require('path');
const root = path.join(__dirname, '..', '..'), at = (...names) => path.join(root, ...names);
const read = (...names) => fs.readFileSync(at(...names), 'utf8');
const SIZE = { width: 1280, height: 880 }, FPS = 30, WORKERS = 5, STILL = 40.5;     // the picture before the film: the line, found

function run() {
  const { wires, bits, held, stacks, entries } = JSON.parse(read('scripts', 'figures', 'wire_code.json'));
  const source = read('demos', 'wire-to-code', 'fw', 'thermostat.c').split('\n').map((code, k) => [k + 1, code.replace('    ', '')]);
  const limit = +/i2c_write_register\(EEPROM, LIMIT, (\d+)\)/.exec(read('demos', 'wire-to-code', 'fw', 'thermostat.c'))[1];
  // What GDB said after reverse-continue: the value after the write, then the one before it
  const [, after, before] = /reverse-continue[\s\S]*?Old value = (\d+)[\s\S]*?New value = (\d+)/.exec(read('demos', 'wire-to-code', 'README.md')).map(Number);
  const answer = stacks.map(stack => stack.find(([, place]) => place.startsWith('thermostat.c')));
  const learned = JSON.parse(read('demos', 'video', 'film', 'data.json')).sealed.length;
  const value = parseInt(bits.map(([, bit]) => bit).join(''), 2);
  assert.deepEqual([after, before], [value, limit], 'the wire and GDB tell two stories');
  assert.match(source[answer[0][1].split(':')[1] - 1][1], /i2c_read_register\(EEPROM, LIMIT\)/);
  assert.match(source[answer[1][1].split(':')[1] - 1][1], /i2c_write_register\(EEPROM, LOG \+ entries, degrees\)/);
  return { wires, bits, held, stacks, entries, source, limit, before, after, answer, learned };
}

// The film carries a mark of what it was drawn from, so that a check can tell when it is old
const mark = () => createHash('sha256').update(JSON.stringify(run()) + read('demos', 'video', 'film', 'minute.js')).digest('hex').slice(0, 24);

async function stage(browser) {
  const page = await browser.newPage({ viewport: SIZE });
  page.on('pageerror', e => { console.error(String(e)); process.exitCode = 1; });
  await page.setContent(`<canvas id="film" width="${SIZE.width}" height="${SIZE.height}"></canvas>`);
  const logo = read('docs', 'logo.svg').replace('width="46" height="38"', 'width="920" height="760"').replace('#5445db', '#8b7bff');
  await page.evaluate(async ([RUN, src]) => {
    window.RUN = RUN; window.TIMING = []; window.IMAGES = { logo: new Image() };
    window.IMAGES.logo.src = src;
    await window.IMAGES.logo.decode();
  }, [run(), 'data:image/svg+xml;base64,' + Buffer.from(logo).toString('base64')]);
  for (const name of ['film.js', 'minute.js']) await page.addScriptTag({ path: at('demos', 'video', 'film', name) });
  return page;
}
const frame = async (page, ...args) => Buffer.from(await page.evaluate(args => window.frame(...args), args), 'base64');

async function film(browser, ffmpeg, length, folder) {
  const mp4 = at('playground', 'web', 'minute.mp4'), gif = at('docs', 'images', 'minute.gif'), list = path.join(folder, 'list.txt');
  const total = Math.round(length * FPS), each = Math.ceil(total / WORKERS);
  // Every picture is painted from nothing, so several pages can share the work
  await Promise.all(Array.from({ length: WORKERS }, async (_, w) => {
    const page = await stage(browser), file = path.join(folder, `${w}.mkv`);
    const ff = spawn(ffmpeg, ['-y', '-v', 'error', '-f', 'image2pipe', '-c:v', 'png', '-framerate', FPS, '-i', '-', '-c:v', 'ffv1', file].map(String), { stdio: ['pipe', 'inherit', 'inherit'] });
    const closed = new Promise((done, fail) => ff.on('close', code => code ? fail(new Error(`ffmpeg ${code}`)) : done()));
    for (let f = w * each; f < Math.min(total, (w + 1) * each); f++)
      if (!ff.stdin.write(await frame(page, f / FPS, 1, 'png'))) await new Promise(done => ff.stdin.once('drain', done));
    ff.stdin.end();
    await closed;
  }));
  fs.writeFileSync(list, Array.from({ length: WORKERS }, (_, w) => `file '${w}.mkv'\n`).join(''));
  const make = (...args) => {
    const done = spawnSync(ffmpeg, ['-y', '-v', 'error', '-f', 'concat', '-i', list, ...args].map(String), { stdio: 'inherit' });
    if (done.status) throw new Error(`ffmpeg ${done.status}`);
  };
  make('-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv',
    '-c:v', 'libx264', '-preset', 'veryslow', '-tune', 'animation', '-crf', 24, '-metadata', `comment=${mark()}`, '-movflags', '+faststart', mp4);
  make('-loop', 0, '-vf', 'fps=10,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=48:stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle', gif);
  for (const file of [mp4, gif]) console.log(path.relative(root, file), (fs.statSync(file).size / 1e6).toFixed(2), 'MB');
  assert.ok(fs.statSync(gif).size < 5e6, 'the GIF is over 5 MB');
}

(async () => {
  const [mode = 'ffmpeg', folder, seconds] = process.argv.slice(2);
  if (mode === 'check') {
    assert.ok(fs.readFileSync(at('playground', 'web', 'minute.mp4')).includes(mark()), 'the silent film is older than what it shows: node scripts/video/minute.cjs');
    return console.log(`the film: ${run().stacks.length} call stacks and ${run().bits.length} bits, from the recorded run`);
  }
  const browser = await require('playwright').chromium.launch(), page = await stage(browser);
  if (mode === 'stills') {
    for (const t of seconds.split(',')) fs.writeFileSync(path.join(folder, `${(+t).toFixed(1).padStart(4, '0')}.png`), await frame(page, +t, 1, 'png'));
  } else {
    fs.writeFileSync(at('playground', 'web', 'minute.png'), await frame(page, STILL, 1, 'png'));
    const length = await page.evaluate(() => window.LENGTH), tmp = fs.mkdtempSync(path.join(require('os').tmpdir(), 'minute-'));
    try { await film(browser, mode, length, tmp); } finally { fs.rmSync(tmp, { recursive: true }); }
    console.log(`${length.toFixed(1)} s`);
  }
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
