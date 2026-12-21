const {createChip} = require('./dist/chip.js');
const {tick} = createChip();
function readID() {
  function hold(ui, count) {
    let out;
    for (let i = 0; i < count; ++i) out = tick(ui);
    return out;
  }
  hold(0, 6);
  let id = 0;
  for (const byte of [2, 0x14, 0, 0, 0, 0, 0, 0]) {
    for (let bit = 7; bit >= 0; --bit) {
      const data = ((byte >> bit) & 1) << 5;
      id = (id << 1) | (hold(data, 6) >> 7);
      hold(data | 64, 6);
    }
  }
  hold(0, 6);
  hold(128, 12);
  if (![0x43480001, 0x43480002].includes(id)) throw Error('ID ' + id.toString(16));
  return id;
}
console.log(process.version, 'ID', readID().toString(16));
const rates = Array.from({length: 5}, () => {
  const start = performance.now();
  readID();
  return Math.round(792000 / (performance.now() - start));
});
console.log(rates, 'median clocks/s', [...rates].sort((a,b) => a-b)[2]);
