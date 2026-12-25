import {unpack, patch, replay} from './replay.mjs';

let recording = null;
self.onmessage = async ({data: {url, change}}) => {
  try {
    if (!recording) {
      const reply = await fetch(url);
      if (!reply.ok) throw Error(`The recording did not load (${reply.status}).`);
      const data = await new Response(reply.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
      recording = unpack(new Uint8Array(data));
    }
    const began = performance.now();
    const run = replay(change ? patch(recording, ...change) : recording, (clock, clocks) => self.postMessage({clock, clocks}));
    self.postMessage({run: {...run, seconds: (performance.now() - began) / 1000}});
  } catch (e) {
    self.postMessage({error: e.message || String(e)});
  }
};
