// The engine of the breakpoint proofs (formal/breakpoints/engine.hpp) against the
// instruction set (formal/isa/isa_step.sv), for KLEE. run.sh compiles and runs it.
//
// engine.hpp works on words with unknown bits, so one of its states stands for many
// real ones. What a search over all its states needs is this:
//
//   Take any state of engine.hpp and any real state that it stands for. Let the
//   reference do one slot on the real one. Then one of the ways on that engine.hpp
//   tries stands for the real state after the slot.
//
// `stands_for` is that relation, `slot` checks one slot of any instruction, and
// `forgetting` the step that makes dead values unknown. KLEE tries every path. A
// word that engine.hpp refuses with an error ends the path: it ends the search too.
#include <assert.h>
#include <klee/klee.h>
#define private public
#include "engine.hpp"
#undef private
#include "isa_step.h"

extern "C" {
// A throw ends the path without a verdict. `refused` counts for the vacuity check.
void *__cxa_allocate_exception(size_t) { static char room[64]; return room; }
void __cxa_throw(void *, void *, void (*)(void *)) { klee_silent_exit(0); }
void __cxa_free_exception(void *) {}
}

static uint32_t any(uint32_t mask, const char *name) {
  uint32_t v;
  klee_make_symbolic(&v, sizeof v, name);
  return v & mask;
}
// A field of the word with one path for each value: the solver then sees one instruction.
// The step is volatile, or Clang would make one formula of the loop.
static volatile uint32_t one = 1;
static uint32_t each(uint32_t count, const char *name) {
  uint32_t v = any(~0u, name);
  klee_assume(v < count);
  uint32_t k = 0;
  if (count & (count - 1)) {
    while (k + 1 < count && k != v) k += one;
  } else {                                                           // bit by bit: few conditions on each path
    for (uint32_t b = 1; b < count; b <<= 1) if (v & b) k += b * one;
  }
  return k;
}
// Only cases with this. klee_assume would call an empty case an error.
static void given(bool what) { if (!what) klee_silent_exit(0); }
static bool stands_for(Word w, uint32_t x) { return !((w.v ^ x) & ~w.u) & !(w.v & w.u); }
static bool stands_for(uint8_t flag, uint32_t x) { return (flag == 2) | (flag == x); }

// Everything but the memory. `word` is the instruction at PC.
static bool stands_for(const Engine &e, const IsaInput &s, uint32_t word) {
  uint32_t op = word >> 27, src = word >> 12 & 15;
  bool wait = (e.stalled != 0) & (op == 4), late = e.busy != 0;
  bool all = stands_for(e.x, s.x) & stands_for(e.y, s.y) & stands_for(e.osr, s.osr) & stands_for(e.isr, s.isr)
    & stands_for(e.z, s.z) & stands_for(e.c, s.c) & stands_for(e.t, s.t)
    & (e.pc == s.pc) & (e.depth == s.depth) & (e.tmo == s.tmo) & (e.delay == s.left)
    & (e.stalled == s.stalled) & (e.busy == s.busy) & (e.out == s.pins) & (e.oe == s.oes) & (e.before == s.prev)
    & (e.flags == s.flags) & (s.run == 1) & (s.lsel == 0) & (s.acc == 0);
  all &= ((e.depth == 0) | (e.stack[0] == s.stk0)) & ((e.depth < 2) | (e.stack[1] == s.stk1));
  // The counters of a WAIT count only while it waits, the word of an LD only while it is on its way.
  all &= !(wait & (word >> 17 & 1)) | (e.wait_tmo == s.wt);
  all &= !(wait & (src == 5)) | (e.wait_cnt == s.wx);
  all &= !late | (s.hold == word);
  all &= !(late & (op == 13)) | stands_for(e.loaded, s.mword);
  return all;
}

// No && or ||: they would double the paths.

// The states of engine.hpp that can come up. The last assert of `slot` shows that no slot leaves them.
static bool can_be(const Engine &e, uint32_t word) {
  uint32_t op = word >> 27;
  return (e.z < 3) & (e.c < 3) & (e.t < 3) & (e.depth < 3) & (e.stalled < 2) & (e.pc < 1024) & (e.delay < 32)
    & ((e.delay == 0) | (e.stalled == 0)) & (e.irq == 0) & (e.place == 0)
    & ((e.stalled & ((op == 13) | (op == 14))) == e.busy)
    & ((e.depth > 0) | (e.stack[0] == 0)) & ((e.depth > 1) | (e.stack[1] == 0)) & (e.stack[0] < 1024) & (e.stack[1] < 1024) & !(e.x.v >> 16 | e.x.u >> 16 | e.y.v >> 16 | e.y.u >> 16)
    & !((e.x.d & e.x.u) | e.x.d >> 16 | (e.y.d & e.y.u) | e.y.d >> 16 | e.osr.d | e.isr.d) & ((e.busy == 0) | (op != 13) | (e.loaded.d == 0));
}

// The answers for the choices of engine.hpp, taken from the real state. If they were wrong,
// the asserts would fail: they can only make the proof harder to pass.
static uint8_t answers[32];
static int asked;
static int answer(int n, bool) {
  klee_assert(n == 2 && asked < 32);
  return answers[asked++];
}
static void answer_branch(const IsaInput &s, uint32_t cond, uint32_t idx) {
  uint32_t real[18] = {1, s.x == 0, s.x != 0, s.y == 0, s.y != 0, s.x != s.y, s.in >> idx & 1, !(s.in >> idx & 1),
                       0, 0, s.z, s.z, s.c, s.c, s.t, !s.t, s.flags >> idx & 1, !(s.flags >> idx & 1)};
  answers[0] = answers[1] = cond < 18 ? uint8_t(real[cond]) : 0;
}
static void answer_pins(const Engine &e, const IsaInput &s, int n) {
  uint32_t u = s.out_right ? e.osr.u : e.osr.u >> (32 - n), v = s.out_right ? s.osr : s.osr >> (32 - n);
  int at = 0;
  for (int i = 0; i < n && i < 8; i++) if (u >> i & 1) answers[at++] = v >> i & 1;
}

static uint32_t any_instruction() {
  uint32_t op = OP;
  uint32_t rest = any(0x7FFFFFF, "rest");
  // Fields that pick what an instruction does, one path for each value.
  auto fix = [&](int at, int bits, const char *name) {
    uint32_t mask = ((1u << bits) - 1) << at;
    rest = (rest & ~mask) | each(1u << bits, name) << at;
  };
  if (op >= 1 && op <= 3) fix(13, 5, "cond");
  if (op == 4) fix(12, 4, "src"), fix(16, 2, "pol");
  if (op == 5 || op == 12) fix(16, 2, "dst");
#if defined(TO) && OP == 8
  rest = (rest & ~(15u << 14)) | TO << 14;                           // and MOV
  fix(8, 2, "function"), fix(10, 4, "src");
#elif defined(TO)
  rest = (rest & ~(7u << 15)) | TO << 15;                            // agree.py: OUT, LD and ST, register by register
  if (op == 13 || op == 14) fix(12, 3, "base");
#else
  if (op == 8) fix(8, 2, "function"), fix(10, 4, "src"), fix(14, 4, "dst");
#ifndef PINS
  if (op == 6 || op == 7) fix(15, 3, "dst");
#endif
  if (op == 13 || op == 14) fix(12, 6, "reg");
#endif
#ifdef PINS                                                           // agree.py: OUT to the pins
  rest = (rest & ~(7u << 15)) | PINS << 15;
#if COUNT                                                            // count by count up to 7
  rest = (rest & ~31u) | COUNT;
#else                                                                // from 8 on, 8 pins get a level
  given(((rest & 31) == 0) | ((rest & 31) > 7));
#endif
#endif
  if (op >= 16 && op <= 23) fix(16, 2, "reg"), fix(0, 1, "src");
  return op << 27 | rest;
}

static Program program;
static Engine e;
static IsaInput s;
static uint32_t code;                                                // the instruction at PC

// Turns any bits into a pair of states of which `e` stands for `s`, and leaves every such
// pair as it is (`nothing_missing`). The rest of `s`, which engine.hpp does not have, stays free.
static void make_pair(uint32_t depth, uint32_t stalled, uint32_t busy, bool waits) {
#define FREE(name, mask) s.name &= mask
  FREE(entry, 1023); FREE(pull_sel, 3); FREE(push_sel, 3); FREE(side_base, 7); FREE(x, 0xFFFF); FREE(y, 0xFFFF);
  FREE(osr_bits, 63); FREE(isr_bits, 63); FREE(stk0, 1023); FREE(stk1, 1023); FREE(wt, 0xFFFF); FREE(wx, 0xFFFF);
  FREE(z, 1); FREE(c, 1); FREE(t, 1); FREE(tx_empty, 1); FREE(rx_full, 1); FREE(l0_status, 255); FREE(l1_status, 255);
  FREE(l0_room, 63); FREE(l1_room, 63); FREE(l0_count, 63); FREE(l1_count, 63); FREE(l0_emit_ok, 1); FREE(l1_emit_ok, 1);
  auto fit = [](Word &w, uint32_t real, uint32_t mask) { w.u &= mask, w.v = real & ~w.u, w.d = 0; };
  // X and Y can hold levels of a pin with data that is not followed: a value and a mark.
  uint32_t dx = e.x.d, dy = e.y.d;
  fit(e.x, s.x, 0xFFFF), fit(e.y, s.y, 0xFFFF), e.x.d = dx & 0xFFFF & ~e.x.u, e.y.d = dy & 0xFFFF & ~e.y.u;
  fit(e.osr, s.osr, ~0u), fit(e.isr, s.isr, ~0u);
  e.z = e.z == 2 ? 2 : uint8_t(s.z), e.c = e.c == 2 ? 2 : uint8_t(s.c), e.t = e.t == 2 ? 2 : uint8_t(s.t);
  e.depth = uint8_t(depth), e.stalled = uint8_t(stalled), e.busy = uint8_t(busy);
  e.stack[0] = uint16_t(s.stk0 & (0 - uint32_t(depth > 0))), e.stack[1] = uint16_t(s.stk1 & (0 - uint32_t(depth > 1)));
  e.delay = waits ? e.delay & 31 : 0;
  e.pc &= 1023, e.irq = 0, e.place = 0;
  s.pc = e.pc, s.depth = depth, s.tmo = e.tmo, s.left = e.delay, s.stalled = stalled, s.busy = busy;
  s.pins = e.out, s.oes = e.oe, s.prev = e.before, s.flags = e.flags;
  uint32_t op = code >> 27;
  if (stalled && op == 4 && (code >> 17 & 1)) s.wt = e.wait_tmo;
  if (stalled && op == 4 && (code >> 12 & 15) == 5) s.wx = e.wait_cnt;
  if (busy) s.hold = code;
  if (busy && op == 13) fit(e.loaded, s.mword, ~0u);
  s.wrap_bottom = 0, s.wrap_top = 1023, s.div = 0x100, s.acc = 0;    // DIV 1.0, no wrap
  s.autopull = s.autopush = 0, s.in_right = 0, s.side_count = 0;
  s.out_right = program.cfg.out_right, s.out_base = uint32_t(program.cfg.out_base), s.in_base = uint32_t(program.cfg.in_base);
  s.c_start = s.c_stop = s.c_resume = 0, s.run = 1, s.lsel = 0;      // the host lets the engine run
}

static void any_config() {
  program.cfg.side_count = 0;
  program.cfg.out_base = int(any(7, "out_base")), program.cfg.in_base = int(any(7, "in_base"));
#ifdef RIGHT
  program.cfg.out_right = RIGHT;
#else
  program.cfg.out_right = any(1, "out_right");
#endif
}

// Shows that make_pair does not leave out a pair: one that is right comes out unchanged.
static void nothing_missing() {
  code = any_instruction();
  klee_make_symbolic(&e, sizeof e, "engine");
  klee_make_symbolic(&s, sizeof s, "real");
  any_config();
  uint32_t depth = each(3, "depth"), stalled = each(2, "stalled"), busy = each(2, "busy");
  given((e.depth == depth) & (e.stalled == stalled) & (e.busy == busy));
  given(can_be(e, code));
  given(stands_for(e, s, code));
  Engine e0 = e;
  IsaInput s0 = s;
  make_pair(depth, stalled, busy, e.delay != 0);
  uint32_t changed = 0;
#define SAME(name) changed |= s.name ^ s0.name
  // The rest of `s` is configuration, or has more bits here than in the chip.
  SAME(x); SAME(y); SAME(osr); SAME(isr); SAME(pc); SAME(depth); SAME(tmo); SAME(left);
  SAME(stalled); SAME(busy); SAME(pins); SAME(oes); SAME(prev); SAME(flags); SAME(hold); SAME(mword); SAME(run); SAME(lsel); SAME(acc);
  changed |= ((s.z ^ s0.z) | (s.c ^ s0.c) | (s.t ^ s0.t)) & 1;
  changed |= (s.wt ^ s0.wt) & 0xFFFF, changed |= (s.wx ^ s0.wx) & 0xFFFF;
  changed |= (s.stk0 ^ s0.stk0) & 1023, changed |= (s.stk1 ^ s0.stk1) & 1023;
  const uint8_t *now = (const uint8_t *)&e, *then = (const uint8_t *)&e0;
  bool loads = busy && code >> 27 == 13;
  for (size_t i = 0; i < sizeof e; i++)                              // e.loaded counts only for an LD on its way
    if (loads || i < offsetof(Engine, loaded) || i >= offsetof(Engine, loaded) + sizeof e.loaded) changed |= now[i] ^ then[i];
  klee_assert(!changed);
}

static uint32_t memory(uint32_t a, const char *name) {
  int k = program.slot_of[a];
  if (k < 0) return program.words[a];
  e.mem[k].v &= ~e.mem[k].u, e.mem[k].d = 0;
  return e.mem[k].v | (any(~0u, name) & e.mem[k].u);
}

// One slot of any instruction, from any state.
static void slot() {
#ifdef PINS
  bool waits = false;
#else
  bool waits = each(2, "waits");
#endif
  klee_make_symbolic(&program, sizeof program, "program");
  klee_make_symbolic(&e, sizeof e, "engine");
  klee_make_symbolic(&s, sizeof s, "real");
  // While a delay runs, the instruction does not matter: any word, in one path.
  code = waits ? OP << 27 | any(0x7FFFFFF, "rest") : any_instruction();
  uint32_t op = code >> 27;
  uint32_t stalled = waits ? 0 : op == 4 || op == 13 || op == 14 ? each(2, "stalled") : any(1, "stalled"), busy = stalled && (op == 13 || op == 14);
  // The program has `code` at PC. The proof stops at a data word that runs as code,
  // and it does not use the parts that stand for code of the host or for a buffer.
  program.slots_at = program.ring_at = program.table_at = -1, program.exact = false, program.slots = 0;
  any_config();
  uint32_t depth = op == 2 || op == 3 ? each(3, "depth") : any(3, "depth");
  given(depth < 3);
  make_pair(depth, stalled, busy, waits);
  given(!waits || e.delay != 0);                                     // a delay of 0 is the other case
  uint32_t pc = e.pc;
  given(program.words[pc] == code);
  given(program.slot_of[pc] == -1);
  uint8_t in = uint8_t(any(255, "in")), data = uint8_t(any(255, "data"));
  s.word = code, s.in = in;
  if (op == 10) s.rx_full = 0;                                       // PUSH: the host reads in time

  IsaOutput r;
  isa_step(s, r);
  given(program.dead[r.n_pc] == 0);                            // `forgetting` is about dead values
  uint32_t a = r.fx_mem_addr, at_a = 0;
  bool uses_memory = !waits && (op == 13 || op == 14);
  int slot_a = -1;
  if (uses_memory) {
    slot_a = int(each(13, "slot a")) - 1;                            // one path for each place, -1: not a data word
    given(program.slot_of[a] == slot_a);
    at_a = memory(a, "real a");
  }
  Word before[12];
  memcpy(before, e.mem, sizeof before);

  if (op >= 1 && op <= 3) answer_branch(s, code >> 13 & 31, code >> 10 & 7);
  if (op == 6 && !waits && (code >> 15 & 7) < 2) answer_pins(e, s, code & 31 ? code & 31 : 32);
  Choices ch;
  ch.coin = answer;
  Machine(program).slot(e, in, data, ch);                            // a refusal ends the path here

  // The reference after the slot, as the input of the next one.
  if (r.fx_mem && !r.fx_mem_we) s.mword = at_a;
  s.pc = r.n_pc, s.x = r.n_x, s.y = r.n_y, s.osr = r.n_osr, s.isr = r.n_isr, s.z = r.n_z, s.c = r.n_c, s.t = r.n_t;
  s.depth = r.n_depth, s.stk0 = r.n_stk0, s.stk1 = r.n_stk1, s.tmo = r.n_tmo, s.lsel = r.n_lsel, s.pins = r.n_pins;
  s.oes = r.n_oes, s.prev = r.n_prev, s.acc = r.n_acc, s.left = r.n_left, s.stalled = r.n_stalled, s.wt = r.n_wt;
  s.wx = r.n_wx, s.busy = r.n_busy, s.hold = r.n_hold, s.run = r.n_run;
  s.flags = (s.flags & ~r.fx_clr) | r.fx_set;
  klee_assert(e.irq == r.fx_irq);
  e.irq = 0;                                                         // the search takes it after every slot
  // While the instruction waits, the word at PC is the same one. After it, it does not matter.
  klee_assert(stands_for(e, s, code));
  klee_assert(can_be(e, code));
  // Memory. A store changes the word at `a` and no other, on both sides. Each data word has its
  // own place (`slot_of`), so what stood for the other words still does.
  bool stores = r.fx_mem && r.fx_mem_we;
  if (stores) klee_assert(slot_a >= 0 && stands_for(e.mem[slot_a], r.fx_mem_data) && !e.mem[slot_a].d);
  uint32_t changed = r.fx_mem && !uses_memory;
  for (int i = 0; i < 12; i++) if (!stores || i != slot_a)
    changed |= (before[i].v ^ e.mem[i].v) | (before[i].u ^ e.mem[i].u) | (before[i].d ^ e.mem[i].d);
  klee_assert(!changed);
  // What engine.hpp does not have, the instruction does not touch.
  klee_assert(!(r.fx_pull | r.fx_overflow | r.fx_l_send | r.fx_l_take | r.fx_l_mode | r.fx_l_crc_tx
                | r.fx_l_crc_rx | r.fx_l_emit | r.fx_l_line | r.fx_l_arm));
  klee_assert(!r.fx_push | (op == 10));
#ifdef REACHED
  klee_assert(!r.tr_retire);                                         // must fail: instructions do complete
#endif
}
// Making dead values unknown: whatever the tables call dead, the state still stands for the
// same real one. So a mistake in liveness.py cannot make the search miss a way on.
static void forgetting() {
  code = any(~0u, "code");
  klee_make_symbolic(&program, sizeof program, "program");
  klee_make_symbolic(&e, sizeof e, "engine");
  klee_make_symbolic(&s, sizeof s, "real");
  any_config();
  uint32_t depth = any(3, "depth"), stalled = 0, real[12];
  given(depth < 3);
  make_pair(depth, stalled, 0, true);
#pragma unroll
  for (int k = 0; k < 12; k++) real[k] = any(~0u, "real word"), e.mem[k].v = real[k] & ~e.mem[k].u;
  program.slots = 12, program.exact = false;
  Engine t = e;                                                      // a local copy: no path for each dead value
  Machine(program).trim(t);
  bool good = stands_for(t, s, code) & can_be(t, code);
#pragma unroll
  for (int k = 0; k < 12; k++) good &= stands_for(t.mem[k], real[k]);
  klee_assert(good);
}

// The first state: what the host's start command makes of an engine after reset.
static void beginning() {
  program.entry = int(any(1023, "entry"));
  for (int a = 0; a < 1024; a++) program.slot_of[a] = -1;            // the data words are loaded as they are
  klee_make_symbolic(&s, sizeof s, "real");
  any_config();
  make_pair(0, 0, 0, false);
  s.entry = uint32_t(program.entry), s.pins = s.oes = 0, s.flags = 0;
  s.c_start = 1;
  IsaOutput r;
  isa_step(s, r);
  s.pc = r.n_pc, s.x = r.n_x, s.y = r.n_y, s.osr = r.n_osr, s.isr = r.n_isr, s.z = r.n_z, s.c = r.n_c, s.t = r.n_t;
  s.depth = r.n_depth, s.tmo = r.n_tmo, s.lsel = r.n_lsel, s.pins = r.n_pins, s.oes = r.n_oes, s.prev = r.n_prev;
  s.acc = r.n_acc, s.left = r.n_left, s.stalled = r.n_stalled, s.busy = r.n_busy, s.run = r.n_run;
  Machine(program).start(e);
  code = any(~0u, "code");
  klee_assert(stands_for(e, s, code));
  klee_assert(can_be(e, code));
}

int main() {
#ifdef BEGIN
  beginning();
#elif defined MISSING
  nothing_missing();
#elif defined FORGET
  forgetting();
#else
  slot();
#endif
  return 0;
}
