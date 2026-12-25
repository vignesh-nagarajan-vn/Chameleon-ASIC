// Every reachable state of one engine with a program, between the two buses of
// bus.hpp. prove.py writes the input and reads the output.
//
//   explore PROGRAM [name=value ...]
//
// The search is breadth first and has no depth limit. It ends when no new state is
// left (a proof), at the first state that breaks a rule (a counterexample, the
// shortest one), or at `states` (no result). A visited state is kept as a 128-bit
// fingerprint: with 10^8 states, two that differ share one with probability 10^-23.
#include <algorithm>
#include <array>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <map>
#include <sstream>
#include "bus.hpp"
#include "engine.hpp"

struct State {
  Engine e;
  Bus b;
  uint8_t pulls[2];                   // what the engine wrote in the last two slots
  uint8_t pads[2], data[2];           // the lines in the last two slots
  uint8_t seen, seen_data;            // the lines behind the glitch filter
  uint8_t stopped;                    // the chip has raised its interrupt
  uint8_t queue[6];                   // for order.py: events that the automaton has not taken yet
  uint16_t node;                      // and its state
  uint16_t decided;                   // the branch on a data word that was its last step, or 0
};

struct Print { uint64_t a, b; };
inline bool operator==(Print x, Print y) { return x.a == y.a && x.b == y.b; }

static Print print_of(const State &s) {
  static_assert(sizeof(State) % 4 == 0, "whole words");
  uint32_t w[sizeof(State) / 4];
  memcpy(w, &s, sizeof s);
  uint64_t a = 0x9E3779B97F4A7C15, b = 0xC2B2AE3D27D4EB4F;
  for (uint32_t x : w) {
    unsigned __int128 p = (unsigned __int128)(a ^ x) * 0xD6E8FEB86659FD93ull;
    a = uint64_t(p) ^ uint64_t(p >> 64);
    unsigned __int128 q = (unsigned __int128)(b + x + 0x632BE59BD9B4E019ull) * 0xA0761D6478BD642Full;
    b = uint64_t(q) ^ uint64_t(q >> 64) ^ (b << 7);
  }
  return {a, b | 1};                  // never the empty entry
}

struct Seen {                         // fingerprint -> number of the state
  std::vector<Print> keys;
  std::vector<uint32_t> value;
  size_t mask, used = 0;
  explicit Seen(size_t n) : keys(n, Print{0, 0}), value(n), mask(n - 1) {}
  void grow() {
    Seen big(keys.size() * 2);
    for (size_t i = 0; i < keys.size(); i++) if (keys[i].b) big.add(keys[i], value[i]);
    *this = std::move(big);
  }
  // The number of the state, new or old.
  uint32_t add(Print p, uint32_t number) {
    if (used * 10 > keys.size() * 7) grow();
    size_t i = p.a & mask;
    while (keys[i].b) {
      if (keys[i] == p) return value[i];
      i = (i + 1) & mask;
    }
    keys[i] = p, value[i] = number, used++;
    return number;
  }
};

struct System {
  Program program;
  Judge judge;
  int filter = 1;                     // the glitch filter at 8 clocks, as the README asks
  int byte_slot = -1;
  // The automaton of order.py: go[node][symbol] is the next node + 1. Symbols up to
  // E_LAST are events, the others are data instructions of the program.
  std::vector<std::array<uint16_t, 256>> go;
  std::vector<bool> branch = std::vector<bool>(256);    // symbols of branches on a data word
  // Set when a state cannot happen: such a branch went a way that which_byte.py
  // rules out with the values, which are unknown here.
  mutable int impossible = 0;
  std::vector<bool> copies = std::vector<bool>(1024);   // stores of a byte of the controller

  // Takes the events for which the automaton waits.
  const char *take(State &s) const {
    while (s.queue[0]) {
      const auto &ways = go[s.node];
      if (!ways[s.queue[0]]) {
        for (int e = 1; e <= E_LAST; e++) if (ways[e]) return "an event comes that the automaton does not have here";
        return nullptr;               // the program has instructions left for the event before
      }
      s.node = uint16_t(ways[s.queue[0]] - 1), s.decided = 0;
      memmove(s.queue, s.queue + 1, sizeof s.queue - 1);
      s.queue[sizeof s.queue - 1] = 0;
    }
    return nullptr;
  }
  const char *order(State &s, uint8_t completed) const {
    for (uint8_t &e : s.b.events) {
      if (!e) break;
      size_t i = 0;
      while (i < sizeof s.queue && s.queue[i]) i++;
      if (i == sizeof s.queue) return "the program falls behind the events";
      s.queue[i] = e;
      if (judge.log) *judge.log += std::string(" #") + "?SPWRBknDax"[e];
      e = 0;
    }
    if (const char *bad = take(s)) return bad;
    if (!completed) return nullptr;
    uint16_t next = go[s.node][completed];
    if (!next && s.decided) {
      impossible = s.decided;
      return nullptr;
    }
    if (!next) return "a data instruction runs out of order";
    s.node = uint16_t(next - 1), s.decided = branch[completed] ? completed : 0;
    return take(s);
  }

  // One slot of everything. Returns what went wrong, or null.
  const char *step(State &s, Choices &ch) const {
    Machine machine(program);
    Bus &b = s.b;
    if (s.stopped && ch.act()) release(s, ch);
    const char *bad = judge.step(b, s.pulls[1], ch);
    if (bad) return bad;
    uint8_t pads = 0, data = uint8_t(b.data[0] << USDA | b.data[1] << DSDA);
    for (int i = 0; i < 4; i++) pads |= uint8_t(b.level[i] << i);
    uint8_t in = pads, in_data = data;
    if (filter) {                     // a line passes after two equal slots
      uint8_t same = uint8_t(~(s.pads[0] ^ s.pads[1]));
      s.seen = uint8_t((s.pads[0] & same) | (s.seen & ~same));
      s.seen_data = uint8_t((s.data[0] & same) | (s.seen_data & ~same));
      in = s.seen, in_data = s.seen_data;
    }
    s.pads[1] = s.pads[0], s.data[1] = s.data[0];
    s.pads[0] = pads, s.data[0] = data;
    if (s.stopped && (b.level[USCL] || b.level[DSCL])) return "a clock goes on while the bus is stopped";
    uint16_t at = s.e.pc;
    Word stored = s.e.x;
    uint8_t completed = machine.slot(s.e, in, in_data, ch);
    auto inside = [&](int pc) { return pc >= program.slots_from && pc < program.slots_to; };
    if (inside(at)) completed = inside(s.e.pc) ? 0 : program.slots_symbol;
    if (!go.empty()) {
      if (judge.log && completed) *judge.log += completed == program.slots_symbol ? " #slots" : at_text(at);
      if (completed && copies[at]) {
        uint32_t bit = 1u << (7 - judge.rules.follow);
        // R/W is followed whatever the bit.
        if (stored.u & bit || !!(stored.v & bit) != b.written) return "the program keeps another byte than the controller sent";
      }
      if (const char *wrong = order(s, completed)) return wrong;
    } else memset(b.events, 0, sizeof b.events);
    if (s.e.out & 15) return "the chip drives a line high";
    s.pulls[1] = s.pulls[0], s.pulls[0] = s.e.oe & 15;
    if (s.e.irq) {
      s.e.irq = 0, s.stopped = 1;
      bool write = b.d_kind == WRITE && b.d_k == 0 && b.pending[0] == T_BYTE;
      bool read = b.d_kind == READ && b.d_k == 8 && b.kind == READ && b.k == 0 && !b.pending[0];
      if (!write && !read) return "the chip stops at something that is not a data byte";
      if (b.level[USCL] || b.level[DSCL]) return "a clock is high at the stop";
    }
    return nullptr;
  }

  static std::string at_text(int at) {
    char text[16];
    snprintf(text, sizeof text, " @%x", at);
    return text;
  }

  // The host may write another byte, then it lets the bus go on.
  void release(State &s, Choices &ch) const {
    int edit = ch.pick(3);
    if (edit) {
      uint32_t bit = 1u << (7 - judge.rules.follow);
      uint32_t rest = program.exact ? uint32_t(s.e.x.v * 37) & 0xFF & ~bit : 0;
      s.e.mem[byte_slot] = Word{(edit == 2 ? bit : 0) | rest, program.exact ? 0 : 0xFF & ~bit, 0};
      (s.b.d_kind == READ ? s.b.read : s.b.written) = uint8_t(edit - 1);
    }
    s.e.flags |= 1;
    s.stopped = 0;
  }
};

// Is the exact word one of those that the word with unknown bits stands for?
static bool covers(Word a, Word x) { return !((a.v ^ x.v) & ~a.u); }
static bool covers(const Engine &a, const Engine &x, int slots) {
  bool all = covers(a.x, x.x) && covers(a.y, x.y) && covers(a.isr, x.isr) && covers(a.osr, x.osr)
    && covers(a.loaded, x.loaded) && (a.z == 2 || a.z == x.z) && (a.c == 2 || a.c == x.c) && (a.t == 2 || a.t == x.t)
    && a.pc == x.pc && a.depth == x.depth && !memcmp(a.stack, x.stack, sizeof a.stack) && a.tmo == x.tmo
    && a.wait_tmo == x.wait_tmo && a.wait_cnt == x.wait_cnt && a.delay == x.delay && a.stalled == x.stalled
    && a.busy == x.busy && (!a.busy || a.address == x.address) && a.out == x.out && a.oe == x.oe && a.before == x.before && a.flags == x.flags && a.irq == x.irq;
  for (int s = 0; s < slots; s++) all = all && covers(a.mem[s], x.mem[s]);
  return all;
}

// One slot for golden.py: who pulls what outside the chip, the lines, the engine
// after the slot, the byte that the host leaves when it lets go, what happened.
static void print_slot(const State &s, bool released, int byte_slot, const std::string &log) {
  printf("slot %d%d%d%d %x %x %x %x %x %x %x %d%d%d ", !s.b.scl, !s.b.sda, !s.b.d_scl, !s.b.d_sda, s.pads[0],
         s.e.pc, s.e.oe, s.e.x.v, s.e.y.v, s.e.isr.v, s.e.osr.v, s.e.z, s.e.c, s.e.t);
  if (released) printf("%x", s.e.mem[byte_slot].v);
  else printf("-");
  printf("%s\n", log.c_str());
}

// A random walk with every bit kept, printed for check.py, which runs the golden
// model on the same pulls. Next to it the engine with unknown bits: one of its
// ways on must cover the exact state after every slot.
static int walk(System sys, State s, long slots, uint32_t seed) {
  auto random = [&]() { return seed = seed * 1664525u + 1013904223u, seed >> 16; };
  Engine loose = s.e;
  Machine keep(sys.program);
  Program copy = sys.program;
  copy.exact = true;
  sys.program = copy;
  Machine(sys.program).start(s.e);
  for (int i = 0; i < 60; i++) {
    Choices ch;
    Machine(sys.program).slot(s.e, 15, 0, ch);
    s.pulls[1] = s.pulls[0], s.pulls[0] = s.e.oe & 15;
  }
  uint32_t lazy = 2;
  for (long i = 0; i < slots; i++) {
    if (random() % 200 == 0) lazy = 1 + random() % 40;
    std::vector<uint8_t> coins;
    // Choices taken at random: `act` is rare while the party is lazy.
    Choices ch;
    ch.coin = [&](int n, bool act) { return act ? random() % lazy == 0 : int(random() % uint32_t(n)); };
    State t = s;
    bool stopped = s.stopped;
    const char *bad = sys.step(t, ch);
    if (!bad && sys.impossible) bad = "a branch goes a way that which_byte.py rules out";
    if (bad) { printf("why %s\n", bad); return 1; }
    int edit = stopped && !t.stopped ? 1 : 0;
    if (edit) loose.mem[sys.byte_slot] = t.e.mem[sys.byte_slot], loose.flags |= 1;
    s = t;
    Choices ways;
    bool found = false;
    do {
      Engine e = loose;
      Machine m(keep.p);
      m.slot(e, s.seen, s.seen_data, ways);
      e.irq = 0;
      if (covers(e, s.e, sys.program.slots)) { loose = e, found = true; break; }
    } while (ways.next());
    if (!found) { printf("why the engine with unknown bits lost the exact state at %x\n", s.e.pc); return 1; }
    print_slot(s, edit, sys.byte_slot, "");
  }
  return 0;
}

int main(int argc, char **argv) {
  System sys;
  std::map<std::string, long> opt = {{"states", 130000000}, {"boot", 60}, {"walk", 0}, {"seed", 1}, {"example", 0}};
  std::ifstream file(argv[1]);
  std::string line;
  while (std::getline(file, line)) {
    std::istringstream in(line);
    std::string what;
    long a, b;
    in >> what >> std::hex >> a >> b;
    if (what == "word") sys.program.words[a] = uint32_t(b);
    else if (what == "data") sys.program.slot_of[a] = int8_t(sys.program.slots), sys.program.keep[sys.program.slots++] = uint32_t(b);
    else if (what == "dead") sys.program.dead[a] = uint32_t(b);
    else if (what == "byte") sys.byte_slot = sys.program.slot_of[a];
    else if (what == "slots") sys.program.slots_at = int(a), sys.program.miss = int(b);
    else if (what == "hit") sys.program.hit = int(a);
    else if (what == "note") sys.program.note[a] = uint8_t(b);
    else if (what == "slots_symbol") sys.program.slots_symbol = uint8_t(a);
    else if (what == "range") sys.program.slots_from = int(a), sys.program.slots_to = int(b);
    else if (what == "branch") sys.branch[size_t(a)] = true;
    else if (what == "copy") sys.copies[a] = true;
    else if (what == "go") {
      if (sys.go.size() <= size_t(std::max(a >> 8, b))) sys.go.resize(size_t(std::max(a >> 8, b)) + 1);
      sys.go[a >> 8][a & 255] = uint16_t(b + 1);
    }
    else if (what == "entry") sys.program.entry = int(a);
  }
  if (sys.program.slots > 12) { std::cerr << "too many data words\n"; return 2; }
  Rules &r = sys.judge.rules;
  std::map<std::string, int *> numbers = {
    {"hold_start", &r.up.hold_start}, {"low", &r.up.low}, {"high", &r.up.high}, {"setup_start", &r.up.setup_start},
    {"setup_stop", &r.up.setup_stop}, {"bus_free", &r.up.bus_free},
    {"valid", &r.valid}, {"rise", &r.rise}, {"follow", &r.follow}, {"filter", &sys.filter}};
  std::map<std::string, bool *> switches = {
    {"break_off", &r.break_off}, {"break_ninth", &r.break_ninth}, {"empty_transfer", &r.empty_transfer}, {"hold_clock", &r.hold_clock}};
  for (int i = 2; i < argc; i++) {
    std::string s = argv[i];
    size_t eq = s.find('=');
    std::string name = s.substr(0, eq);
    long v = atol(s.c_str() + eq + 1);
    if (numbers.count(name)) *numbers[name] = int(v);
    else if (switches.count(name)) *switches[name] = v;
    else if (name == "standard") { if (v) r.standard_mode(); }
    else if (opt.count(name)) opt[name] = v;
    else { std::cerr << "no option " << name << "\n"; return 2; }
  }

  // An example keeps every bit, so check.py can run its trace on the golden model.
  bool example = opt["example"];
  sys.program.exact = example;
  if (example) r.hold_clock = false;
  State first;
  memset(&first, 0, sizeof first);
  Machine(sys.program).start(first.e);
  sys.judge.start(first.b);
  first.pads[0] = first.pads[1] = first.seen = 15;
  for (long i = 0; i < opt["boot"]; i++) {        // the chip starts on an idle bus
    Choices ch;
    Machine(sys.program).slot(first.e, 15, 0, ch);
    first.pulls[1] = first.pulls[0], first.pulls[0] = first.e.oe & 15;
  }

  if (opt["walk"]) return walk(sys, first, opt["walk"], uint32_t(opt["seed"]));

  Seen seen(1 << 20);
  std::vector<uint32_t> parent = {0};
  std::vector<std::pair<uint32_t, uint32_t>> silent;   // steps in which only the chip can go on
  std::vector<uint8_t> owing;
  std::vector<State> now = {first}, later;
  std::vector<uint32_t> now_at = {0}, later_at;
  std::vector<uint64_t> dropped(256);
  std::vector<bool> ran(1024), nodes(sys.go.size());
  seen.add(print_of(first), 0);
  owing.push_back(sys.judge.owes(first.b));
  uint64_t steps = 0;
  long depth = 0;
  uint64_t stops = 0, edits = 0;
  uint64_t starts = 0, ends = 0, refused = 0, reads = 0, writes = 0, broken = 0;
  const char *bad = nullptr;
  uint32_t bad_at = 0;
  std::vector<uint8_t> bad_choice;
  while (!now.empty() && !bad && long(parent.size()) < opt["states"]) {
    later.clear(), later_at.clear();
    for (size_t i = 0; i < now.size() && !bad; i++) {
      Choices ch;
      ch.eager = example;
      do {
        State s = now[i];
        const Bus &was = now[i].b;
        try { bad = sys.step(s, ch); }
        catch (const std::exception &x) { static std::string text; text = x.what(); bad = text.c_str(); }
        steps++;
        if (sys.impossible) { dropped[sys.impossible]++, sys.impossible = 0; continue; }
        if (bad) { bad_at = now_at[i], bad_choice = ch.taken; break; }
        ran[s.e.pc] = true;
        if (!nodes.empty()) nodes[s.node] = true;
        stops += s.stopped && !now[i].stopped;
        edits += now[i].stopped && !s.stopped && ch.taken.size() > 1 && ch.taken[1];
        if (was.phase == HIGH && s.b.phase == START_HOLD) starts++, broken += was.k != 0 || was.kind == READ;
        if (was.phase == HIGH && s.b.phase == FREE) ends++, broken += was.k != 0 || was.kind == READ;
        if (was.d_k == 8 && s.b.d_kind != was.d_kind) refused += s.b.d_kind == END, reads += s.b.d_kind == READ, writes += s.b.d_kind == WRITE;
        Print p = print_of(s);
        uint32_t fresh = uint32_t(parent.size()), at = seen.add(p, fresh);
        if (at == fresh) {
          parent.push_back(now_at[i]);
          owing.push_back(sys.judge.owes(s.b) && !s.stopped);
          later.push_back(s), later_at.push_back(at);
        }
        if (ch.passive && owing[now_at[i]] && owing[at]) silent.push_back({now_at[i], at});
      } while (ch.next());
    }
    now.swap(later), now_at.swap(later_at);
    depth++;
  }
  bool closed = !bad && now.empty();
  // A loop of silent steps is a chip that never does what it owes. Take away the
  // states without a way on, again and again; what is left lies on a loop or before one.
  uint64_t loops = 0;
  if (closed) {
    std::vector<uint32_t> out(parent.size());
    std::vector<uint32_t> begin(parent.size() + 1);
    for (auto &x : silent) out[x.first]++, begin[x.second + 1]++;
    for (size_t i = 0; i < parent.size(); i++) begin[i + 1] += begin[i];
    std::vector<uint32_t> back(silent.size()), fill(begin.begin(), begin.end() - 1);
    for (auto &x : silent) back[fill[x.second]++] = x.first;
    std::vector<uint32_t> todo;
    uint64_t left = 0;
    for (uint32_t i = 0; i < parent.size(); i++) if (owing[i]) { left++; if (!out[i]) todo.push_back(i); }
    while (!todo.empty()) {
      uint32_t i = todo.back(); todo.pop_back(), left--;
      for (uint32_t j = begin[i]; j < begin[i + 1]; j++) if (!--out[back[j]]) todo.push_back(back[j]);
    }
    loops = left;
    if (loops) {
      bad = "the chip never does what it has to do next";
      for (uint32_t i = 0; i < parent.size(); i++) if (owing[i] && out[i]) { bad_at = i; break; }
    }
  }
  printf("result %s\n", bad ? "broken" : closed ? "proved" : "open");
  printf("states %zu\nsteps %llu\ndepth %ld\n", parent.size(), (unsigned long long)steps, depth);
  printf("starts %llu\nstops %llu\nbroken_off %llu\nrefused %llu\nreads %llu\nwrites %llu\nbreaks %llu\nedits %llu\n",
         (unsigned long long)starts, (unsigned long long)ends, (unsigned long long)broken, (unsigned long long)refused,
         (unsigned long long)reads, (unsigned long long)writes, (unsigned long long)stops, (unsigned long long)edits);
  printf("nodes %ld\n", long(std::count(nodes.begin(), nodes.end(), true)));
  printf("dropped");
  for (int a = 0; a < 1024; a++) if (sys.program.note[a] && dropped[sys.program.note[a]]) printf(" %x", a);
  printf("\n");
  printf("ran");
  for (int i = 0; i < 1024; i++) if (ran[i]) printf(" %x", i);
  printf("\n");
  if (!bad) return 0;
  printf("why %s\n", bad);
  // The way there: every step again, with the choice that leads to the next state.
  std::vector<uint32_t> way;
  for (uint32_t i = bad_at; i; i = parent[i]) way.push_back(i);
  std::reverse(way.begin(), way.end());
  State s = first;
  std::string log;
  sys.judge.log = &log;
  for (uint32_t want : way) {
    Choices ch;
    ch.eager = example;
    State t;
    do {
      t = s, log.clear();
      sys.step(t, ch);
      if (seen.add(print_of(t), ~0u) == want) break;
    } while (ch.next());
    print_slot(t, s.stopped && !t.stopped, sys.byte_slot, log);
    s = t;
  }
  if (!loops) {
    Choices ch;
    ch.eager = example;
    ch.taken = bad_choice, ch.sizes.assign(bad_choice.size(), 255);
    log.clear();
    try { sys.step(s, ch); } catch (const std::exception &) {}
    print_slot(s, false, sys.byte_slot, log);
  }
  return 0;
}
