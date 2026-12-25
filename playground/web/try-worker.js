import {runJob, explain} from './try.mjs';

self.onmessage = ({data: {id, job}}) => {
  try {
    const began = performance.now();
    const run = runJob(job, (stage, clock) => self.postMessage({id, stage, clock}));
    run.seconds = (performance.now() - began) / 1000;
    run.notes = explain(run, job);
    self.postMessage({id, run});
  } catch (e) {
    self.postMessage({id, error: e.message || String(e)});
  }
};
