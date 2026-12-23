import {Serial} from './serial.mjs';

let line;
self.onmessage = ({data}) => {
  try {
    if (data.program) line = new Serial(data.program);
    const answer = data.text != null ? {held: line.send(data.text)}
      : data.change != null ? {went: line.go(data.change)} : {ready: true};
    self.postMessage(answer);
  } catch (e) { self.postMessage({error: e.message || String(e)}); }
};
