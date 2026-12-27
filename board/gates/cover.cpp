// Which broken gates does a test see? 511 broken chips and a good one run side by side, one
// bit of a 512-bit word for each.
//
//     cover CIRCUIT FAULTS TEST... > seen       (every TEST begins with a chip without power)
//
// CIRCUIT is a file of compile.py. FAULTS has lines "net value": the output of a gate or
// flip-flop, or a buffer of the clock tree, that stays at this value. TEST has records of three
// 32-bit words: clocks, ui_in | uio << 8 | rst_n << 16, and which of uo_out | uio << 8 are looked
// at after these clocks. uio is what the outside puts on pads that the chip does not drive.
// Every fault that one test finds is left out of the next. Lines out:
//     seen TEST FAULT       both counted from 0
//     good TEST word word...  what the good chip answered wherever something is looked at
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iostream>
#include <map>
#include <mutex>
#include <random>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

typedef uint64_t V __attribute__((vector_size(64)));
constexpr int LANES = 512;
static inline V all(int v) { return V{} - (uint64_t)(v & 1); }
static inline bool any(V v) { uint64_t r = 0; for (int i = 0; i < 8; i++) r |= v[i]; return r; }
static inline int bit(const V &v, int lane) { return v[lane >> 6] >> (lane & 63) & 1; }

enum { AND, NAND, OR, NOR, XOR, XNOR, ANDN, ORN, NOT, MUX, CODES };  // ANDN a & ~b, ORN a | ~b, MUX c ? a : b
struct Op { int a, b, c, out; };
struct Run { int code, first, count, out; };
struct Flop { int q, d, enable, reset, low, value; std::vector<int> path; };
struct Memory { bool macro; std::vector<int> in, out, path; };
struct Fault { int net, value; };
struct Record { uint32_t clocks, in, look; };

struct Circuit {
  std::vector<Op> ops;
  std::vector<Run> runs;
  std::vector<int> run_level;                         // of each run
  std::vector<Flop> flops;
  std::vector<Memory> memories;
  std::map<std::string, std::vector<int>> port;
  std::vector<int> level;                             // of each value, 0 for flip-flops and pins
  int values = 0, levels = 0;

  // A truth table as operations with two inputs. Inputs are given as values.
  struct Build { int code, a, b, c, out; };
  std::vector<Build> built;
  std::map<std::vector<int>, int> known;
  int fresh() { level.push_back(0); return values++; }
  int add(int code, int a, int b, int c, int out) {
    if (out < 0) {
      auto k = known.find({code, a, b, c});
      if (k != known.end()) return k->second;
      out = fresh();
      known[{code, a, b, c}] = out;
    }
    built.push_back({code, a, b, c, out});
    return out;
  }
  static uint64_t full(int n) { return n == 6 ? ~0ull : (1ull << (1 << n)) - 1; }
  static uint64_t half(uint64_t t, int n, int k, int v) {  // the table without input k, which is v
    uint64_t r = 0;
    for (int i = 0; i < 1 << (n - 1); i++) {
      const int j = (i >> k << (k + 1)) | (v << k) | (i & ((1 << k) - 1));
      r |= (t >> j & 1) << i;
    }
    return r;
  }
  int cost(uint64_t t, int n) {
    if (t == 0 || t == full(n)) return 0;
    for (int k = 0; k < n; k++)
      if (half(t, n, k, 0) == half(t, n, k, 1)) return cost(half(t, n, k, 0), n - 1);
    if (n <= 2) return 1;
    int best = 99;
    for (int k = 0; k < n; k++) {
      const uint64_t lo = half(t, n, k, 0), hi = half(t, n, k, 1), f = full(n - 1);
      int c = 1;
      if (lo == 0 || lo == f) c += cost(hi, n - 1);
      else if (hi == 0 || hi == f || lo == (hi ^ f)) c += cost(lo, n - 1);
      else c += cost(lo, n - 1) + cost(hi, n - 1);
      best = std::min(best, c);
    }
    return best;
  }
  int make(uint64_t t, std::vector<int> in, int out) {
    int n = in.size();
    if (t == 0 || t == full(n)) {
      const int v = t != 0;
      return out < 0 ? v : add(v ? ORN : ANDN, 0, 0, 0, out);
    }
    for (int k = 0; k < n; k++)
      if (half(t, n, k, 0) == half(t, n, k, 1)) {
        t = half(t, n, k, 0);
        in.erase(in.begin() + k);
        return make(t, in, out);
      }
    if (n == 1) return t == 1 ? add(NOT, in[0], 0, 0, out) : out < 0 ? in[0] : add(AND, in[0], in[0], 0, out);
    if (n == 2) {
      const int a = in[0], b = in[1];
      switch (t) {
        case 8: return add(AND, a, b, 0, out);
        case 7: return add(NAND, a, b, 0, out);
        case 14: return add(OR, a, b, 0, out);
        case 1: return add(NOR, a, b, 0, out);
        case 6: return add(XOR, a, b, 0, out);
        case 9: return add(XNOR, a, b, 0, out);
        case 2: return add(ANDN, a, b, 0, out);
        case 4: return add(ANDN, b, a, 0, out);
        case 11: return add(ORN, a, b, 0, out);
        case 13: return add(ORN, b, a, 0, out);
      }
    }
    int best = 99, at = 0;
    for (int k = 0; k < n; k++) {
      const uint64_t lo = half(t, n, k, 0), hi = half(t, n, k, 1), f = full(n - 1);
      int c = lo == 0 || lo == f ? cost(hi, n - 1) : hi == 0 || hi == f || lo == (hi ^ f) ? cost(lo, n - 1)
        : cost(lo, n - 1) + cost(hi, n - 1);
      if (c < best) best = c, at = k;
    }
    const uint64_t lo = half(t, n, at, 0), hi = half(t, n, at, 1), f = full(n - 1);
    const int x = in[at];
    in.erase(in.begin() + at);
    if (lo == 0) return add(AND, make(hi, in, -1), x, 0, out);
    if (hi == 0) return add(ANDN, make(lo, in, -1), x, 0, out);
    if (lo == f) return add(ORN, make(hi, in, -1), x, 0, out);
    if (hi == f) return add(OR, make(lo, in, -1), x, 0, out);
    if (lo == (hi ^ f)) return add(XOR, make(lo, in, -1), x, 0, out);
    const int high = make(hi, in, -1), low = make(lo, in, -1);
    return add(MUX, high, low, x, out);
  }

  // Values that nobody needs any more give their place to later ones, so that all fit in the cache
  std::vector<int> slot;                              // of each value
  int slots = 0;
  void place() {
    const int end = ops.size();
    std::vector<int> last(values, -1), of_level(levels + 2, end);
    for (int r = runs.size(); r--;) of_level[run_level[r]] = runs[r].first;
    std::vector<char> made(values);
    for (int i = 0; i < end; i++) made[ops[i].out] = 1, last[ops[i].out] = of_level[level[ops[i].out] + 1];
    for (int i = 0; i < end; i++) for (int x : {ops[i].a, ops[i].b, ops[i].c}) last[x] = std::max(last[x], i);
    auto keep = [&](int x) { if (x >= 0) last[x] = end + 1; };
    for (auto &f : flops) keep(f.d), keep(f.enable), keep(f.reset);
    for (auto &m : memories) for (int x : m.in) keep(x);
    for (auto &q : port) for (int x : q.second) keep(x);
    slot.assign(values, 0);
    for (int x = 0; x < values; x++) if (!made[x]) slot[x] = slots++;
    std::vector<int> free;
    std::vector<std::vector<int>> leaves(end + 2);
    for (int i = 0; i < end; i++) {
      Op &o = ops[i];
      if (i) for (int x : leaves[i - 1]) free.push_back(slot[x]);
      if (free.empty()) slot[o.out] = slots++;
      else slot[o.out] = free.back(), free.pop_back();
      leaves[last[o.out]].push_back(o.out);
      o = {slot[o.a], slot[o.b], slot[o.c], slot[o.out]};
    }
    auto move = [&](int &x) { if (x >= 0) x = slot[x]; };
    for (auto &f : flops) move(f.d), move(f.enable), move(f.reset), move(f.q);
    for (auto &m : memories) { for (int &x : m.in) move(x); for (int &x : m.out) move(x); }
    for (auto &q : port) for (int &x : q.second) move(x);
  }

  bool load(const char *path) {
    std::ifstream file(path);
    std::string line, kind;
    int nets = 0;
    while (std::getline(file, line) && line != "end") {
      std::istringstream in(line);
      in >> kind;
      if (kind == "nets") in >> nets;
      else for (int n; in >> n;) port[kind].push_back(n);
    }
    values = nets;
    level.assign(nets, 0);
    auto rest = [](std::istringstream &in) {
      int count;
      in >> count;
      std::vector<int> p(count);
      for (int &n : p) in >> n;
      return p;
    };
    while (std::getline(file, line)) {
      std::istringstream in(line);
      in >> kind;
      if (kind == "gate") {
        uint64_t t;
        int out, n;
        in >> std::hex >> t >> std::dec >> out >> n;
        std::vector<int> ins(n);
        for (int &x : ins) in >> x;
        for (int k = n; k--;)                         // constants
          if (ins[k] < 2) t = half(t, ins.size(), k, ins[k]), ins.erase(ins.begin() + k);
        make(t, ins, out);
      } else if (kind == "flop") {
        Flop f{};
        int wait;
        in >> f.q >> f.d >> f.enable >> f.reset >> f.low >> f.value >> wait;
        f.path = rest(in);
        flops.push_back(f);
      } else {
        Memory m{};
        m.macro = kind == "macro";
        m.in.resize(m.macro ? 78 : 32), m.out.resize(m.macro ? 32 : 18);
        for (int &n : m.in) in >> n;
        for (int &n : m.out) in >> n;
        m.path = rest(in);
        memories.push_back(m);
      }
    }
    // Levels, then runs of the same operation
    std::vector<int> driver(values, -1), left(built.size()), ready, at(built.size());
    std::vector<std::vector<int>> readers(values);
    for (size_t i = 0; i < built.size(); i++) driver[built[i].out] = i;
    for (size_t i = 0; i < built.size(); i++)
      for (int x : {built[i].a, built[i].b, built[i].code == MUX ? built[i].c : 0})
        if (driver[x] >= 0) left[i]++, readers[x].push_back(i);
    for (size_t i = 0; i < built.size(); i++) if (!left[i]) ready.push_back(i), at[i] = 1;
    for (size_t k = 0; k < ready.size(); k++) {
      const int i = ready[k];
      level[built[i].out] = at[i];
      levels = std::max(levels, at[i]);
      for (int r : readers[built[i].out]) {
        at[r] = std::max(at[r], at[i] + 1);
        if (!--left[r]) ready.push_back(r);
      }
    }
    if (ready.size() != built.size()) { std::cerr << "a loop of gates\n"; return false; }
    std::sort(ready.begin(), ready.end(), [&](int x, int y) {
      return at[x] != at[y] ? at[x] < at[y] : built[x].code != built[y].code ? built[x].code < built[y].code : x < y; });
    for (int i : ready) {
      const Build &b = built[i];
      if (runs.empty() || runs.back().code != b.code || run_level.back() != at[i])
        runs.push_back({b.code, int(ops.size()), 0, 0}), run_level.push_back(at[i]);
      ops.push_back({b.a, b.b, b.c, b.out});
      runs.back().count++;
    }
    place();
    return !ops.empty() && !flops.empty();
  }
};

static Circuit chip;

struct Bench {
  std::vector<V> v, next;
  std::vector<V> words;                               // of the memories, 1024 * bits each
  std::vector<V> frozen, memory_frozen;               // broken chips whose clock does not come
  std::vector<std::vector<std::pair<int, std::pair<V, V>>>> broken;  // of a level: value, (stays 0, stays 1)

  void prepare(const std::vector<Fault> &faults, uint32_t seed) {
    v.assign(chip.slots, V{});
    v[chip.slot[1]] = all(1);
    std::mt19937 rng(seed);
    broken.assign(chip.levels + 1, {});
    std::map<int, std::pair<V, V>> masks;
    for (size_t i = 0; i < faults.size(); i++) {
      auto &m = masks.try_emplace(faults[i].net, V{}, V{}).first->second;
      (faults[i].value ? m.second : m.first)[(i + 1) >> 6] |= 1ull << ((i + 1) & 63);
    }
    auto stops = [&](const std::vector<int> &path) {
      V s{};
      for (int n : path) { auto m = masks.find(n); if (m != masks.end()) s |= m->second.first | m->second.second; }
      return s;
    };
    frozen.clear(), memory_frozen.clear();
    for (auto &f : chip.flops) frozen.push_back(stops(f.path)), v[f.q] = all(rng());
    for (auto &m : chip.memories) memory_frozen.push_back(stops(m.path));
    for (auto &m : chip.memories) for (int n : m.out) v[n] = all(rng());
    words.assign(chip.memories.size() * 1024 * 32, V{});
    for (auto &w : words) w = all(rng());
    for (auto &m : masks) broken[chip.level[m.first]].push_back({chip.slot[m.first], m.second});
    next.resize(chip.flops.size());
    patch(0);
  }
  void patch(int l) { for (auto &b : broken[l]) v[b.first] = (v[b.first] & ~b.second.first) | b.second.second; }
  void settle() {
    size_t r = 0;
    V *const x = v.data();
    for (int l = 1; l <= chip.levels; l++) {
      for (; r < chip.runs.size() && chip.run_level[r] == l; r++) {
        const Op *o = &chip.ops[chip.runs[r].first], *const end = o + chip.runs[r].count;
        switch (chip.runs[r].code) {
          case AND: for (; o < end; o++) x[o->out] = x[o->a] & x[o->b]; break;
          case NAND: for (; o < end; o++) x[o->out] = ~(x[o->a] & x[o->b]); break;
          case OR: for (; o < end; o++) x[o->out] = x[o->a] | x[o->b]; break;
          case NOR: for (; o < end; o++) x[o->out] = ~(x[o->a] | x[o->b]); break;
          case XOR: for (; o < end; o++) x[o->out] = x[o->a] ^ x[o->b]; break;
          case XNOR: for (; o < end; o++) x[o->out] = ~(x[o->a] ^ x[o->b]); break;
          case ANDN: for (; o < end; o++) x[o->out] = x[o->a] & ~x[o->b]; break;
          case ORN: for (; o < end; o++) x[o->out] = x[o->a] | ~x[o->b]; break;
          case NOT: for (; o < end; o++) x[o->out] = ~x[o->a]; break;
          case MUX: for (; o < end; o++) x[o->out] = (x[o->a] & x[o->c]) | (x[o->b] & ~x[o->c]); break;
        }
      }
      patch(l);
    }
  }
  // Every group of chips that asks the memory for the same thing at once
  std::vector<std::pair<int, V>> reads;
  void memory(size_t k) {
    const Memory &m = chip.memories[k];
    const int bits = m.macro ? 32 : 18, address = m.macro ? 3 : 4;
    V *const mem = &words[k * 1024 * 32];
    V left = ~memory_frozen[k] & v[m.in[0]];
    if (m.macro) left &= ~v[m.in[77]];
    V go[32] = {};
    V reading{};
    while (any(left)) {
      int lane = 0;
      while (!left[lane >> 6]) lane += 64;
      lane += __builtin_ctzll(left[lane >> 6]);
      V same = left;
      int a = 0;
      for (int i = 0; i < 10; i++) {
        const int b = bit(v[m.in[address + i]], lane);
        a |= b << i;
        same &= b ? v[m.in[address + i]] : ~v[m.in[address + i]];
      }
      left &= ~same;
      V *const w = mem + a * 32;
      const V write = same & v[m.in[1]];
      const V read = m.macro ? same & v[m.in[2]] : same & ~v[m.in[1]];
      if (any(write))
        for (int i = 0; i < bits; i++) {
          const V mask = write & (m.macro ? v[m.in[45 + i]] : v[m.in[2 + (i > 8)]]);
          w[i] = (w[i] & ~mask) | (v[m.in[(m.macro ? 13 : 14) + i]] & mask);
        }
      for (int i = 0; i < bits; i++) go[i] |= w[i] & read;
      reading |= read;
    }
    for (int i = 0; i < bits; i++) reads.push_back({m.out[i], (v[m.out[i]] & ~reading) | go[i]});
  }
  void clock() {
    for (size_t i = 0; i < chip.flops.size(); i++) {
      const Flop &f = chip.flops[i];
      V d = v[f.d];
      if (f.enable >= 0) d = (d & v[f.enable]) | (v[f.q] & ~v[f.enable]);
      if (f.reset >= 0) {
        const V r = f.low ? ~v[f.reset] : v[f.reset];
        d = f.value ? d | r : d & ~r;
      }
      next[i] = (d & ~frozen[i]) | (v[f.q] & frozen[i]);
    }
    reads.clear();
    for (size_t k = 0; k < chip.memories.size(); k++) memory(k);
    for (size_t i = 0; i < chip.flops.size(); i++) v[chip.flops[i].q] = next[i];
    for (auto &r : reads) v[r.first] = r.second;
    patch(0);
  }
  // The broken chips that show themselves, and the answers of the good one
  V run(const std::vector<Record> &test, V alive, std::vector<uint32_t> *good) {
    const std::vector<int> &ui = chip.port["ui_in"], &uio = chip.port["uio_in"], &uo = chip.port["uo_out"],
      &out = chip.port["uio_out"], &oe = chip.port["uio_oe"];
    V seen{};
    for (int n : chip.port["ena"]) v[n] = all(1);
    for (const Record &r : test) {
      for (int i = 0; i < 8; i++) v[ui[i]] = all(r.in >> i);
      v[chip.port["rst_n"][0]] = all(r.in >> 16);
      auto pads = [&] {
        V moved{};
        for (int i = 0; i < 8; i++) {
          const V now = (v[out[i]] & v[oe[i]]) | (all(r.in >> (8 + i)) & ~v[oe[i]]);
          moved |= now ^ v[uio[i]];
          v[uio[i]] = now;
        }
        return any(moved);
      };
      settle();
      if (pads()) settle();
      for (uint32_t c = 0; c < r.clocks; c++) {
        clock();
        settle();
        if (pads()) settle();
      }
      uint32_t word = 0;
      for (int i = 0; i < 16; i++)
        if (r.look >> i & 1) {
          const V &x = v[i < 8 ? uo[i] : uio[i - 8]];
          const int g = x[0] & 1;
          word |= g << i;
          seen |= x ^ all(g);
        }
      if (r.look && good) good->push_back(word);
      if (!good && !any(alive & ~seen)) break;
    }
    return seen & alive;
  }
};

int main(int argc, char **argv) {
  if (argc < 4 || !chip.load(argv[1])) return 2;
  std::vector<Fault> faults;
  std::ifstream list(argv[2]);
  for (Fault f; list >> f.net >> f.value;) faults.push_back(f);
  std::vector<int> left(faults.size());
  for (size_t i = 0; i < left.size(); i++) left[i] = i;
  std::cerr << chip.ops.size() << " operations in " << chip.levels << " levels, " << chip.slots << " places, " << chip.flops.size() << " flip-flops, "
            << faults.size() << " faults\n";
  const int threads = std::max(1u, std::thread::hardware_concurrency());
  const size_t each = LANES - 1;
  for (int t = 3; t < argc;) {
    // With few faults left there is room for more than one test at a time.
    const size_t batches = std::max<size_t>(1, (left.size() + each - 1) / each);
    const int together = std::min<size_t>(argc - t, std::max<size_t>(1, threads / batches));
    std::vector<std::vector<Record>> tests(together);
    for (int k = 0; k < together; k++) {
      std::ifstream file(argv[t + k], std::ios::binary);
      for (Record r; file.read(reinterpret_cast<char *>(&r), sizeof r);) tests[k].push_back(r);
    }
    std::atomic<size_t> turn{0};
    std::mutex talk;
    std::vector<int> found(faults.size(), together);    // the first test that saw it
    std::vector<std::thread> pool;
    for (int k = 0; k < threads; k++)
      pool.emplace_back([&] {
        Bench bench;
        for (size_t job; (job = turn++) < batches * together;) {
          const size_t b = job / together;
          const int which = job % together;
          std::vector<Fault> mine;
          V alive{};
          for (size_t i = b * each; i < std::min(left.size(), (b + 1) * each); i++) {
            mine.push_back(faults[left[i]]);
            alive[mine.size() >> 6] |= 1ull << (mine.size() & 63);
          }
          bench.prepare(mine, 1);
          std::vector<uint32_t> good;
          const V seen = bench.run(tests[which], alive, b ? nullptr : &good);
          std::lock_guard<std::mutex> lock(talk);
          for (size_t i = 0; i < mine.size(); i++)
            if (bit(seen, i + 1)) found[left[b * each + i]] = std::min(found[left[b * each + i]], which);
          if (!b) {
            printf("good %d", t - 3 + which);
            for (uint32_t w : good) printf(" %x", w);
            printf("\n");
          }
        }
      });
    for (auto &p : pool) p.join();
    std::vector<int> rest;
    for (int i : left)
      if (found[i] == together) rest.push_back(i);
      else printf("seen %d %d\n", t - 3 + found[i], i);
    left = rest;
    fflush(stdout);
    t += together;
  }
}
