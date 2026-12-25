// The sending engine of uart_break, its ring, and everything around it: every state,
// tick by tick. ring.py prepares the input and has the statements in words.
//
// The words of the program run as they are. Free choices: when the sender starts a
// byte and when the receiving engine counts it, whether the receiver is ready, how long
// the code in the breakpoint slots takes and what it says, when the host lets go.
//
// Two of the choices are made late, which loses nothing. The engine only sees that a byte
// has come when it loads `head`, so only then the search decides whether one came since
// the last load. And the sender starts each byte as early as it may. A slower sender is
// one whose byte takes longer to arrive, and that may take any time.
//
// How fast bytes come is left open but for one thing: at most one between two loads of
// `head`. The search measures how far apart these are (`apart`), and ring.py compares
// that with the shortest time between two bytes.
//
// The places of the ring are counted from `tail`: after each store to `tail`, both
// pointers move back by it. ring.py checks that the program cannot tell.
#include <algorithm>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include "../breakpoints/engine.hpp"
#include "../breakpoints/seen.hpp"

enum { FREE = 255, TICKS = 32, FRAME = 320, ROOM = 43 };
enum Most { M_WAITING, M_AFTER_READY, M_AFTER_COMPARE, M_NO_START, M_NO_GO, M_APART, M_KINDS };

struct State {
  Engine e;
  uint16_t since;                     // ticks since the start bit of the chip's last byte
  uint16_t idle;                      // ticks in which nothing kept the chip from sending, but it did not
  uint8_t on_wire;                    // the sender's byte is not in the ring yet
  uint8_t credit;                     // bytes that it may still start, or FREE
  uint8_t risen;                      // "stop" came on the line after the last load of `head`
  uint8_t apart;                      // ticks since that load
  uint8_t bits;                       // of the byte on the way out: 0 to 8, 9 with its stop bit
  uint8_t loaded;                     // OSR has the whole byte at `tail`
  uint8_t owed;                       // the byte has started, `tail` still points at it
  uint8_t held, stopped;              // the host has the line; this byte had its stop
  uint8_t in_slots;                   // ticks in the code of the slots
  uint8_t compared;                   // ticks since the last look at the breakpoints began
  uint8_t ready;                      // ticks since the receiver was seen ready, FREE: it was not
  uint8_t high;                       // ticks with room in the ring and "stop" on the line
  uint8_t turn;                       // only in `follow`: how far the pointers have moved back
};

struct System {
  Program p;
  int head = 0, tail = 0, hold = 0, slot0 = 0, ready = 0, hit = 0;    // addresses
  int after_stop = 16;                // bytes that the sender may start after "stop"
  bool keep_turn = false;
  mutable uint32_t most[M_KINDS] = {};
  mutable std::string *log = nullptr;

  void note(Most kind, uint32_t value) const { most[kind] = std::max(most[kind], value); }
  uint32_t &at(Engine &e, int address) const { return e.mem[p.slot_of[address]].v; }

  // The line to the receiver. A pull-up holds it high until the chip drives it.
  static uint8_t line(const Engine &e) { return e.oe & 1 ? e.out & 1 : 1; }

  const char *step(State &s, Choices &ch) const {
    Engine &e = s.e;
    // The host.
    if (s.held && ch.act()) {
      at(e, hold) = 0, s.held = 0;
      if (log) *log += " go";
    }
    // The sender and the receiving engine.
    int pc = e.pc;
    bool issue = !e.delay && !e.stalled;
    uint32_t w = p.words[pc];
    int op = w >> 27;
    if (++s.apart == FREE) return "the engine does not look at `head` for too long";
    if (issue && op == 13 && int(w & 1023) == head && !(w >> 13 & 3)) {
      note(M_APART, s.apart);
      if (s.on_wire && ch.act()) {
        uint32_t &h = at(e, head);
        h = (h + 1) & 63;
        if (log) *log += " in";
        // The next one may have started right after the last load. That was before "stop",
        // if "stop" came since.
        if (s.credit != FREE && !s.risen) {
          if (s.credit) s.credit--;
          else s.on_wire = 0;
        }
      }
      s.risen = s.apart = 0;
    }
    if (!s.on_wire && s.credit) {
      s.on_wire = 1;
      if (s.credit != FREE) s.credit--;
    }
    uint32_t waiting = (at(e, head) - at(e, tail)) & 63;
    // The byte may be in the ring already, also if the engine has not looked yet.
    if (waiting + s.on_wire > 63) return "the ring overflows";
    note(M_WAITING, waiting + s.on_wire);
    // The engine.
    uint8_t was = e.out, line_was = line(e);
    bool issue_or_stall = !e.delay;
    uint8_t in = 0;
    e.place = 0;
    if (op == 4 || op == 7 || op == 8) return "an instruction that may read the pins is not modeled here";
    if (issue && op == 1 && (w >> 13 & 31) == 6) {
      in = uint8_t(ch.pick(2));
      s.ready = in ? FREE : 0;
    }
    if (s.compared < FREE) s.compared++;
    if (s.since < FRAME) s.since++;
    if (pc == slot0 && issue) {
      if (!s.in_slots) {
        if (!waiting || s.owed) return "the breakpoints look at a byte that is not there";
        s.compared = 0;
      }
      s.in_slots++;
      // Four slots of four instructions, each a tick, jumps only forward: 4 to 16 ticks
      // without a stop, 1 to 16 with one.
      int way = s.in_slots == 16 ? 1 + ch.pick(2) : s.in_slots < 4 ? 2 * ch.pick(2) : ch.pick(3);
      if (way) {
        e.pc = uint16_t(way == 1 ? ready : hit), s.in_slots = 0;
        e.x = e.y = unknown(0xFFFF), e.z = e.c = 2;
      }
    } else {
      Machine(p).slot(e, in, 0, ch);
      bool done = issue_or_stall && !e.stalled;
      if (e.place) {
        if (e.place - 1 != int(at(e, tail))) return "the engine reads another place than the one at `tail`";
        if (!waiting) return "the engine reads a place before the byte is in it";
        if (s.owed) return "the engine reads the byte again after its start bit";
      }
      if (done && op == 13 && (w >> 15 & 7) == 3) s.loaded = 1;
      if (done && op == 14 && int(w & 1023) == tail) {
        if (!s.owed) return "`tail` moves on without a byte";
        if (at(e, tail) != 1) return "`tail` does not move on by one";
        s.owed = 0;
        if (!e.x.u || !e.y.u) return "a register still has the old `tail`";
        if (keep_turn) s.turn = (s.turn + 1) & 63;
        at(e, head) = (at(e, head) - 1) & 63, at(e, tail) = 0;
      }
      if (e.irq) {
        e.irq = 0;
        if (s.stopped) return "a byte stops twice";
        if (!waiting || s.owed) return "a stop without a byte";
        s.held = s.stopped = 1, s.compared = FREE, s.loaded = 0;    // the host may change the byte
        if (log) *log += " stop";
      }
      // The line to the receiver.
      bool writes = done && ((op == 6 && !(w >> 15 & 7)) || (op == 5 && !(w >> 16 & 3) && (w >> 8 & 1)));
      if (writes && op == 6) {
        if (s.bits > 7 || s.since != TICKS * (s.bits + 1)) return "a bit does not come 32 ticks after the one before";
        s.bits++;
      } else if (writes && !(w & 1)) {
        if (s.bits != 9 || s.since < FRAME) return "a start bit before the end of the stop bit";
        if ((e.oe & 3) != 3) return "a byte starts though the chip does not drive its pins";
        if (!s.loaded) return "a start bit without the byte at `tail`";
        if (s.held) return "a byte starts while the host holds the line";
        if (s.ready == FREE) return "a byte starts though the receiver is not ready";
        note(M_AFTER_READY, s.ready);
        if (!s.stopped && s.compared == FREE) return "a byte leaves long after the last look at the breakpoints";
        if (!s.stopped) note(M_AFTER_COMPARE, s.compared);
        s.since = 0, s.bits = 0, s.loaded = 0, s.owed = 1, s.stopped = 0, s.ready = FREE, s.compared = FREE;
        if (log) *log += " out";
      } else if (writes) {
        if (s.bits < 8 || (s.bits == 8 && s.since != TICKS * 9)) return "the stop bit does not come after 8 bits";
        s.bits = 9;
      } else if (line_was != line(e)) return "the line changes in the middle of a bit";
      if (s.bits == 9 && !line(e)) return "the line does not rest high";
    }
    if (s.ready < FREE - 1) s.ready++;
    // The flow control to the sender.
    if (~was & e.out & 2) {
      s.credit = uint8_t(after_stop), s.risen = 1;
      if (log) *log += " [stop";
    }
    if (was & ~e.out & 2) {
      s.credit = FREE, s.risen = 0;
      if (log) *log += " go]";
    }
    waiting = (at(e, head) - at(e, tail)) & 63;
    s.high = uint8_t(e.out & 2 && waiting <= ROOM ? std::min(s.high + 1, 254) : 0);
    note(M_NO_GO, s.high);
    if (s.high > 3 * TICKS) return "\"go\" does not come though there is room";
    // Is there a reason not to send? The receiver counts as one until it is asked again.
    bool reason = !waiting || s.held || s.since < FRAME || (issue && in);
    s.idle = uint16_t(reason ? 0 : s.idle + 1);
    note(M_NO_START, s.idle);
    if (s.idle > 1000) return "a byte waits and nothing happens";
    return nullptr;
  }
};

// Is there a way through the search for a run of the golden model? A line for each
// tick: receiver ready, pc, delay, stalled, pins, head, tail. The two agree on `head` when
// the engine loads it.
static int follow(const System &sys, State first, const char *file, long skip) {
  std::ifstream in(file);
  std::string line;
  std::vector<State> now = {first};
  long n = 0;
  size_t widest = 0;
  while (std::getline(in, line)) {
    std::istringstream f(line);
    int ready, pc, delay, stalled, pins, head, tail;
    f >> ready >> pc >> delay >> stalled >> pins >> head >> tail;
    std::vector<State> later;
    std::set<std::pair<uint64_t, uint64_t>> seen;
    const char *why = "no way on";
    for (const State &from : now) {
      Choices ch;
      do {
        State s = from;
        std::string log;
        sys.log = &log;
        bool asked = !s.e.delay && !s.e.stalled && (sys.p.words[s.e.pc] >> 13) == (1u << 14 | 6);
        bool looks = !s.e.delay && !s.e.stalled && sys.p.words[s.e.pc] >> 27 == 13 && int(sys.p.words[s.e.pc] & 1023) == sys.head;
        if (const char *bad = sys.step(s, ch)) { why = bad; continue; }
        int turn = s.turn;
        bool in_slots = s.e.pc == sys.slot0;
        if (in_slots ? pc < sys.slot0 || pc >= sys.ready : s.e.pc != pc || s.e.delay != delay || s.e.stalled != stalled) continue;
        if ((s.e.out & 3) != pins || (looks && int((sys.at(s.e, sys.head) + turn) & 63) != head)
            || int((sys.at(s.e, sys.tail) + turn) & 63) != tail) continue;
        if (asked && (s.ready == FREE) != !!ready) continue;
        Print p = print_of(s);
        if (seen.insert({p.a, p.b}).second) later.push_back(s);
      } while (ch.next());
    }
    if (later.empty()) { printf("why tick %ld: %s\n", n + skip, why); return 0; }
    now.swap(later), widest = std::max(widest, now.size()), n++;
  }
  printf("followed %ld\nwidest %zu\n", n, widest);
  return 0;
}

int main(int argc, char **argv) {
  System sys;
  std::map<std::string, long> opt = {{"states", 200000000}, {"after_stop", 16}};
  std::string trace;
  std::ifstream file(argv[1]);
  std::string line;
  std::map<std::string, int *> names = {{"head", &sys.head}, {"tail", &sys.tail}, {"hold", &sys.hold},
    {"slot0", &sys.slot0}, {"ready", &sys.ready}, {"hit", &sys.hit}, {"ring", &sys.p.ring_at}, {"entry", &sys.p.entry}};
  while (std::getline(file, line)) {
    std::istringstream in(line);
    std::string what;
    long a = 0, b = 0;
    in >> what >> std::hex >> a >> b;
    if (what == "word") sys.p.words[a] = uint32_t(b);
    else if (what == "data") sys.p.keep[sys.p.slots] = uint32_t(b), sys.p.slot_of[a] = int8_t(sys.p.slots++);
    else if (what == "dead") sys.p.dead[a] = uint32_t(b);
    else *names.at(what) = int(a);
  }
  for (int i = 2; i < argc; i++) {
    std::string arg = argv[i];
    size_t eq = arg.find('=');
    if (arg.substr(0, eq) == "follow") trace = arg.substr(eq + 1);
    else opt.at(arg.substr(0, eq)) = std::stol(arg.substr(eq + 1));
  }
  sys.p.cfg.out_base = 0, sys.p.cfg.in_base = 0, sys.p.cfg.out_right = true;
  sys.after_stop = int(opt["after_stop"]), sys.keep_turn = !trace.empty();

  State first;
  memset(&first, 0, sizeof first);
  Machine(sys.p).start(first.e);
  first.since = FRAME, first.credit = FREE, first.bits = 9;
  first.ready = first.compared = FREE;
  if (!trace.empty()) return follow(sys, first, trace.c_str(), 0);

  Seen seen(1 << 20);
  std::vector<uint32_t> parent = {0}, now_at = {0}, later_at;
  std::vector<State> now = {first}, later;
  std::vector<bool> ran(1024);
  seen.add(print_of(first), 0), ran[size_t(first.e.pc)] = true;
  uint64_t steps = 0;
  const char *bad = nullptr;
  uint32_t bad_at = 0;
  std::vector<uint8_t> bad_choice;
  const long limit = opt["states"];
  while (!now.empty() && !bad && long(parent.size()) < limit) {
    later.clear(), later_at.clear();
    for (size_t i = 0; i < now.size() && !bad; i++) {
      Choices ch;
      do {
        State s = now[i];
        try { bad = sys.step(s, ch); }
        catch (const std::exception &x) { static std::string text; text = x.what(); bad = text.c_str(); }
        steps++;
        if (bad) { bad_at = now_at[i], bad_choice = ch.taken; break; }
        ran[s.e.pc] = true;
        uint32_t fresh = uint32_t(parent.size()), at = seen.add(print_of(s), fresh);
        if (at == fresh) parent.push_back(now_at[i]), later.push_back(s), later_at.push_back(at);
      } while (ch.next());
    }
    now.swap(later), now_at.swap(later_at);
  }
  printf("result %s\nstates %zu\nsteps %llu\n", bad ? "broken" : now.empty() ? "proved" : "open", parent.size(), (unsigned long long)steps);
  printf("waiting %u\nafter_ready %u\nafter_compare %u\nno_start %u\nno_go %u\napart %u\n", sys.most[0], sys.most[1], sys.most[2], sys.most[3], sys.most[4], sys.most[5]);
  printf("ran");
  for (int i = 0; i < 1024; i++) if (ran[i]) printf(" %x", i);
  printf("\n");
  if (!bad) return 0;
  printf("why %s\n", bad);
  std::vector<uint32_t> way;
  for (uint32_t i = bad_at; i; i = parent[i]) way.push_back(i);
  std::reverse(way.begin(), way.end());
  State s = first;
  std::string log;
  sys.log = &log;
  long tick = 0;
  printf("trace");
  for (uint32_t want : way) {
    Choices ch;
    State t;
    do {
      t = s, log.clear();
      sys.step(t, ch);
      if (seen.add(print_of(t), ~0u) == want) break;
    } while (ch.next());
    if (!log.empty()) printf(" %ld:%s", tick, log.c_str() + 1);
    s = t, tick++;
  }
  printf(" %ld:!\n", tick);
  return 0;
}
