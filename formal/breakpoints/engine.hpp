// One engine of the chip on words with unknown bits (bits.hpp), one slot per call,
// at DIV 1.0. It follows tools/chameleon/model.py, which stays the reference:
// check.py compares the two after every slot. It has the instructions that the
// breakpoint programs use and stops the proof at any other.
#pragma once
#include <cstring>
#include <stdexcept>
#include <string>
#include "bits.hpp"

struct Config { int side_count = 0, out_base = 3, in_base = 1; bool out_right = false; };

// A program in memory. `slot_of` is the place of a data word in the state, or -1.
struct Program {
  uint32_t words[1024] = {};
  int8_t slot_of[1024];
  uint32_t keep[16];                  // the bits of a data word that the proof keeps
  uint32_t dead[1024] = {};           // at this address, what no way on reads: see liveness.py
  int slots = 0, entry = 0;
  int slots_at = -1, miss = 0, hit = 0;   // if set, the breakpoint slots can do anything: see slot()
  Config cfg;
  // For order.py: the symbol of each data instruction, and of the slots as a whole.
  uint8_t note[1024] = {}, slots_symbol = 0;
  int ring_at = -1;                   // a buffer whose words are not followed: see formal/serial
  int table_at = -1;                  // 128 words, one for each device: only what is in them is not followed
  mutable uint32_t table[128] = {};   // for the comparison with the model, which takes one way only
  int slots_from = 0, slots_to = 0;   // where the code of the slots is, if it runs
  bool exact = false;                 // keep every bit: for the comparison with the model
  Program() { memset(slot_of, -1, sizeof slot_of); }
};

struct Engine {
  Word x, y, osr, isr;
  Word mem[12];
  Word loaded;
  uint16_t pc, stack[2], tmo, wait_tmo, wait_cnt, address;
  uint8_t depth, z, c, t;             // flags: 0, 1, 2 unknown
  uint8_t delay, stalled, busy;
  uint8_t out, oe;                    // levels of the pins 0 to 3
  uint8_t before;                     // the pins at the last slot
  uint8_t flags;                      // event flags
  uint8_t irq;
  uint8_t place;                      // 1 + the place of the buffer that this slot reads
  uint8_t pad;
};

struct Machine {
  const Program &p;
  explicit Machine(const Program &program) : p(program) {}

  void start(Engine &e) const {
    memset(&e, 0, sizeof e);
    e.pc = uint16_t(p.entry);
    for (int a = 0; a < 1024; a++) if (p.slot_of[a] >= 0) store(e, a, word(p.words[a]));
  }

  static bool decide(uint8_t known, Choices &ch) { return known == 2 ? ch.pick(2) : known; }
  static bool decide(uint8_t &known, Choices &ch, int) { known = uint8_t(decide(known, ch)); return known; }
  static int number(Word w) {
    if (w.u) throw std::runtime_error("the program needs the value of a word that is unknown");
    return int(w.v);
  }

  // One slot with the pins as `in`; `data` marks pins with data that is not followed.
  // Returns the symbol of the data instruction that completed, or 0.
  uint8_t slot(Engine &e, uint8_t in, uint8_t data, Choices &ch) const {
    uint8_t completed = 0;
    if (e.pc == p.slots_at && !e.delay) {
      // The code in the slots belongs to the host. Whatever it is, it takes some
      // time, leaves the pins, X and Y alone, and ends at `miss` or at `hit`.
      if (ch.eager || !ch.act()) e.pc = uint16_t(ch.pick(2) ? p.hit : p.miss), completed = p.slots_symbol;
    } else if (e.delay) e.delay--;
    else {
      uint32_t w = p.words[e.pc];
      uint8_t symbol = p.note[e.pc];
      if (p.slot_of[e.pc] >= 0) throw std::runtime_error("the program runs into its data");
      bool issue = !e.stalled;
      if (run(e, w, issue, in, data, ch)) e.stalled = 0, e.delay = uint8_t(w >> 22 & 31), completed = symbol;
      else e.stalled = 1;
      if (w >> 21 & 1 && p.cfg.side_count) throw std::runtime_error("side-set is not modeled");
    }
    e.before = in;
    // What the proof does not follow becomes unknown once it is stored.
    if (p.exact) return completed;
    e.isr = forget(e.isr), e.osr = forget(e.osr);
    if (!e.stalled) trim(e);
    return completed;
  }

 private:
  // What is dead becomes unknown. Should it be read after all, the proof gets
  // more behavior and not less.
  void trim(Engine &e) const {
    uint32_t dead = p.dead[e.pc];
    if (dead & 1) e.x = unknown(0xFFFF);
    if (dead & 2) e.y = unknown(0xFFFF);
    if (dead & 4) e.isr = unknown(~0u);
    if (dead & 8) e.osr = unknown(~0u);
    if (dead & 16) e.z = 2;
    if (dead & 32) e.c = 2;
    if (dead & 64) e.t = 2;
    for (int s = 0; s < p.slots; s++) if (dead >> (8 + s) & 1) e.mem[s] = unknown(~0u);
  }
  void store(Engine &e, int a, Word w) const {
    int s = p.slot_of[a];
    if (s < 0) throw std::runtime_error("the program writes to an address that is not a data word");
    if (!p.exact) w = forget(w), w.u |= ~p.keep[s];
    e.mem[s] = tidy(w);
  }
  Word fetch(const Engine &e, int a) const {
    int s = p.slot_of[a];
    return s >= 0 ? e.mem[s] : word(p.words[a]);
  }

  static uint8_t minus_one(Word &r) {           // the old value was not zero: 0, 1, 2
    uint8_t zero = is_zero(r);
    r = r.u ? unknown(0xFFFF) : word((r.v - 1) & 0xFFFF);
    return zero == 2 ? 2 : !zero;
  }

  uint8_t condition(Engine &e, int cond, int idx, uint8_t in) const {
    auto flip = [](uint8_t k) { return uint8_t(k == 2 ? 2 : !k); };
    switch (cond) {
      case 0: return 1;
      case 1: return is_zero(e.x);
      case 2: return minus_one(e.x);
      case 3: return is_zero(e.y);
      case 4: return minus_one(e.y);
      case 5: return flip(equal(e.x, e.y));
      case 6: return in >> idx & 1;
      case 7: return !(in >> idx & 1);
      case 14: return e.t;
      case 15: return flip(e.t);
      case 16: return e.flags >> idx & 1;
      case 17: return !(e.flags >> idx & 1);
      default: throw std::runtime_error("condition " + std::to_string(cond) + " is not modeled");
    }
  }

  static void pins(uint8_t &reg, int base, Word value, int count, Choices &ch) {
    for (int i = 0; i < count; i++) {
      int pin = (base + i) & 7;
      bool level = decide(uint8_t(value.u >> i & 1 ? 2 : value.v >> i & 1), ch);
      reg = uint8_t((reg & ~(1 << pin)) | level << pin);
    }
  }

  bool run(Engine &e, uint32_t w, bool issue, uint8_t in, uint8_t data, Choices &ch) const {
    int op = w >> 27, addr = w & 1023, idx = w >> 10 & 7, cond = w >> 13 & 31;
    int n = w & 31 ? w & 31 : 32;
    int next = e.pc == 1023 ? 0 : e.pc + 1;
    switch (op) {
      case 0: break;
      case 1: case 2: {
        uint8_t known = cond == 10 || cond == 11 ? decide(e.z, ch, 0)
                      : cond == 12 || cond == 13 ? decide(e.c, ch, 0) : condition(e, cond, idx, in);
        if (cond == 11 || cond == 13) known = !known;
        if (decide(known, ch)) {
          if (op == 2) {
            if (e.depth == 2) throw std::runtime_error("call with a full stack");
            e.stack[e.depth++] = uint16_t(next);
          }
          next = addr;
        }
        break;
      }
      case 3: {
        uint8_t known = condition(e, cond, idx, in);
        if (decide(known, ch)) {
          if (!e.depth) throw std::runtime_error("ret with an empty stack");
          next = e.stack[--e.depth];
          e.stack[e.depth] = 0;
        }
        break;
      }
      case 4: if (!wait(e, w, issue, in)) return false; break;
      case 5: {
        int dst = w >> 16 & 3, mask = w >> 8 & 255;
        if (dst == 0) e.out = uint8_t((e.out & ~mask) | (w & mask));
        else if (dst == 1) e.oe = uint8_t((e.oe & ~mask) | (w & mask));
        else (dst == 2 ? e.x : e.y) = word(w & 0xFFFF);
        break;
      }
      case 6: {                                 // out, to the left unless configured
        Word b = p.cfg.out_right ? low(e.osr, n) : e.osr >> (32 - n);
        e.osr = p.cfg.out_right ? e.osr >> n : e.osr << n;
        int dst = w >> 15 & 7;
        if (dst == 0) pins(e.out, p.cfg.out_base, b, n > 8 ? 8 : n, ch);
        else if (dst == 1) pins(e.oe, p.cfg.out_base, b, n > 8 ? 8 : n, ch);
        else if (dst == 2) e.x = low(b, 16);
        else if (dst == 3) e.y = low(b, 16);
        else if (dst != 4) throw std::runtime_error("this out is not modeled");
        break;
      }
      case 7: {                                 // in, to the left
        int src = w >> 15 & 7;
        uint32_t s = in, m = data;
        int r = p.cfg.in_base;
        Word v = src == 0 ? Word{((s >> r) | (s << (8 - r))) & 255, 0, ((m >> r) | (m << (8 - r))) & 255}
               : src == 1 ? e.x : src == 2 ? e.y : src == 3 ? word(0) : src == 6 ? e.osr
               : throw std::runtime_error("this in is not modeled");
        e.isr = (e.isr << n) | low(v, n);
        break;
      }
      case 8: {
        int dst = w >> 14 & 15, src = w >> 10 & 15, f = w >> 8 & 3;
        Word v = src == 0 ? Word{in, 0, data} : src == 1 ? e.x : src == 2 ? e.y : src == 3 ? word(0)
               : src == 4 ? e.isr : src == 5 ? e.osr : throw std::runtime_error("this mov is not modeled");
        if (f == 1) v = ~v;
        else if (f) throw std::runtime_error("this mov is not modeled");
        if (dst == 2) e.x = low(v, 16);
        else if (dst == 3) e.y = low(v, 16);
        else if (dst == 4) e.isr = v;
        else if (dst == 5) e.osr = v;
        else if (dst == 7) e.tmo = uint16_t(number(low(v, 16)));
        else throw std::runtime_error("this mov is not modeled");
        break;
      }
      case 10:                                  // push: the host reads in time
        e.isr = word(0);
        break;
      case 12: {
        int action = w >> 16 & 3, mask = w & 255;
        if (action == 0) e.flags |= uint8_t(mask);
        else if (action == 1) e.flags &= uint8_t(~mask);
        else if (action == 2) e.irq = 1;
        else throw std::runtime_error("an illegal evt");
        break;
      }
      case 13: case 14: {
        int reg = w >> 15 & 7, base = w >> 13 & 3;
        if (base == 3 || reg == 7 || (op == 13 && reg == 6)) throw std::runtime_error("an illegal ld or st");
        if (!e.busy) {
          e.busy = 1;
          if (base && op == 13 && addr == p.ring_at) {
            e.place = uint8_t(number(base == 1 ? e.x : e.y) + 1);
            e.loaded = unknown(0xFF);
            return false;
          }
          if (base && addr == p.table_at) {
            Word i = base == 1 ? e.x : e.y;
            if ((i.v | i.u) > 127) throw std::runtime_error("the program leaves its table");
            if (op == 13) e.loaded = p.exact ? word(p.table[number(i)]) : unknown(~0u);
            else if (p.exact) p.table[number(i)] = uint32_t(number(reg == 3 ? e.osr : reg == 4 ? e.isr : throw std::runtime_error("this st is not modeled")));
            return false;
          }
          int a = (base == 0 ? addr : number(base == 1 ? e.x : e.y) + addr) & 1023;
          if (op == 13) e.loaded = fetch(e, a);
          else store(e, a, reg == 0 ? e.x : reg == 1 ? e.y : reg == 2 ? (e.y << 16) | e.x
                     : reg == 3 ? e.osr : reg == 4 ? e.isr
                     : throw std::runtime_error("this st is not modeled"));
          return false;
        }
        e.busy = 0;
        if (base && w >> 12 & 1) throw std::runtime_error("[x++] is not modeled");
        if (op == 13) {
          if (reg == 0) e.x = low(e.loaded, 16);
          else if (reg == 1) e.y = low(e.loaded, 16);
          else if (reg == 3) e.osr = e.loaded;
          else if (reg == 4) e.isr = e.loaded;
          else throw std::runtime_error("this ld is not modeled");
          e.loaded = word(0);
        }
        break;
      }
      default:
        if (op < 16 || op > 23) throw std::runtime_error("opcode " + std::to_string(op) + " is not modeled");
        alu(e, op, w);
    }
    e.pc = uint16_t(next);
    return true;
  }

  static void alu(Engine &e, int op, uint32_t w) {
    Word &dst = w >> 17 & 1 ? e.y : e.x;
    Word a = dst, b = w >> 16 & 1 ? (w & 1 ? e.y : e.x) : word(w & 0xFFFF), r;
    bool known = !a.u && !b.u;
    switch (op) {
      case 16:
        r = known ? word((a.v + b.v) & 0xFFFF) : unknown(0xFFFF);
        e.c = known ? uint8_t((a.v + b.v) >> 16) : 2;
        break;
      case 17: case 23:
        r = known ? word((a.v - b.v) & 0xFFFF) : unknown(0xFFFF);
        // The least and the most that each side can be may already decide it.
        e.c = a.v >= (b.v | b.u) ? 1 : (a.v | a.u) < b.v ? 0 : 2;
        break;
      case 18: r = a & b; break;
      case 19: r = a | b; break;
      case 20: r = a ^ b; break;
      default: {
        int s = number(b) & 31;
        r = op == 21 ? low(a << s, 16) : a >> s;
        if (s) {
          int from = op == 21 ? 16 - s : s - 1;
          e.c = s > 16 ? 0 : a.u >> from & 1 ? 2 : uint8_t(a.v >> from & 1);
        }
      }
    }
    e.z = op == 17 || op == 23 ? equal(a, b) : is_zero(r);
    if (op != 23) dst = r;
  }

  bool wait(Engine &e, uint32_t w, bool issue, uint8_t in) const {
    int src = w >> 12 & 15, pol = w >> 16 & 1, idx = w & 7;
    bool timed = w >> 17 & 1, holds;
    if (issue) {
      if (timed) e.t = 0, e.wait_tmo = e.tmo;
      if (src == 5) e.wait_cnt = uint16_t(number(e.x));
    }
    if (src == 0) holds = (in >> idx & 1) == pol;
    else if (src == 1) holds = (in >> idx & 1) == pol && (e.before >> idx & 1) != pol;
    else if (src == 2) {
      int x = number(e.x);
      holds = ((in & x >> 8 & 255) == (x & 255)) == pol;
    } else if (src == 3) holds = (e.flags >> idx & 1) == pol;
    else if (src == 5) {
      holds = e.wait_cnt == 0;
      if (!holds) e.wait_cnt--;
    } else throw std::runtime_error("this wait is not modeled");
    if (holds) {
      if (src == 3 && w >> 3 & 1) e.flags = uint8_t(pol ? e.flags & ~(1 << idx) : e.flags | 1 << idx);
      e.wait_tmo = 0;
      return true;
    }
    if (timed) {
      if (!e.wait_tmo) { e.t = 1; return true; }
      e.wait_tmo--;
    }
    return false;
  }
};
