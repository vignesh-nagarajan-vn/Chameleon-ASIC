import {Bench} from './host.mjs';
import {play, READ, times} from './devices.mjs';

self.onmessage = ({data: {id, name, device}}) => {
  const got = [];
  let shown = 0, last = 0;
  const post = (part, more) => {
    const all = READ[name](got), at = times(name, got), ready = at.length;      // a message may still miss a part
    self.postMessage({id, part, said: all.slice(0, ready), times: at.slice(shown, ready), ...more});
    shown = ready;
  };
  try {
    play(Bench, device, (part, word) => {
      if (word) got.push(word);
      else if (performance.now() - last > 40) { last = performance.now(); post(part); }
    });
    post(1, {done: true, right: JSON.stringify(got.map(g => g.word)) === JSON.stringify(device.words)});
  } catch (e) {
    self.postMessage({id, error: e.message || String(e)});
  }
};
