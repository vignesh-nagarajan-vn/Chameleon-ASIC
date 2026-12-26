import {Bench} from './host.mjs';
import {chipsOnWire, DoesNotFit} from './invent.mjs';
import {describe, draw, send, Stream, values} from './sheet.mjs';
import {build, carried, run} from './translate.mjs';

const SLOWEST = 400_000;        // chips a second, as in invent-worker.js
const quick = s => ({...s, chip_rate: Math.max(s.chip_rate, SLOWEST)});
const name = s => { const rows = Object.fromEntries(describe(s)); return `${rows.Speed}, ${rows['Line code'].split(':')[0]}`; };
self.onmessage = ({data: {id, from, to}}) => {
  const a = draw(...from), b = draw(...to), words = values(a, new Stream(`${from.join('/')}/values`));
  const frames = carried(a, b, words), wanted = frames.map(f => send(b, f));
  const answer = {id, words, values: frames, names: [name(a), name(b)], heard: {...send(a, words), idle: a.idle}, said: wanted.map(w => ({...w, idle: b.idle}))};
  try {
    self.postMessage({...answer, size: build(a, b).words.length});
    const [qa, qb] = [quick(a), quick(b)];
    const line = chipsOnWire(run(Bench, qa, qb, build(qa, qb), words), qb, wanted.map(w => w.chips.length));
    self.postMessage({id, done: true, line: line[0]?.chips, right: line.every((l, i) => l?.chips === wanted[i].chips)});
  } catch (e) {
    self.postMessage(e instanceof DoesNotFit ? {...answer, refused: e.message} : {id, error: e.message || String(e)});
  }
};
