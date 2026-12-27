// The boot ROM for the emulated RP2040: node board/rom.mjs bootrom.ts OUT
//
// The float library in the real ROM may be used on an RP2040 only (or under GPLv2), and
// the flash routines drive a flash controller that the emulator does not have. So both are
// taken out. Each entry of theirs becomes two instructions, BKPT n and BX LR, and
// routines() below does the work when the processor gets there. What is left is
// Raspberry Pi's own code (BSD, 3 clauses), and the text of that licence goes along.
export const ERASE = 0xe1, PROGRAM = 0xe2, DOUBLE = 0x7f;

export function strip(words) {
  const rom = new DataView(new ArrayBuffer(words.length * 4));
  words.forEach((w, k) => rom.setUint32(4 * k, w, true));
  const table = at => {
    const found = {};
    for (at = rom.getUint16(at, true); rom.getUint16(at, true); at += 4) {
      found[String.fromCharCode(rom.getUint8(at), rom.getUint8(at + 1))] = rom.getUint16(at + 2, true);
    }
    return found;
  };
  const stub = (at, number) => { rom.setUint16(at, 0xbe00 | number, true); rom.setUint16(at + 2, 0x4770, true); };
  const code = table(0x14), data = table(0x16);
  stub(code.RE & ~1, ERASE);
  stub(code.RP & ~1, PROGRAM);
  for (const [from, to] of [[data.FS, data.FE], [data.DS, data.DE]]) {
    for (let at = from; at < to; at++) rom.setUint8(at, 0);
  }
  for (let k = 0; k < 32; k++) {
    for (const [base, target, number] of [[data.SF, data.FS + 4 * k, k], [data.SD, data.DS, DOUBLE]]) {
      stub(target, number);
      rom.setUint32(base + 4 * k, target | 1, true);
    }
  }
  return new Uint8Array(rom.buffer);
}

// The routines by the numbers of their stubs. r: the registers. The floats are the table
// of the RP2040 datasheet, 2.8.3.2. Conversions to integers round down and saturate.
const word = new DataView(new ArrayBuffer(8));
const toFloat = bits => { word.setInt32(0, (bits & 0x7f800000) === 0 ? bits & 0x80000000 : bits); return word.getFloat32(0); };
const toBits = x => {
  word.setFloat32(0, x);
  const bits = word.getInt32(0);
  return (bits & 0x7f800000) === 0 ? bits & 0x80000000 : bits;      // no denormal numbers
};
const clamp = (x, low, high) => Math.min(high, Math.max(low, Math.floor(x) || 0));
const int = x => clamp(x, -0x80000000, 0x7fffffff) | 0;
const uint = x => clamp(x, 0, 0xffffffff) | 0;
const wide = (r, x, signed) => {
  const top = 2n ** 63n, big = Number.isFinite(x) ? BigInt(Math.floor(x)) : x > 0 ? 2n * top : -2n * top;
  const v = signed ? (big >= top ? top - 1n : big < -top ? -top : big) : big < 0n ? 0n : big >= 2n * top ? 2n * top - 1n : big;
  r[0] = Number(BigInt.asIntN(32, v)); r[1] = Number(BigInt.asIntN(32, v >> 32n));
};
const big = r => (BigInt(r[1] | 0) << 32n) + BigInt(r[0] >>> 0);

export function float(number, core) {
  const r = core.registers, a = toFloat(r[0]), b = toFloat(r[1]), n = r[1] | 0;
  const compare = a < b ? -1 : a > b ? 1 : 0;
  const give = x => { r[0] = toBits(x); };
  switch (number) {
    case 0: return give(a + b);
    case 1: return give(a - b);
    case 2: return give(a * b);
    case 3: return give(a / b);
    case 4: case 21: r[0] = compare; return;
    case 5: core.N = compare < 0; core.Z = compare === 0; core.C = compare >= 0; core.V = false; return;
    case 6: return give(Math.sqrt(a));
    case 7: r[0] = int(a); return;
    case 8: r[0] = int(a * 2 ** n); return;
    case 9: r[0] = uint(a); return;
    case 10: r[0] = uint(a * 2 ** n); return;
    case 11: return give(r[0] | 0);
    case 12: return give((r[0] | 0) / 2 ** n);
    case 13: return give(r[0] >>> 0);
    case 14: return give((r[0] >>> 0) / 2 ** n);
    case 15: return give(Math.cos(a));
    case 16: return give(Math.sin(a));
    case 17: return give(Math.tan(a));
    case 19: return give(Math.exp(a));
    case 20: return give(Math.log(a));
    case 22: return give(Math.atan2(a, b));
    case 23: return give(Number(big(r)));
    case 24: return give(Number(big(r)) / 2 ** (r[2] | 0));
    case 25: return give(Number(BigInt.asUintN(64, big(r))));
    case 26: return give(Number(BigInt.asUintN(64, big(r))) / 2 ** (r[2] | 0));
    case 27: return wide(r, a, true);
    case 28: return wide(r, a * 2 ** n, true);
    case 29: return wide(r, a, false);
    case 30: return wide(r, a * 2 ** n, false);
    case 31: word.setFloat64(0, a); r[1] = word.getInt32(0); r[0] = word.getInt32(4); return;
    default: throw Error(`ROM routine ${number} is not there`);
  }
}

if (typeof process !== 'undefined' && process.argv?.[1]?.endsWith('rom.mjs')) {
  const fs = await import('fs');
  const words = fs.readFileSync(process.argv[2], 'utf8').match(/0x[0-9a-f]{8}/g).map(Number);
  if (words.length !== 4096) throw Error(`${words.length} words`);
  fs.writeFileSync(process.argv[3], strip(words));
}
