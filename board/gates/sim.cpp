// The chip as gates, for gates.mjs. After a clock only the gates whose inputs changed are
// computed again. sim CIRCUIT [stuck NET VALUE | late]: a file of compile.py, and one
// net of it that never moves, or a counter that is wrong after the shortcut below.
//
// Most of the time the chip waits for the microcontroller, and only its clock counter and
// the four time slots move, or a lane goes around in its bit time. So when all flip-flops but
// the upper bits of the counter are back where they were P clocks ago, it tries P clocks in
// which those bits are "unknown" (2). If all comes back again, and nothing became unknown, it
// will do so for any value of the counter: whole rounds of P up to the next change of a pin
// are left out, and the counter goes on by their number.
//
// Two pipes, 32-bit words.
// In:  count, ui_in | uio_in << 8 | rst_n << 16      run up to count clocks with these inputs
//      0, seed                                       new power: every register is random
// Out: clocks that ran, outputs, clocks left out     it stops after a clock that moved an output
// Outputs are uo_out | uio_out << 8 | uio_oe << 16, as in board/to_js.ml.
#include <unistd.h>

#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <map>
#include <random>
#include <sstream>
#include <string>
#include <vector>

struct Gate { uint64_t table; int out, count, in[6], level; };
struct Flop { int q, d, enable, reset, low, value, wait; bool frozen; };
struct Memory { bool macro; std::vector<int> in, out; bool frozen; std::vector<uint32_t> words; };

static std::vector<Gate> gates;
static std::vector<Flop> flops;
static std::vector<Memory> memories;
static std::vector<uint8_t> net;
static std::vector<int> user_at, users;  // the readers of each net: a gate g is 4g, flop 4g+1, reset 4g+2, memory 4g+3
static std::vector<std::vector<int>> level;
static std::vector<uint8_t> waiting, flop_waits, memory_waits;
static std::vector<int> flop_list, memory_list, reset_list;
static std::map<std::string, std::vector<int>> port;
static int stuck = -1, stuck_value;
static std::vector<int> flop_of;                       // the flip-flop behind each net, or -1
static bool changed_out;
static std::vector<uint64_t> salt;                   // of each flip-flop, 0 for other nets
static uint64_t state;                                // a hash of what the flip-flops hold
static std::vector<uint8_t> is_out;

static void set(int n, int value) {
  if (net[n] == value || n == stuck) return;
  net[n] = value;
  state ^= salt[n];
  changed_out |= is_out[n];
  for (int i = user_at[n]; i < user_at[n + 1]; i++) {
    const int u = users[i] >> 2;
    switch (users[i] & 3) {
      case 0: if (!waiting[u]) { waiting[u] = 1; level[gates[u].level].push_back(u); } break;
      case 1: if (!flop_waits[u]) { flop_waits[u] = 1; flop_list.push_back(u); } break;
      case 2: reset_list.push_back(u); break;
      case 3: if (!memory_waits[u]) { memory_waits[u] = 1; memory_list.push_back(u); } break;
    }
  }
}
static int unknown(const Gate &g) {  // is the output the same for all values of the unknown inputs?
  int seen = 0;
  for (int i = 0; i < 1 << g.count; i++) {
    bool fits = true;
    for (int k = 0; k < g.count; k++) fits &= net[g.in[k]] == 2 || net[g.in[k]] == (i >> k & 1);
    if (fits) seen |= 1 << (g.table >> i & 1);
  }
  return seen == 3 ? 2 : seen >> 1;
}
static int compute(const Gate &g) {
  int i = 0, any = 0;
  for (int k = 0; k < g.count; k++) i |= net[g.in[k]] << k, any |= net[g.in[k]];
  return any & 2 ? unknown(g) : g.table >> i & 1;
}
static bool in_reset(const Flop &f) { return f.reset >= 0 && (net[f.reset] ^ f.low) == 1; }
static void settle() {
  do {
    for (auto &l : level) {
      for (size_t i = 0; i < l.size(); i++) {
        waiting[l[i]] = 0;
        set(gates[l[i]].out, compute(gates[l[i]]));
      }
      l.clear();
    }
    std::vector<int> now;
    now.swap(reset_list);
    for (int u : now)
      if (!flops[u].wait && in_reset(flops[u])) set(flops[u].q, flops[u].value);
  } while (!reset_list.empty() || std::any_of(level.begin(), level.end(), [](auto &l) { return !l.empty(); }));
}

static std::vector<uint8_t> counts;                   // 1: an upper bit of the clock counter
static bool trial, failed;
static std::vector<std::pair<int, int>> undo;         // what the trial changed: net, value before
static uint32_t number(const std::vector<int> &pins, int first, int count) {
  uint32_t v = 0;
  for (int i = 0; i < count; i++) v |= uint32_t(net[pins[first + i]]) << i;
  return v;
}
static void clock_edge() {
  static std::vector<std::pair<int, int>> next;
  next.clear();
  for (int u : flop_list) {
    const Flop &f = flops[u];
    flop_waits[u] = 0;
    if (f.frozen) continue;
    if (trial) {
      if (counts[u]) continue;
      failed |= (f.reset >= 0 && net[f.reset] == 2) || (f.enable >= 0 && net[f.enable] == 2)
        || ((f.enable < 0 || net[f.enable]) && net[f.d] == 2 && !in_reset(f));
    }
    if (in_reset(f)) next.push_back({f.q, f.value});
    else if (f.enable < 0 || net[f.enable]) next.push_back({f.q, net[f.d]});
  }
  flop_list.clear();
  for (int u : memory_list) {
    Memory &m = memories[u];
    memory_waits[u] = 0;
    if (m.frozen) continue;
    if (trial) {
      for (int n : m.in) failed |= net[n] == 2 && net[m.in[0]];
      failed |= net[m.in[0]] && net[m.in[1]];           // a write
    }
    auto read = [&](uint32_t w) {
      for (size_t i = 0; i < m.out.size(); i++) next.push_back({m.out[i], w >> i & 1});
    };
    if (m.macro) {  // MEN WEN REN ADDR DIN BM BIST_EN, as in demos/jtag-gdb/rtl/sram_macro.v
      if (!net[m.in[0]] || net[m.in[77]]) continue;
      uint32_t &w = m.words[number(m.in, 3, 10)];
      if (net[m.in[1]]) {
        const uint32_t mask = number(m.in, 45, 32);
        w = (w & ~mask) | (number(m.in, 13, 32) & mask);
      }
      if (net[m.in[2]]) read(w);
    } else {        // CE WE BYTE0 BYTE1 ADDR DIN, as in fpga/sim/cells.v
      if (!net[m.in[0]]) continue;
      uint32_t &w = m.words[number(m.in, 4, 10)];
      if (net[m.in[1]]) {
        const uint32_t mask = (net[m.in[2]] ? 0x1ff : 0) | (net[m.in[3]] ? 0x3fe00 : 0);
        w = (w & ~mask) | (number(m.in, 14, 18) & mask);
      } else read(w);
    }
  }
  memory_list.clear();
  for (auto &n : next) {
    if (trial && net[n.first] != n.second) undo.push_back({n.first, net[n.first]});
    set(n.first, n.second);
  }
  settle();
}

static std::vector<int> upper;                        // the upper bits of the clock counter, in order
static void flag_all_that_wait() {
  for (int u : upper) if (!flop_waits[u]) { flop_waits[u] = 1; flop_list.push_back(u); }
  for (size_t m = 0; m < memories.size(); m++) if (!memory_waits[m]) { memory_waits[m] = 1; memory_list.push_back(m); }
}
static bool late;                                     // a planted fault
static bool skip(uint32_t round, uint32_t rounds) {  // leaves out round * rounds clocks, or nothing
  if (upper.empty()) return false;
  const std::vector<int> &q = upper;
  uint64_t value = 0;
  for (size_t i = 0; i < q.size(); i++) value |= uint64_t(net[flops[q[i]].q]) << i;
  const uint64_t was = state;
  trial = true, failed = changed_out = false;
  undo.clear();
  for (int u : q) set(flops[u].q, 2);
  settle();
  for (int i = 0; i < int(round) && !failed && !changed_out; i++) clock_edge();
  bool same = !failed && !changed_out && state == was;
  if (same) {                                         // did everything come back?
    static std::map<int, int> before;
    before.clear();
    for (auto &c : undo) before.insert(c);
    for (auto &c : before) same &= net[c.first] == c.second;
  }
  trial = false;
  if (same) value += uint64_t(round / 4) * rounds + late;
  else
    for (size_t i = undo.size(); i--;) {
      set(undo[i].first, undo[i].second);
      const int f = flop_of[undo[i].first];
      if (f >= 0 && !flop_waits[f]) { flop_waits[f] = 1; flop_list.push_back(f); }
    }
  for (size_t i = 0; i < q.size(); i++) set(flops[q[i]].q, value >> i & 1);
  settle();
  flag_all_that_wait();
  changed_out = false;
  state = was;
  return same;
}

// The flip-flops that depend on nothing but each other, each on one more than the one before:
// a counter. The first two bits count to four with the time slots. It has to count when tried.
static void find_counter(const std::vector<int> &driver) {
  const size_t n = flops.size();
  counts.assign(n, 0);
  std::vector<std::vector<int>> needs(n);
  std::vector<uint8_t> alone(n);
  for (size_t u = 0; u < n; u++) {
    const Flop &f = flops[u];
    if (f.frozen || (f.enable >= 0 && f.enable != 1)) continue;
    std::vector<int> stack{f.d}, seen;
    alone[u] = 1;
    while (!stack.empty() && seen.size() < 2000 && alone[u]) {
      const int w = stack.back();
      stack.pop_back();
      if (w < 2 || w == stuck || std::find(seen.begin(), seen.end(), w) != seen.end()) continue;
      seen.push_back(w);
      if (flop_of[w] >= 0) needs[u].push_back(flop_of[w]);
      else if (driver[w] >= 0) stack.insert(stack.end(), gates[driver[w]].in, gates[driver[w]].in + gates[driver[w]].count);
      else alone[u] = 0;                              // a pin or a memory
    }
  }
  for (bool more = true; more;) {
    more = false;
    for (size_t u = 0; u < n; u++)
      for (int o : needs[u])
        if (alone[u] && !alone[o]) alone[u] = 0, more = true;
  }
  std::vector<std::pair<size_t, int>> bits;
  for (size_t u = 0; u < n; u++)
    if (alone[u] && needs[u].size() > 2) bits.push_back({needs[u].size(), int(u)});
  std::sort(bits.begin(), bits.end());
  for (size_t i = 0; i < bits.size(); i++)
    if (bits[i].first != i + 3) return;
  for (auto &b : bits) upper.push_back(b.second), counts[b.second] = 1;
}
static bool counter_counts() {
  std::mt19937_64 rng(3);
  const std::vector<int> all = upper;
  const uint64_t mask = (uint64_t(1) << all.size()) - 1;
  for (int round = 0; round < 200; round++) {
    uint64_t value = (round % 2 ? (uint64_t(1) << rng() % all.size()) - 1 : rng()) & mask, got = 0;
    for (size_t i = 0; i < all.size(); i++) set(flops[all[i]].q, value >> i & 1);
    settle();
    flag_all_that_wait();
    for (int i = 0; i < 4; i++) clock_edge();
    for (size_t i = 0; i < all.size(); i++) got |= uint64_t(net[flops[all[i]].q]) << i;
    if (got != ((value + 1) & mask)) return false;
  }
  return true;
}
static void power(uint32_t seed) {
  std::mt19937 rng(seed);
  for (auto &f : flops)
    if (f.q != stuck) net[f.q] = rng() & 1;
  for (auto &m : memories) {
    for (auto &w : m.words) w = rng();
    for (int q : m.out)
      if (q != stuck) net[q] = rng() & 1;
  }
  for (auto &l : level) l.clear();
  for (size_t g = 0; g < gates.size(); g++) { waiting[g] = 1; level[gates[g].level].push_back(g); }
  flop_list.clear(), memory_list.clear(), reset_list.clear();
  for (size_t f = 0; f < flops.size(); f++) { flop_waits[f] = 1; flop_list.push_back(f); reset_list.push_back(f); }
  for (size_t m = 0; m < memories.size(); m++) { memory_waits[m] = 1; memory_list.push_back(m); }
  settle();
}
static uint32_t outputs() {
  static const std::vector<int> uo = port["uo_out"], out = port["uio_out"], oe = port["uio_oe"];
  return number(uo, 0, 8) | number(out, 0, 8) << 8 | number(oe, 0, 8) << 16;
}

static bool load(const char *path) {
  std::ifstream file(path);
  std::string line, kind;
  int nets = 0;
  while (std::getline(file, line) && line != "end") {
    std::istringstream in(line);
    in >> kind;
    if (kind == "nets") in >> nets;
    else for (int n; in >> n;) port[kind].push_back(n);
  }
  std::vector<std::vector<int>> readers(nets);
  std::vector<int> driver(nets, -1);
  auto frozen = [&](std::istringstream &in) {  // the clock comes through these nets
    int count, n;
    bool f = false;
    in >> count;
    while (count-- && in >> n) f |= n == stuck;
    return f;
  };
  while (std::getline(file, line)) {
    std::istringstream in(line);
    in >> kind;
    if (kind == "gate") {
      Gate g{};
      in >> std::hex >> g.table >> std::dec >> g.out >> g.count;
      for (int k = 0; k < g.count; k++) in >> g.in[k], readers[g.in[k]].push_back(4 * gates.size());
      driver[g.out] = gates.size();
      gates.push_back(g);
    } else if (kind == "flop") {
      Flop f{};
      in >> f.q >> f.d >> f.enable >> f.reset >> f.low >> f.value >> f.wait;
      f.frozen = frozen(in);
      const int u = 4 * flops.size();
      readers[f.d].push_back(u + 1);
      if (f.enable >= 0) readers[f.enable].push_back(u + 1);
      if (f.reset >= 0) readers[f.reset].push_back(u + 1), readers[f.reset].push_back(u + 2);
      flops.push_back(f);
    } else {
      Memory m{};
      m.macro = kind == "macro";
      m.in.resize(m.macro ? 78 : 32), m.out.resize(m.macro ? 32 : 18), m.words.resize(1024);
      for (int &n : m.in) in >> n, readers[n].push_back(4 * memories.size() + 3);
      for (int &n : m.out) in >> n;
      m.frozen = frozen(in);
      memories.push_back(m);
    }
  }
  // Levels: a gate comes after everything that it reads
  int most = 0;
  std::vector<int> left(gates.size()), ready;
  for (size_t g = 0; g < gates.size(); g++) {
    for (int k = 0; k < gates[g].count; k++) left[g] += driver[gates[g].in[k]] >= 0;
    if (!left[g]) ready.push_back(g);
  }
  for (size_t i = 0; i < ready.size(); i++) {
    const Gate &g = gates[ready[i]];
    most = std::max(most, g.level);
    for (int u : readers[g.out])
      if (!(u & 3)) {
        gates[u / 4].level = std::max(gates[u / 4].level, g.level + 1);
        if (!--left[u / 4]) ready.push_back(u / 4);
      }
  }
  if (ready.size() != gates.size()) { std::cerr << "a loop of gates\n"; return false; }
  level.resize(most + 1);
  waiting.resize(gates.size()), flop_waits.resize(flops.size()), memory_waits.resize(memories.size());
  net.assign(nets, 0), salt.assign(nets, 0), is_out.assign(nets, 0);
  net[1] = 1;
  if (stuck >= 0) net[stuck] = stuck_value;
  user_at.push_back(0);
  for (auto &r : readers) {
    users.insert(users.end(), r.begin(), r.end());
    user_at.push_back(users.size());
  }
  for (const char *p : {"uo_out", "uio_out", "uio_oe"})
    for (int n : port[p]) is_out[n] = 1;
  flop_of.assign(nets, -1);
  for (size_t u = 0; u < flops.size(); u++) flop_of[flops[u].q] = u;
  find_counter(driver);
  std::mt19937_64 rng(1);
  for (int n = 0; n < nets; n++)
    if (flop_of[n] >= 0 && !counts[flop_of[n]]) salt[n] = rng();
  for (auto &m : memories)
    for (int n : m.out) salt[n] = rng();
  return !gates.empty() && !flops.empty();
}

int main(int argc, char **argv) {
  if (argc == 3) late = !strcmp(argv[2], "late");
  if (argc == 5) stuck = atoi(argv[3]), stuck_value = atoi(argv[4]);
  if (argc < 2 || !load(argv[1])) return 2;
  const std::vector<int> ui = port["ui_in"], uio = port["uio_in"], rst = port["rst_n"], ena = port["ena"];
  const bool exact = getenv("EXACT");
  for (int n : ena) set(n, 1);
  power(1);
  if (!upper.empty()) {                               // out of reset, or it stands still
    set(rst[0], 1);
    settle();
    for (int i = 0; i < 400; i++) clock_edge();        // the FPGA waits for 255 clocks
    if (exact || !counter_counts()) upper.clear();
    power(1);
  }
  uint32_t in[2], seen = outputs();
  while (read(0, in, 8) == 8) {
    uint32_t out[3] = {0, 0, 0};
    if (in[0] == 0) {
      power(in[1]);
      seen = outputs();
    } else {
      for (int i = 0; i < 8; i++) set(ui[i], in[1] >> i & 1), set(uio[i], in[1] >> (8 + i) & 1);
      set(rst[0], in[1] >> 16 & 1);
      settle();
      uint64_t mark = state;                          // compare with the state at this clock,
      uint32_t at = 0, window = 4, next = 0;          // then with a later one, twice as long
      while (out[0] < in[0]) {
        clock_edge();
        out[0]++;
        if (changed_out) {
          changed_out = false;
          if (outputs() != seen) { seen = outputs(); break; }
        }
        const uint32_t round = out[0] - at, left = in[0] - out[0];
        if (state == mark && round % 4 == 0 && out[0] >= next && left / round > 2) {
          if (skip(round, left / round)) {
            out[0] += left / round * round, out[2] += left / round * round;
            at = out[0], window = 4;
          } else next = out[0] + std::min(out[0], 2000u);
        }
        if (out[0] - at >= window) at = out[0], mark = state, window = std::min(2 * window, 65536u);
      }
    }
    out[1] = seen;
    if (write(1, out, 12) != 12) return 1;
  }
}
