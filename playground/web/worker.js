import {simulate} from './simulate.mjs';

self.onmessage = ({data: {program, settings}}) => {
  try {
    const result = simulate(program, settings, progress => self.postMessage({progress}));
    self.postMessage({result});
  } catch (e) {
    self.postMessage({error: e.message || String(e)});
  }
};
