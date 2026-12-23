import {Wire} from './wire.mjs';

// Prepares the next stop ahead of time, so the page never waits for it.
const post = fn => {
  try { self.postMessage(fn()); } catch (e) { self.postMessage({error: e.message || String(e)}); }
};
let wire;
const next = temperature => post(() => ({stopped: wire.begin(temperature)}));
self.onmessage = ({data}) => {
  if (data.program) post(() => { wire = new Wire(data.program); return {loaded: true}; });
  if (data.value != null) post(() => ({went: wire.go(data.value, data.step), turn: data.turn}));
  if (wire && data.temperature != null) next(data.temperature);
};
