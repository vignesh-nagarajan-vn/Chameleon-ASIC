// The layout of the chip and the nets that switched in it, as scripts/livedie/pack.py wrote them.
// No drawing here, so the checks can use the same code as the page.

class Column {
  constructor(bytes) { this.bytes = bytes; this.k = 0; }
  byte() { return this.bytes[this.k++]; }
  number() {
    let v = 0, shift = 1, b;
    do { b = this.bytes[this.k++]; v += (b & 127) * shift; shift *= 128; } while (b > 127);
    return v;
  }
  signed() { const v = this.number(); return v & 1 ? -(v + 1) / 2 : v / 2; }
}

function open(buffer) {
  const size = new DataView(buffer).getUint32(0, true), bytes = new Uint8Array(buffer);
  const head = JSON.parse(new TextDecoder().decode(bytes.subarray(4, 4 + size)));
  const columns = {};
  let at = 4 + size;
  for (const [name, length] of head.columns) { columns[name] = new Column(bytes.subarray(at, at + length)); at += length; }
  if (at !== bytes.length) throw new Error('the file is cut');
  return [head, columns];
}

export async function unpack(response) {
  const data = await response.arrayBuffer(), head = new Uint8Array(data, 0, 2);
  if (head[0] !== 31 || head[1] !== 139) return data;                 // the server has unpacked it
  return new Response(new Blob([data]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
}

// pieces: x0 y0 x1 y1, net, way from the driver in um. In the order of the file. layer: 0 to 2 for Metal2 to Metal4
export function readDie(buffer) {
  const [head, col] = open(buffer), {nets} = head;
  const block = col.block.bytes.slice(), first = new Uint32Array(nets + 1);
  for (let n = 0; n < nets; n++) first[n + 1] = first[n] + col.count.number();
  const total = first[nets], pieces = new Uint16Array(total * 6), layer = new Uint8Array(total), length = new Float32Array(nets);
  const xs = [], ys = [], ways = [], [gx, gy] = head.grid;
  let x = 0, y = 0, out = 0;
  for (let n = 0; n < nets; n++) {
    x += col.start.signed(); y += col.start.signed();
    xs.length = ys.length = ways.length = 0;
    xs.push(x); ys.push(y); ways.push(0);
    for (let p = first[n]; p < first[n + 1]; p++) {
      const code = col.piece.byte(), from = xs.length - 1 - (code & 16 ? col.back.number() : 0), run = col.run.number();
      const dx = [run, -run, 0, 0][code & 3], dy = [0, 0, run, -run][code & 3];
      const x0 = xs[from], y0 = ys[from], um = Math.abs(dx) * gx + Math.abs(dy) * gy, way = ways[from] + um;
      xs.push(x0 + dx); ys.push(y0 + dy); ways.push(way);
      layer[p] = code >> 2 & 3;
      if (layer[p] < 3) length[n] += um;
      pieces.set([x0, y0, x0 + dx, y0 + dy, n, Math.round(ways[from])], out);
      out += 6;
    }
  }
  return {...head, block, first, pieces, layer, length};
}

export function readScene(buffer) {
  const [head, col] = open(buffer);
  const bounds = many => { const b = new Uint32Array(head.clocks + 1); for (let k = 0; k < head.clocks; k++) b[k + 1] = b[k] + many.number(); return b; };
  const first = bounds(col.many), pinFirst = bounds(col.pin_many), change = new Uint16Array(first[head.clocks]);
  for (let k = 0; k < head.clocks; k++) for (let j = first[k], last = 0; j < first[k + 1]; j++) change[j] = last += col.at.number();
  return {...head, first, change, pinFirst, pinChange: col.pin.bytes};
}

// Walks through a scene. After step(), `lit` has a 1 for each net that switched in clock `clock`.
export class Player {
  constructor(scene, nets) {
    this.scene = scene; this.nets = nets;
    this.sets = [0, 1, 2, 3].map(() => new Uint8Array(nets));
    this.rewind();
  }
  rewind() { this.clock = -1; for (const s of this.sets) s.fill(0); }
  step() {
    const {first, change, clocks} = this.scene;
    if (this.clock + 1 >= clocks) return null;
    const k = ++this.clock, set = this.sets[k & 3];
    for (let j = first[k]; j < first[k + 1]; j++) set[change[j]] ^= 1;
    return set;
  }
  seek(clock) {
    if (clock < this.clock) this.rewind();
    while (this.clock < clock && this.step());
    return this.sets[this.clock & 3];
  }
}

// The levels of the pins of a scene: for each pin a list of the clocks at which it changes, from its first level.
export function pinEdges(scene) {
  const edges = scene.pins.map(() => []);
  for (let k = 0; k < scene.clocks; k++) for (let j = scene.pinFirst[k]; j < scene.pinFirst[k + 1]; j++) edges[scene.pinChange[j]].push(k);
  return edges;
}
