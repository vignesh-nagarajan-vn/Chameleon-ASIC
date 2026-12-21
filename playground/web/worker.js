import {simulate} from './simulate.mjs';
import {runHex, runI2c, runCapture} from './examples.mjs';

const runs = {uart: simulate, hex: runHex, i2c: runI2c, capture: runCapture};

self.onmessage = ({data: {example, program, settings}}) => {
  try {
    const start = performance.now();
    const result = runs[example](program, settings,
                                 (progress, clock) => self.postMessage({progress, clock}));
    result.seconds = (performance.now() - start) / 1000;
    self.postMessage({result});
  } catch (e) {
    self.postMessage({error: e.message || String(e)});
  }
};
