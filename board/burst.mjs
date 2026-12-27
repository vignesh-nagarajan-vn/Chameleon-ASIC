// A faster way through the plain instructions of the emulated Cortex-M0+.
//
// rp2040js decides about each instruction with a chain of comparisons. A burst does the
// common ones from RAM, flash and boot ROM in one loop. It ends at the first instruction
// that it does not know, that touches anything but RAM and flash, or that can change an
// interrupt, and leaves that one to rp2040js. Registers, flags and cycle counts are those of
// rp2040js: test_burst.mjs runs both side by side over the start of the firmware and the
// self-test.
const RAM = 0x20000000, FLASH = 0x10000000;

export function makeBurst(mcu) {
  const {core} = mcu;
  const u = core.registers, r = new Int32Array(u.buffer, u.byteOffset, 16);
  const half = a => new Uint16Array(a.buffer, a.byteOffset, a.byteLength >> 1);
  const word = a => new Int32Array(a.buffer, a.byteOffset, a.byteLength >> 2);
  const flash8 = mcu.flash, flash16 = half(flash8), flash32 = word(flash8);
  const ram8 = mcu.sram, ram16 = half(ram8), ram32 = word(ram8);
  const rom16 = half(mcu.bootrom);
  const FLASH_SIZE = flash8.length, RAM_SIZE = ram8.length, ROM_SIZE = mcu.bootrom.length * 4;

  // Runs instructions while fewer than `limit` cycles have passed. Returns the cycles.
  return function burst(limit) {
    if (core.interruptsUpdated || core.waiting) return 0;
    let {N, Z, C, V} = core, pc = u[15] & ~1, cycles = 0;
    let a = 0, b = 0, x = 0, d = 0, n = 0, address = 0;
    run: while (cycles < limit) {
      let op;
      if ((a = pc - FLASH) >= 0 && a < FLASH_SIZE) op = flash16[a >> 1];
      else if ((a = pc - RAM) >= 0 && a < RAM_SIZE) op = ram16[a >> 1];
      else if (pc < ROM_SIZE) op = rom16[pc >> 1];
      else break;
      const m = op >> 3 & 7, t = op & 7;
      let kind;                                   // of a memory access, below
      switch (op >> 11) {
        case 0:                                   // LSLS immediate
          n = op >> 6 & 31; a = r[m]; r[t] = x = a << n;
          if (n) C = (a >>> 32 - n & 1) === 1;
          N = x < 0; Z = x === 0; pc += 2; cycles++; continue;
        case 1:                                   // LSRS immediate
          n = op >> 6 & 31; a = u[m]; r[t] = x = n ? a >>> n : 0;
          C = (a >>> (n ? n - 1 : 31) & 1) === 1;
          N = x < 0; Z = x === 0; pc += 2; cycles++; continue;
        case 2:                                   // ASRS immediate
          n = op >> 6 & 31 || 32; a = r[m]; r[t] = x = n < 32 ? a >> n : a >> 31;
          C = (a >> n - 1 & 1) === 1;
          N = x < 0; Z = x === 0; pc += 2; cycles++; continue;
        case 3:                                   // ADDS, SUBS, register or 3 bits
          b = op >> 6 & 7;
          if (!(op & 0x400)) b = u[b];
          a = u[m]; d = t;
          if (op & 0x200) { r[d] = x = a - b | 0; C = a >= b; V = ((a ^ b) & (a ^ x)) < 0; }
          else { r[d] = x = a + b | 0; C = a + b > 0xffffffff; V = (~(a ^ b) & (a ^ x)) < 0; }
          N = x < 0; Z = x === 0; pc += 2; cycles++; continue;
        case 4:                                   // MOVS
          x = op & 255; r[op >> 8 & 7] = x; N = false; Z = x === 0; pc += 2; cycles++; continue;
        case 5:                                   // CMP, 8 bits
          a = u[op >> 8 & 7]; b = op & 255; x = a - b | 0; C = a >= b; V = ((a ^ b) & (a ^ x)) < 0;
          N = x < 0; Z = x === 0; pc += 2; cycles++; continue;
        case 6:                                   // ADDS, 8 bits
          d = op >> 8 & 7; a = u[d]; b = op & 255; r[d] = x = a + b | 0;
          C = a + b > 0xffffffff; V = (~(a ^ b) & (a ^ x)) < 0;
          N = x < 0; Z = x === 0; pc += 2; cycles++; continue;
        case 7:                                   // SUBS, 8 bits
          d = op >> 8 & 7; a = u[d]; b = op & 255; r[d] = x = a - b | 0;
          C = a >= b; V = ((a ^ b) & (a ^ x)) < 0;
          N = x < 0; Z = x === 0; pc += 2; cycles++; continue;
        case 8:
          if (op < 0x4400) {
            switch (op >> 6 & 15) {
              case 0: r[t] = x = r[t] & r[m]; break;
              case 1: r[t] = x = r[t] ^ r[m]; break;
              case 2:                             // LSLS register
                n = u[m] & 255; a = r[t]; r[t] = x = n >= 32 ? 0 : a << n;
                if (n) C = n <= 32 && (a & 1 << 32 - n) !== 0;
                break;
              case 3:                             // LSRS register
                n = u[m] & 255; a = r[t]; r[t] = x = n >= 32 ? 0 : a >>> n;
                if (n) C = n <= 32 && (a >>> n - 1 & 1) === 1;
                break;
              case 10:                            // CMP
                a = u[t]; b = u[m]; x = a - b | 0; C = a >= b; V = ((a ^ b) & (a ^ x)) < 0; break;
              case 12: r[t] = x = r[t] | r[m]; break;
              case 13: r[t] = x = Math.imul(r[t], r[m]); break;
              case 14: r[t] = x = r[t] & ~r[m]; break;
              case 15: r[t] = x = ~r[m]; break;
              case 8: x = r[t] & r[m]; break;     // TST
              default: break run;                 // with a carry, and the rare shifts
            }
            N = x < 0; Z = x === 0; pc += 2; cycles++; continue;
          }
          n = op >> 3 & 15; d = op >> 4 & 8 | t;
          if ((op & 0xff00) === 0x4600) {         // MOV
            if (d === 13 || d === 15) break run;
            r[d] = n === 15 ? pc + 4 : r[n]; pc += 2; cycles++; continue;
          }
          if ((op & 0xff00) === 0x4400) {         // ADD
            if (d === 13 || d === 15) break run;
            r[d] = r[d] + (n === 15 ? pc + 4 : r[n]); pc += 2; cycles++; continue;
          }
          if ((op & 0xff00) === 0x4500) {         // CMP
            if (d === 15 || n === 15) break run;
            a = u[d]; b = u[n]; x = a - b | 0; C = a >= b; V = ((a ^ b) & (a ^ x)) < 0;
            N = x < 0; Z = x === 0; pc += 2; cycles++; continue;
          }
          if (t || n === 15) break run;
          x = u[n];                               // BX, BLX
          if (x >= 0xf0000000) break run;
          if (op & 0x80) r[14] = pc + 2 | 1;
          pc = x & ~1; cycles += 2; continue;
        case 9:                                   // LDR literal
          a = (pc + 4 & ~3) + ((op & 255) << 2);
          if ((x = a - FLASH) >= 0 && x < FLASH_SIZE) r[op >> 8 & 7] = flash32[x >> 2];
          else if ((x = a - RAM) >= 0 && x < RAM_SIZE) r[op >> 8 & 7] = ram32[x >> 2];
          else break run;
          pc += 2; cycles += 2; continue;
        case 10: case 11: address = u[op >> 6 & 7] + u[m]; kind = op >> 9 & 7; d = t; break;
        case 12: address = u[m] + (op >> 4 & 0x7c); kind = 0; d = t; break;
        case 13: address = u[m] + (op >> 4 & 0x7c); kind = 4; d = t; break;
        case 14: address = u[m] + (op >> 6 & 31); kind = 2; d = t; break;
        case 15: address = u[m] + (op >> 6 & 31); kind = 6; d = t; break;
        case 16: address = u[m] + (op >> 5 & 0x3e); kind = 1; d = t; break;
        case 17: address = u[m] + (op >> 5 & 0x3e); kind = 5; d = t; break;
        case 18: address = u[13] + ((op & 255) << 2); kind = 0; d = op >> 8 & 7; break;
        case 19: address = u[13] + ((op & 255) << 2); kind = 4; d = op >> 8 & 7; break;
        case 20: r[op >> 8 & 7] = (pc & ~3) + 4 + ((op & 255) << 2); pc += 2; cycles++; continue;
        case 21: r[op >> 8 & 7] = r[13] + ((op & 255) << 2); pc += 2; cycles++; continue;
        case 22:
          if (op < 0xb080) { r[13] = r[13] + ((op & 127) << 2); pc += 2; cycles++; continue; }
          if (op < 0xb100) { r[13] = r[13] - ((op & 127) << 2); pc += 2; cycles++; continue; }
          if ((op & 0xfe00) === 0xb400) {         // PUSH
            n = 0;
            for (x = op & 511; x; x &= x - 1) n += 4;
            a = u[13] - n; x = a - RAM;
            if (x < 0 || x + n > RAM_SIZE) break run;
            r[13] = a; x >>= 2;
            for (n = 0; n < 8; n++) if (op >> n & 1) { ram32[x++] = r[n]; cycles++; }
            if (op & 256) ram32[x] = r[14];
            pc += 2; cycles++; continue;
          }
          if ((op & 0xf600) === 0xb200 && op < 0xb300) {              // SXTH SXTB UXTH UXTB
            a = r[m]; n = op >> 6 & 3;
            r[t] = n === 0 ? a << 16 >> 16 : n === 1 ? a << 24 >> 24 : n === 2 ? a & 0xffff : a & 255;
            pc += 2; cycles++; continue;
          }
          break run;
        case 23:
          if ((op & 0xfe00) !== 0xbc00) break run;                    // POP
          x = u[13] - RAM;
          if (x < 0 || x + 36 > RAM_SIZE) break run;
          x >>= 2; n = x;
          if (op & 256) {
            for (a = op & 255; a; a &= a - 1) n++;
            b = ram32[n];
            if (b >>> 0 >= 0xf0000000) break run;                     // the end of an interrupt
          }
          for (n = 0; n < 8; n++) if (op >> n & 1) { r[n] = ram32[x++]; cycles++; }
          if (op & 256) { r[13] = RAM + (x + 1 << 2); pc = b & ~1; cycles += 3; }
          else { r[13] = RAM + (x << 2); pc += 2; cycles++; }
          continue;
        case 24: case 25: {                       // STMIA, LDMIA
          d = op >> 8 & 7; a = u[d]; n = 0;
          for (x = op & 255; x; x &= x - 1) n += 4;
          if (a & 3) break run;
          const load = op & 0x800;
          if ((x = a - RAM) >= 0 && x + n <= RAM_SIZE) {
            x >>= 2;
            if (load) { for (n = 0; n < 8; n++) if (op >> n & 1) { r[n] = ram32[x++]; a += 4; cycles++; } }
            else for (n = 0; n < 8; n++) if (op >> n & 1) { ram32[x++] = r[n]; a += 4; cycles++; }
          } else if (load && (x = a - FLASH) >= 0 && x + n <= FLASH_SIZE) {
            x >>= 2;
            for (n = 0; n < 8; n++) if (op >> n & 1) { r[n] = flash32[x++]; a += 4; cycles++; }
          } else break run;
          if (!(op >> d & 1)) r[d] = a;
          pc += 2; cycles++; continue;
        }
        case 26: case 27: {                       // B with a condition
          let go;
          switch (op >> 8 & 15) {
            case 0: go = Z; break;
            case 1: go = !Z; break;
            case 2: go = C; break;
            case 3: go = !C; break;
            case 4: go = N; break;
            case 5: go = !N; break;
            case 6: go = V; break;
            case 7: go = !V; break;
            case 8: go = C && !Z; break;
            case 9: go = !(C && !Z); break;
            case 10: go = N === V; break;
            case 11: go = N !== V; break;
            case 12: go = N === V && !Z; break;
            case 13: go = !(N === V && !Z); break;
            default: break run;                   // UDF, SVC
          }
          if (go) { pc += (op << 24 >> 23) + 4; cycles += 2; } else { pc += 2; cycles++; }
          continue;
        }
        case 28: pc += (op << 21 >> 20) + 4; cycles += 2; continue;
        case 30: {                                // BL
          if ((a = pc + 2 - FLASH) >= 0 && a < FLASH_SIZE) b = flash16[a >> 1];
          else if ((a = pc + 2 - RAM) >= 0 && a < RAM_SIZE) b = ram16[a >> 1];
          else break run;
          if ((b & 0xd000) !== 0xd000) break run;
          const s = op >> 10 & 1;
          x = -s << 24 | (1 ^ s ^ b >> 13 & 1) << 23 | (1 ^ s ^ b >> 11 & 1) << 22 | (op & 0x3ff) << 12 | (b & 0x7ff) << 1;
          r[14] = pc + 4 | 1; pc = pc + 4 + x; cycles += 3; continue;
        }
        default: break run;
      }
      // Loads and stores. kind: STR STRH STRB LDRSB LDR LDRH LDRB LDRSH
      address = address >>> 0;
      if ((x = address - RAM) >= 0 && x < RAM_SIZE) {
        switch (kind) {
          case 0: if (x & 3) break run; ram32[x >> 2] = r[d]; break;
          case 1: if (x & 1) break run; ram16[x >> 1] = r[d]; break;
          case 2: ram8[x] = r[d]; break;
          case 3: r[d] = ram8[x] << 24 >> 24; break;
          case 4: if (x & 3) break run; r[d] = ram32[x >> 2]; break;
          case 5: if (x & 1) break run; r[d] = ram16[x >> 1]; break;
          case 6: r[d] = ram8[x]; break;
          default: if (x & 1) break run; r[d] = ram16[x >> 1] << 16 >> 16;
        }
      } else if (kind > 2 && (x = address - FLASH) >= 0 && x < FLASH_SIZE) {
        switch (kind) {
          case 3: r[d] = flash8[x] << 24 >> 24; break;
          case 4: if (x & 3) break run; r[d] = flash32[x >> 2]; break;
          case 5: if (x & 1) break run; r[d] = flash16[x >> 1]; break;
          case 6: r[d] = flash8[x]; break;
          default: if (x & 1) break run; r[d] = flash16[x >> 1] << 16 >> 16;
        }
      } else break;
      pc += 2; cycles += 2;
    }
    core.N = N; core.Z = Z; core.C = C; core.V = V;
    r[15] = pc;
    core.cycles += cycles;
    return cycles;
  };
}
