// The sending engine of uart_break, its ring, and everything around it: every state,
// tick by tick. ring.py prepares the input and has the statements in words.
//
// The words of the program run as they are. Free choices: when the sender starts a
// byte and when the receiving engine counts it, whether the receiver is ready, how long
// the code in the breakpoint slots takes and what it says, when the host lets go.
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
enum Most { M_WAITING, M_AFTER_READY, M_AFTER_COMPARE, M_NO_START, M_NO_GO, M_KINDS };

struct State {
  Engine e;
  uint16_t timer;                     // ticks since the sender started its last byte
  uint16_t since;                     // ticks since the start bit of the chip's last byte
  uint16_t idle;                      // ticks in which nothing kept the chip from sending, but it did not
  uint8_t on_wire;                    // the sender's byte is not in the ring yet
  uint8_t credit;                     // bytes that it may still start, or FREE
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
  int byte = 256;                     // the least ticks from one start bit of the sender to the next,
                                      // and from a start bit to the count in `head`
  int after_stop = 16;                // bytes that the sender may start after "stop"
  bool keep_turn = false;
  mutable uint32_t most[M_KINDS] = {};
  mutable std::string *log = nullptr;

  void note(Most kind, uint32_t value) const { most[kind] = std::max(most[kind], value); }
  uint32_t &at(Engine &e, int address) const { return e.mem[p.slot_of[address]].v; }

  const char *step(State &s, Choices &ch) const {
    Engine &e = s.e;
    // The host.
    if (s.held && ch.act()) {
      at(e, hold) = 0, s.held = 0;
      if (log) *log += " go";
    }
    // The sender and the receiving engine.
    if (s.timer < byte) s.timer++;
    if (s.on_wire && s.timer >= byte && ch.act()) {
      uint32_t &h = at(e, head);
      if (((h - at(e, tail)) & 63) == 63) return "the ring overflows";
      h = (h + 1) & 63, s.on_wire = 0;
      if (log) *log += " in";
    }
    if (!s.on_wire && s.timer >= byte && s.credit && ch.act()) {
      s.on_wire = 1, s.timer = 0;
      if (s.credit != FREE) s.credit--;
      if (log) *log += " start";
    }
    uint32_t waiting = (at(e, head) - at(e, tail)) & 63;
    note(M_WAITING, waiting + s.on_wire);
    // The engine.
    uint8_t was = e.out;
    int pc = e.pc;
    bool issue = !e.delay && !e.stalled;
    bool issue_or_stall = !e.delay;
    uint32_t w = p.words[pc];
    int op = w >> 27;
    uint8_t in = 0;
    e.place = 0;
    if (issue && op == 1 && (w >> 13 & 31) == 6) {
      in = uint8_t(ch.pick(2));
      s.ready = in ? FREE : 0;
    }
    if (s.compared < FREE) s.compared++;
    if (pc == slot0 && issue) {
      if (!s.in_slots) {
        if (!waiting || s.owed) return "the breakpoints look at a byte that is not there";
        s.compared = 0;
      }
      s.in_slots++;
      int way = s.in_slots == 16 ? 1 + ch.pick(2) : ch.pick(3);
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
        s.held = s.stopped = 1;
        if (log) *log += " stop";
      }
      // The line to the receiver.
      if (s.since < FRAME) s.since++;
      bool writes = done && ((op == 6 && !(w >> 15 & 7)) || (op == 5 && !(w >> 16 & 3) && (w >> 8 & 1)));
      if (writes && op == 6) {
        if (s.bits > 7 || s.since != TICKS * (s.bits + 1)) return "a bit does not come 32 ticks after the one before";
        s.bits++;
      } else if (writes && !(w & 1)) {
        if (s.bits != 9 || s.since < FRAME) return "a start bit before the end of the stop bit";
        if (!s.loaded) return "a start bit without the byte at `tail`";
        if (s.held) return "a byte starts while the host holds the line";
        if (s.ready == FREE) return "a byte starts though the receiver is not ready";
        note(M_AFTER_READY, s.ready);
        if (!s.stopped) note(M_AFTER_COMPARE, s.compared);
        s.since = 0, s.bits = 0, s.loaded = 0, s.owed = 1, s.stopped = 0, s.ready = FREE, s.compared = FREE;
        if (log) *log += " out";
      } else if (writes) {
        if (s.bits < 8 || (s.bits == 8 && s.since != TICKS * 9)) return "the stop bit does not come after 8 bits";
        s.bits = 9;
      } else if ((was ^ e.out) & 1) return "the line changes in the middle of a bit";
      if (s.bits == 9 && !(e.out & 1)) return "the line does not rest high";
    }
    if (s.ready < FREE - 1) s.ready++;
    // The flow control to the sender.
    if (~was & e.out & 2) {
      s.credit = uint8_t(after_stop);
      if (log) *log += " [stop";
    }
    if (was & ~e.out & 2) {
      s.credit = FREE;
      if (log) *log += " go]";
    }
    waiting = (at(e, head) - at(e, tail)) & 63;
    s.high = uint8_t(e.out & 2 && waiting <= ROOM ? std::min(s.high + 1, 254) : 0);
    note(M_NO_GO, s.high);
    // Is there a reason not to send? The receiver counts as one until it is asked again.
    bool reason = !waiting || s.held || s.since < FRAME || (issue && in);
    s.idle = uint16_t(reason ? 0 : s.idle + 1);
    note(M_NO_START, s.idle);
    if (s.idle > 1000) return "a byte waits and nothing happens";
    return nullptr;
  }
};

// Is there a way through the search for a run of the golden model? A line for each
// tick: receiver ready, pc, delay, stalled, pins, head, tail, the sender starts a byte.
static int follow(const System &sys, State first, const char *file, long skip) {
  std::ifstream in(file);
  std::string line;
  std::vector<State> now = {first};
  long n = 0;
  size_t widest = 0;
  while (std::getline(in, line)) {
    std::istringstream f(line);
    int ready, pc, delay, stalled, pins, head, tail, start;
    f >> ready >> pc >> delay >> stalled >> pins >> head >> tail >> start;
    std::vector<State> later;
    std::set<std::pair<uint64_t, uint64_t>> seen;
    const char *why = "no way on";
    for (const State &from : now) {
      Choices ch;
      do {
        State s = from;
        std::string log;
        sys.log = &log;
        if (const char *bad = sys.step(s, ch)) { why = bad; continue; }
        int turn = s.turn;
        bool in_slots = s.e.pc == sys.slot0;
        if (in_slots ? pc < sys.slot0 || pc >= sys.ready : s.e.pc != pc || s.e.delay != delay || s.e.stalled != stalled) continue;
        if ((s.e.out & 3) != pins || int((sys.at(s.e, sys.head) + turn) & 63) != head
            || int((sys.at(s.e, sys.tail) + turn) & 63) != tail) continue;
        if ((log.find(" start") != std::string::npos) != !!start) continue;
        if (s.ready != 0 + 1 && s.ready != FREE && ready && s.ready < 1) continue;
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
  std::map<std::string, long> opt = {{"states", 200000000}, {"byte", 256}, {"after_stop", 16}};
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
  sys.byte = int(opt["byte"]), sys.after_stop = int(opt["after_stop"]), sys.keep_turn = !trace.empty();

  State first;
  memset(&first, 0, sizeof first);
  Machine(sys.p).start(first.e);
  first.e.out = 1;                    // before the start the pull-up of the line counts
  first.timer = uint16_t(sys.byte), first.since = FRAME, first.credit = FREE, first.bits = 9;
  first.ready = first.compared = FREE;
  if (!trace.empty()) return follow(sys, first, trace.c_str(), 0);

  Seen seen(1 << 20);
  std::vector<uint32_t> parent = {0}, now_at = {0}, later_at;
  std::vector<State> now = {first}, later;
  std::vector<bool> ran(1024);
  seen.add(print_of(first), 0);
  uint64_t steps = 0;
  const char *bad = nullptr;
  uint32_t bad_at = 0;
  std::vector<uint8_t> bad_choice;
  while (!now.empty() && !bad && long(parent.size()) < opt["states"]) {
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
  printf("waiting %u\nafter_ready %u\nafter_compare %u\nno_start %u\nno_go %u\n", sys.most[0], sys.most[1], sys.most[2], sys.most[3], sys.most[4]);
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
