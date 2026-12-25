// The two busy engines of usb_break, the computer, the device and the host: every state
// that they can reach. endpoints.py prepares the input and prints the result.
//
// The words of the program run as they are, one instruction at a time, and either engine
// may be next. Instructions that only their own engine can notice run together with the
// one before them, which loses no behavior. The words that only one engine uses are among
// them, and so are the buffers: a flag or word 305 says whose turn it is, and `run` stops
// where an engine uses one out of turn.
//
// So an engine may be much slower than the other, but not without end: a packet lasts a
// known time, and an engine that does not wait for its own lane runs on meanwhile. So a
// packet is there only after the other engine has made STEPS steps since the last one came
// or went, or has waited for its lane meanwhile. `longest` is the longest step in ticks, and
// endpoints.py checks that STEPS of them fit between two packets.
//
// The lanes are modeled by packets: a packet arrives when the engine looks for it, whole
// and undamaged, or not at all. The free choices are what the computer asks next, what the
// device answers, which ACK is lost, whether the code in the breakpoint slots hits, and
// when the host lets go.
//
// A report is one byte: its endpoint, and how many reports of that endpoint the computer
// still has to get before it. When the computer takes a report, all these numbers move
// down by one, wherever a report is. So a count that never ends has few states.
//
// Three more things keep the number of states low. Registers and words that are not read
// again are 0. A buffer that has been used holds POISON, and `run` stops where anything
// depends on that. And the two packet buffers are alike, so they may change places.
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include "../breakpoints/seen.hpp"

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;

enum Pid { ACK = 0xD2, NAK = 0x5A, STALL = 0x1E, DATA0 = 0xC3, IN = 0x69, OUT = 0xE1, SETUP = 0x2D };
enum Line { NORMAL, SE0, IDLE };
// What a step did. The first group has one bit for each report endpoint.
enum Label : u32 {
  ASKED = 1, GAVE = 4, OFFERED = 16, TAKEN = 64, FETCH = 256, REPORT = 1024, THANKED = 4096, HEARD = 16384,
  DOWN = 1u << 16, FREE = 1u << 17, CONTROL = 1u << 18, HIT = 1u << 19,
  ODD = 1u << 20,                     // two bits as well: the device says STALL or nothing
  AGAIN = 1u << 23,                   // two bits: asked for this one twice in a row
  LOST = 1u << 22,                    // an ACK or a report of the chip did not arrive
};

struct Engine {
  u16 pc, x, y, stack[2];
  u8 depth, z, c, t, pad;
  u32 isr, osr;
};

struct Port {                         // a lane and what is on its cable
  u8 pid, size, at, end;              // the packet that arrives. end 1: its SE0 is on the
                                      // line; 2: the engine has seen it, it may be over soon
  u8 endpoint, report, line;
  u8 out_pid, out_endpoint, out_report, turn, pad;
};
enum Turn { NOTHING, COMPUTER_ACK, COMPUTER_DATA, CHIP_ANSWER, DEVICE_ANSWER, CHIP_DATA, CHIP_ACK };

struct State {
  Engine e[2];                        // the device that the computer sees, the host that the device sees
  Port port[2];
  u8 flags, irq, next[2];             // next: the number of the report that the device has to offer
  u16 mem[80];
  u8 ran[2], slow[2];                 // steps since the other's last packet; it waits for its lane
  u8 asked, pad[3];                   // the report endpoint of the last question
};

static int place_of(int a) {
  if (a >= 0x300 && a < 0x310) return a - 0x300;
  if (a >= 0x310 && a < 0x316) return a - 0x310 + 16;
  if (a >= 0x320 && a < 0x32A) return a - 0x320 + 22;
  if (a >= 0x360 && a < 0x370) return a - 0x360 + 32;
  if (a >= 0x340 && a < 0x350) return a - 0x340 + 48;
  if (a >= 0x350 && a < 0x360) return a - 0x350 + 64;
  char text[80];
  snprintf(text, sizeof text, "the program uses the word at %x, which is not in the model", a);
  throw std::runtime_error(text);
}

enum { OLD = -1, MOST = 3, STEPS = 2 };

static u8 report(int endpoint, int number) { return u8(0x80 + endpoint * 8 + number + 1); }
static bool is_report(u32 v) { return (v >= 0x88 && v < 0x88 + MOST + 2) || (v >= 0x90 && v < 0x90 + MOST + 2); }
static int endpoint_of(u32 v) { return int(v - 0x80) / 8; }
static int number_of(u32 v) { return int(v & 7) - 1; }

struct Choices {                      // all outcomes of one step, one after the other
  std::vector<int> taken, of;
  size_t at = 0;
  int pick(int n) {
    if (at == taken.size()) taken.push_back(0), of.push_back(n);
    return taken[at++];
  }
  bool again() {
    at = 0;
    while (!taken.empty() && taken.back() + 1 == of.back()) taken.pop_back(), of.pop_back();
    if (taken.empty()) return false;
    taken.back()++;
    return true;
  }
};

struct System {
  u32 words[1024] = {};
  u8 code[1024] = {};
  // What is not read again, by the pc and the return addresses: registers, and the words
  // that only one engine uses.
  struct Dead { u8 registers = 0; std::vector<u8> words; };
  std::unordered_map<u64, Dead> dead;
  static u64 key(int pc, int depth, int first, int second) {
    return u64(depth) << 32 | u64(second) << 20 | u64(first) << 10 | u64(pc);
  }
  int entry[2] = {}, slot0 = 0, pass = 0, hit = 0, look = 0, send = 0, sent = 0;
  bool turns = true;                  // remember which report endpoint the computer asked for last
  int control = 0;                    // what the computer sends on endpoint 0, a sum: 1 IN, 2 SETUP, 4 OUT
  mutable u8 used_by[1024] = {}, reached[1024] = {};
  mutable int longest = 0, longest_at = 0;
  mutable std::string story;
  mutable std::string wrong;          // why the second statement fails

  State first() const {
    State s;
    memset(&s, 0, sizeof s);
    s.e[0].pc = u16(entry[0]), s.e[1].pc = u16(entry[1]);
    s.mem[place_of(0x305)] = 0x340;   // the third engine does this before anything else
    poison(s, 0x310, 6), poison(s, 0x320, 10), poison(s, 0x360, 10), poison(s, 0x340, 12), poison(s, 0x350, 12);
    return s;
  }
  State start() const {
    State s = first();
    for (int i = 0; i < 2; i++) quick(s, i);
    return s;
  }

  // ------------------------------------------------------------ the cables
  static void arrive(Port &p, int pid, int size, int endpoint = 0, int rep = 0) {
    p.pid = u8(pid), p.size = u8(size), p.at = p.end = 0, p.endpoint = u8(endpoint), p.report = u8(rep);
  }
  void computer_sends(State &s, Choices &ch, u32 &label) const {
    Port &p = s.port[0];
    if (p.turn == COMPUTER_ACK) {
      p.turn = NOTHING;
      story += " | the computer sends its ACK";
      return arrive(p, ACK, 1);
    }
    bool setup = p.out_endpoint;
    p.out_endpoint = 0;
    if (p.turn == COMPUTER_DATA && ch.pick(2)) {
      p.turn = CHIP_ANSWER;
      return arrive(p, DATA0, setup ? 11 : 4);
    }
    int kinds[5] = {0, 1}, n = 2;
    for (int i = 0; i < 3; i++) if (control >> i & 1) kinds[n++] = 2 + i;
    int what = kinds[ch.pick(n)];
    if (what < 2) {
      story += what ? " | the computer asks for endpoint 2" : " | the computer asks for endpoint 1";
      label |= ASKED << what, p.turn = CHIP_ANSWER;
      if (s.asked == what + 1) label |= AGAIN << what;
      if (turns) s.asked = u8(what + 1);
      return arrive(p, IN, 3, what + 1);
    }
    label |= CONTROL;
    story += what == 2 ? " | the computer asks for endpoint 0" : what == 3 ? " | SETUP" : " | OUT";
    p.turn = what == 2 ? CHIP_ANSWER : COMPUTER_DATA;
    p.out_endpoint = what == 3;       // which of the two data packets follows
    arrive(p, what == 2 ? IN : what == 3 ? SETUP : OUT, 3, 0);
  }
  // The byte number `at` of the packet that arrives.
  static u8 byte_of(const Port &p) {
    static const u8 request[8] = {0x80, 6, 0, 1, 0, 0, 0x40, 0};
    if (!p.at) return p.pid;
    if (p.size == 3) return p.at == 1 ? u8((p.endpoint & 1) << 7) : u8(p.endpoint >> 1);
    if (p.size == 11) return p.at <= 8 ? request[p.at - 1] : 0;
    return p.at == 1 ? p.report : 0;
  }
  void device_answers(State &s, Choices &ch, u32 &label) const {
    Port &p = s.port[1];
    if (p.turn != DEVICE_ANSWER) throw std::runtime_error("the chip waits for a device that has nothing to answer");
    p.turn = NOTHING;
    if (p.out_pid == IN) {
      int e = p.out_endpoint;
      if (e) label |= FETCH << (e - 1);
      int what = ch.pick(4);
      if (what == 0) {
        story += e ? e == 1 ? " | the device has a report on 1" : " | the device has a report on 2" : " | data on 0";
        if (e) label |= REPORT << (e - 1);
        p.turn = CHIP_ACK;
        arrive(p, DATA0, 4, e, e ? report(e, s.next[e - 1]) : 0x77);
      } else {
        story += what == 1 ? " | the device says NAK on " : what == 2 ? " | the device says STALL on " : " | the device is silent on ";
        story += char('0' + e);
        if (e && what > 1) label |= ODD << (e - 1);
        if (what < 3) arrive(p, what == 1 ? NAK : STALL, 1);
      }
    } else {
      int what = p.out_pid == SETUP ? ch.pick(2) * 3 : ch.pick(4);
      if (what < 3) arrive(p, what == 0 ? ACK : what == 1 ? NAK : STALL, 1);
    }
    p.out_pid = 0;
  }
  // The computer has a new report of `endpoint`: all numbers move down.
  static void move_down(State &s, int endpoint) {
    auto down = [&](auto &v) {
      if (is_report(v) && endpoint_of(v) == endpoint && number_of(v) > OLD) v--;
    };
    for (u16 &v : s.mem) down(v);
    for (Engine &e : s.e) down(e.x), down(e.y), down(e.osr), down(e.isr);
    for (Port &p : s.port) down(p.report), down(p.out_report);
    if (!s.next[endpoint - 1]) throw std::runtime_error("the computer has a report that the device still offers");
    s.next[endpoint - 1]--;
  }
  void packet_sent(State &s, int who, Choices &ch, u32 &label) const {
    Port &p = s.port[who];
    int pid = p.out_pid;
    if (!pid) return;                 // a keep-alive
    if (who == 0) {
      p.out_pid = 0;
      if (p.turn != CHIP_ANSWER) throw std::runtime_error("the chip answers a question that nobody asked");
      p.turn = NOTHING;
      story += pid == NAK ? " | the chip says NAK" : pid == DATA0 ? " | the chip gives a report" : "";
      if (pid != DATA0) return;
      int e = p.endpoint, bit = e - 1;
      if (!e) { if (ch.pick(2)) p.turn = COMPUTER_ACK; return; }
      if (!is_report(p.out_report) || endpoint_of(p.out_report) != e) {
        wrong = "a report of the wrong endpoint";
        return;
      }
      int number = number_of(p.out_report), what = ch.pick(3);
      label |= OFFERED << bit;
      if (what) label |= LOST;
      if (what == 2) { story += " (lost)"; return; }
      if (number > 0) { wrong = "a report is missing before this one"; return; }
      if (number == 0) {
        if (s.next[bit] == 0) {
          // The device never heard the chip's ACK, so it still offers this one: it is old now.
          s.next[bit] = 1;
          move_down(s, e);
          s.next[bit] = u8(OLD);
        } else move_down(s, e);
        label |= GAVE << bit;
      }
      if (what == 0) p.turn = COMPUTER_ACK, label |= TAKEN << bit;
      else story += " (its ACK is lost)";
      return;
    }
    if (pid == IN) p.turn = DEVICE_ANSWER;
    else if (pid == SETUP || pid == OUT) p.out_pid = 0, p.turn = CHIP_DATA;
    else if (pid == DATA0) p.turn = DEVICE_ANSWER, p.out_pid = p.out_endpoint == 9 ? SETUP : OUT;
    else {
      p.out_pid = 0;
      if (pid != ACK || p.turn != CHIP_ACK) throw std::runtime_error("the chip says something odd to the device");
      p.turn = NOTHING;
      if (!p.endpoint) return;
      int bit = p.endpoint - 1;
      label |= THANKED << bit;
      if (ch.pick(2)) { label |= LOST; story += " | the chip's ACK is lost"; return; }
      label |= HEARD << bit;
      if (s.next[bit] == u8(OLD)) s.next[bit] = 0;
      else if (++s.next[bit] > MOST) throw std::runtime_error("more reports on their way than the model has numbers");
    }
  }

  // ------------------------------------------------------------ the engines
  static const u16 POISON = 0xDEAD;
  static void poison(State &s, int from, int n) {
    for (int i = 0; i < n; i++) s.mem[place_of(from + i)] = POISON;
  }
  // Each buffer belongs to one engine at a time: a flag, or word 305, says to which. `run`
  // stops where that is not so. Then nobody can notice when exactly it is used.
  static bool buffer(int a) { return (a >= 0x310 && a < 0x330) || (a >= 0x340 && a < 0x360); }
  static bool shared(int a) {         // not: words that only one engine uses, checked by used_by
    return !(a == 0x300 || a == 0x301 || a == 0x305 || buffer(a) || a == 0x309 || a == 0x30A || a == 0x30B || a == 0x30C ||
             a == 0x30D || a == 0x30E || a == 0x30F + 0x60 || (a >= 0x360 && a < 0x36A));
  }
  int address(const Engine &e, u32 w) const {
    int base = w >> 13 & 3;
    return ((base == 0 ? 0 : base == 1 ? e.x : e.y) + (w & 1023)) & 1023;
  }
  // `wait 1 lane 4`, a nop and maybe `jmp t` before it: the SE0 of 20 ticks is still there.
  bool just_seen(int pc) const {
    int at = pc - 2;
    if (at < 1 || words[pc - 1] >> 27) return false;
    if (words[at] >> 27 == 1 && (words[at] >> 13 & 31) == 14) at--;
    return words[at] >> 27 == 4 && (words[at] >> 12 & 15) == 4 && (words[at] & 7) == 4;
  }
  // Can another engine, the host or a cable notice this instruction, or is it a choice?
  bool visible(const State &s, int who) const {
    const Engine &e = s.e[who];
    if (e.pc == slot0 || e.pc == look) return true;
    u32 w = words[e.pc];
    int op = w >> 27, cond = w >> 13 & 31;
    const Port &p = s.port[who];
    switch (op) {
      case 1: case 2: case 3:
        return cond == 16 || cond == 17 || (cond >= 18 && who == 0 && !p.pid && !p.end) ||
               (cond >= 18 && (w >> 10 & 7) == 4 && p.end == 2 && !just_seen(e.pc));
      case 4: return (w >> 12 & 15) == 3 || ((w >> 12 & 15) == 4 && (w & 7) == 3);
      case 6: return (w >> 15 & 7) == 5 && p.line == SE0 && p.out_pid;
      case 12: return true;
      case 13: case 14: return shared(address(e, w));
      default: return false;
    }
  }
  // Is this the instruction at which an engine waits for a whole packet?
  bool for_packet(const State &s, int who) const {
    u32 w = words[s.e[who].pc];
    int op = w >> 27, cond = w >> 13 & 31;
    const Port &p = s.port[who];
    if (s.e[who].pc == slot0) return false;
    return who == 0 ? op == 1 && (cond == 18 || cond == 19) && !p.pid && !p.end
                    : op == 4 && (w >> 12 & 15) == 4 && (w & 7) == 3;
  }
  bool ends_packet(const State &s, int who) const {
    u32 w = words[s.e[who].pc];
    return s.e[who].pc != slot0 && w >> 27 == 6 && (w >> 15 & 7) == 5 && s.port[who].line == SE0;
  }
  // Can it take longer than its ticks, because the lane is not ready?
  bool for_lane(const State &s, int who) const {
    u32 w = words[s.e[who].pc];
    int op = w >> 27, cond = w >> 13 & 31;
    return op == 7 || (op == 1 && (cond == 18 || cond == 19)) || (op == 4 && (w >> 12 & 15) == 4) ||
           (op == 6 && (w >> 15 & 7) == 5) || (op == 11 && (w >> 15 & 7) == 3);
  }
  static int ticks(u32 w) { return 1 + (w >> 22 & 31) + (w >> 27 == 13 || w >> 27 == 14); }
  // Runs until the next instruction that somebody else can notice.
  void quick(State &s, int who, int cost = 0) const {
    s.slow[who] = 0;
    Choices none;
    u32 label = 0;
    for (int n = 0; !visible(s, who); n++) {
      if (n > 5000) throw std::runtime_error("an engine runs in a circle on its own");
      if (for_lane(s, who)) s.slow[who] = 1;
      cost += ticks(words[s.e[who].pc]);
      run(s, who, none, label);
    }
    if (!none.taken.empty()) throw std::runtime_error("a hidden instruction had a choice");
    if (label) throw std::runtime_error("a hidden instruction had an effect");
    if (for_lane(s, who)) s.slow[who] = 1;
    if (!s.slow[who] && cost > longest) longest = cost, longest_at = s.e[who].pc;
    trim(s, who);
  }
  void trim(State &s, int who) const {
    Engine &e = s.e[who];
    auto found = dead.find(key(e.pc, e.depth, e.stack[0], e.stack[1]));
    if (found == dead.end()) throw std::runtime_error("a place that the control flow does not know");
    for (u8 at : found->second.words) s.mem[at] = 0;
    u8 d = found->second.registers;
    if (d & 1) e.x = 0;
    if (d & 2) e.y = 0;
    if (d & 4) e.isr = 0;
    if (d & 8) e.osr = 0;
    if (d & 16) e.z = 0;
    if (d & 32) e.c = 0;
    if (d & 64) e.t = 0;
  }
  void count(State &s, int who) const {
    if (for_packet(s, who) || ends_packet(s, who)) s.ran[!who] = s.slow[!who] ? STEPS : 0;
    if (s.ran[who] < STEPS) s.ran[who]++;
  }
  bool too_early(const State &s, int who) const { return for_packet(s, who) && s.ran[!who] < STEPS; }
  void step(State &s, int who, Choices &ch, u32 &label) const {
    if (who == 1) label |= DOWN;
    if (s.mem[place_of(0x304)] != 1 || !s.irq) label |= FREE;
    int cost = s.e[who].pc == slot0 ? 16 : ticks(words[s.e[who].pc]);
    count(s, who);
    run(s, who, ch, label);
    if (wrong.empty()) quick(s, who, cost);
    if (s.slow[who]) s.ran[who] = STEPS;
    tidy(s.port[who]);
    if (s.mem[place_of(0x305)] == 0x350) swap_buffers(s);
  }
  // The two packet buffers are alike, so the one that is filled next is always 340.
  static void swap_buffers(State &s) {
    auto other = [](u16 &v) { if (v >= 0x340 && v < 0x360) v ^= 0x10; };
    for (Engine &e : s.e) other(e.x), other(e.y);
    for (int a : {0x305, 0x306, 0x30D}) other(s.mem[place_of(a)]);
    for (int i = 0; i < 16; i++) std::swap(s.mem[place_of(0x340 + i)], s.mem[place_of(0x350 + i)]);
  }

  // Forgets what nobody can ask for any more, so that equal states look equal.
  static void tidy(Port &p) {
    if (!p.pid) p.size = p.at = p.report = 0;
    if (!p.pid && !p.out_pid && !p.end && p.turn == NOTHING) p.endpoint = p.out_endpoint = 0;
    if (!p.out_pid) p.out_report = 0;
  }

  bool lane_status(State &s, int who, int bit, Choices &ch, u32 &label) const {
    Port &p = s.port[who];
    if (bit == 0) return true;                                 // all of it is on the cable
    if (bit == 2) {
      if (who == 0 && !p.pid && !p.end) computer_sends(s, ch, label);
      return p.pid && p.at < p.size;
    }
    if (bit == 4) {
      if (p.pid && p.at == p.size) p.pid = 0, p.end = 1;
      if (p.end == 2 && !just_seen(s.e[who].pc) && ch.pick(2)) p.end = 0;
      return p.end;
    }
    if (bit == 6) return false;
    if (bit == 7) return p.at == p.size;                       // CRC_OK, once all of it is here
    throw std::runtime_error("this lane status is not modeled");
  }

  void run(State &s, int who, Choices &ch, u32 &label) const {
    Engine &e = s.e[who];
    Port &p = s.port[who];
    reached[e.pc] = 1;
    if (e.pc == slot0) {              // the code of the host: it takes some time, and hits or not
      e.pc = u16(ch.pick(2) ? hit : pass);
      return;
    }
    u32 w = words[e.pc];
    int op = w >> 27, cond = w >> 13 & 31, idx = w >> 10 & 7, addr = w & 1023;
    int n = w & 31 ? w & 31 : 32, next = e.pc + 1;
    // A copy of a free buffer is harmless, but nothing may depend on it.
    int base = op == 13 || op == 14 ? w >> 13 & 3 : 0;
    bool sum = op >= 16, jump = op >= 1 && op <= 3;
    bool on_x = (jump && (cond == 1 || cond == 2 || cond == 5)) || base == 1 ||
                (sum && (!(w >> 17 & 1) || ((w >> 16 & 1) && !(w & 1))));
    bool on_y = (jump && cond >= 3 && cond <= 5) || base == 2 || (sum && ((w >> 17 & 1) || ((w >> 16 & 1) && (w & 1))));
    if ((on_x && e.x == POISON) || (on_y && e.y == POISON) || (op == 6 && (e.osr & 0xFFFF) == POISON))
      throw std::runtime_error("the program uses a buffer that nobody has filled");
    switch (op) {
      case 0: break;
      case 1: case 2: case 3: {
        bool yes;
        switch (cond) {
          case 0: yes = true; break;
          case 1: yes = !e.x; break;
          case 2:
            if (e.pc == look) { yes = !ch.pick(2); break; }   // the count of 1700 is left open
            yes = e.x; e.x--; break;
          case 3: yes = !e.y; break;
          case 4: yes = e.y; e.y--; break;
          case 5: yes = e.x != e.y; break;
          case 10: case 11: yes = e.z == (cond == 10); break;
          case 12: case 13: yes = e.c == (cond == 12); break;
          case 14: case 15: yes = e.t == (cond == 14); break;
          case 16: case 17: yes = (s.flags >> idx & 1) == (cond == 16); break;
          case 18: case 19: yes = lane_status(s, who, idx, ch, label) == (cond == 18); break;
          default: throw std::runtime_error("a condition is not modeled");
        }
        if (!yes) break;
        if (op == 3) {
          if (!e.depth) throw std::runtime_error("ret with an empty stack");
          next = e.stack[--e.depth], e.stack[e.depth] = 0;
        } else {
          if (op == 2) {
            if (e.depth == 2) throw std::runtime_error("call with a full stack");
            e.stack[e.depth++] = u16(next);
          }
          next = addr;
        }
        break;
      }
      case 4: {
        int src = w >> 12 & 15, pol = w >> 16 & 1, bit = w & 7;
        bool timed = w >> 17 & 1;
        if (src != 4) throw std::runtime_error("this wait is not modeled");
        if (timed) e.t = 0;
        if (bit == 0 && pol) break;
        if (bit == 3 && pol && timed) {
          if (who == 0) throw std::runtime_error("this wait is not modeled");
          device_answers(s, ch, label);
          if (!p.pid) e.t = 1;
        } else if (bit == 4 && pol) {
          if (!p.pid && !p.end) {
            if (!timed) throw std::runtime_error("the program waits for the end of a packet that never came");
            e.t = 1;
          } else p.pid = 0, p.end = 2;
        } else if (bit == 4) {
          if (p.pid) throw std::runtime_error("the program waits for J inside a packet");
          p.end = 0;
        } else throw std::runtime_error("this wait is not modeled");
        break;
      }
      case 5: {
        int dst = w >> 16 & 3;
        if (dst < 2) throw std::runtime_error("this set is not modeled");
        (dst == 2 ? e.x : e.y) = u16(w);
        break;
      }
      case 6: {
        u32 b = n == 32 ? e.osr : e.osr & ((1u << n) - 1);
        e.osr = n == 32 ? 0 : e.osr >> n;
        int dst = w >> 15 & 7;
        if (dst == 7) e.isr = b;
        else if (dst != 5) throw std::runtime_error("this out is not modeled");
        else if (p.line == SE0) packet_sent(s, who, ch, label);
        else if (p.line == NORMAL) {
          if (!p.out_pid) {
            if (n != 16 || (b & 255) != 0x80) throw std::runtime_error("a packet without SYNC");
            if (who == 1 && b >> 8 == DATA0) p.out_endpoint = p.out_endpoint == 9 ? 9 : 8;
            p.out_pid = u8(b >> 8), p.out_report = 0;
          } else if (n == 11) {
            if (b & 127) throw std::runtime_error("the wrong address");
            p.out_endpoint = p.out_pid == SETUP ? 9 : u8(b >> 7);
          } else if (n == 8 && !p.out_report) p.out_report = u8(b);
          else if (n == 16) throw std::runtime_error("a second PID in a packet, or no data");
        }
        break;
      }
      case 7: {
        if ((w >> 15 & 7) != 4 || n != 8) throw std::runtime_error("this in is not modeled");
        if (!p.pid || p.at >= p.size) throw std::runtime_error("the program takes a byte that is not there");
        // Only the last 16 bits are ever used, and on the device's side the last 8.
        e.isr = (e.isr << 8 | byte_of(p)) & 0xFFFF;
        if (who == 1) e.isr &= 0xFF;
        p.at++;
        break;
      }
      case 8: {
        int dst = w >> 14 & 15, src = w >> 10 & 15;
        if (w >> 8 & 3) throw std::runtime_error("this mov is not modeled");
        u32 v = src == 1 ? e.x : src == 2 ? e.y : src == 3 ? 0 : src == 4 ? e.isr : src == 5 ? e.osr
              : src == 8 ? (p.at == p.size ? 0x80 : 0) : throw std::runtime_error("this mov is not modeled");
        if (dst == 2) e.x = u16(v);
        else if (dst == 3) e.y = u16(v);
        else if (dst == 4) e.isr = v;
        else if (dst == 5) e.osr = v;
        else if (dst != 7) throw std::runtime_error("this mov is not modeled");
        break;
      }
      case 11: {
        int sub = w >> 15 & 7;
        if (sub == 4) p.line = u8(w & 3);
        break;
      }
      case 12: {
        int action = w >> 16 & 3;
        if (action == 0) s.flags |= u8(w);
        else if (action == 1) {
          // The buffer behind a flag is free now. Nobody may read it before it is written.
          u8 gone = s.flags & u8(w);
          if (gone & 1) poison(s, 0x310, 6);
          if (gone & 2) poison(s, 0x320, 10);
          s.flags &= u8(~w);
        }
        else {
          s.irq = 1, label |= HIT;
          story += " | a breakpoint holds the report";
        }
        break;
      }
      case 13: case 14: {
        int reg = w >> 15 & 7, a = address(e, w);
        used_by[a] |= u8(1 << who);
        if (base && a < 0x310) throw std::runtime_error("an address in a register points into the state");
        if (used_by[a] == 3 && !shared(a) && !buffer(a)) throw std::runtime_error("two engines use a word that the model gave to one");
        if (a >= 0x310 && a < 0x330) {
          bool full = s.flags & (a < 0x320 ? 1 : 2);
          if (full != (who == 0)) {
            char text[100];
            snprintf(text, sizeof text, "both engines use the same report buffer: engine %d at %x, word %x, flags %x", who, e.pc, a, s.flags);
            throw std::runtime_error(text);
          }
        }
        if (who == 0 && a >= 0x340 && a < 0x360) {
          if ((a & 0x3F0) != s.mem[place_of(0x305)]) throw std::runtime_error("the up engine uses the wrong packet buffer");
          // In the search a packet goes into its buffer, and out of it, in one step. That is
          // right if each word is read before it is written again, and it is: the down engine
          // reads a word as it sends it, and one more packet has to begin before the up engine
          // writes there. The golden model has at least 67 bits between the two. The comparison
          // with it stops here if the up engine comes before the down engine is through.
          const Engine &down = s.e[1];
          if (op == 14 && down.pc > send && down.pc < sent && (down.y & 0x3F0) == (a & 0x3F0))
            throw std::runtime_error("both engines use the same packet buffer");
        }
        u16 &m = s.mem[place_of(a)];
        u16 old = m;
        if (op == 14 && a == 0x36F && !(reg == 0 ? e.x : e.y)) poison(s, 0x360, 10);
        if (op == 14 && who == 0 && (a == 0x340 || a == 0x350)) poison(s, a, 12);
        if (op == 14) m = u16(reg == 0 ? e.x : reg == 1 ? e.y : throw std::runtime_error("this st is not modeled"));
        if (base && w >> 12 & 1) (base == 1 ? e.x : e.y)++;
        if (op == 13) {
          if (reg == 0) e.x = old;
          else if (reg == 1) e.y = old;
          else if (reg == 3) e.osr = old;
          else throw std::runtime_error("this ld is not modeled");
        }
        break;
      }
      default: {
        if (op < 16 || op > 23) throw std::runtime_error("an instruction is not modeled");
        u16 &dst = w >> 17 & 1 ? e.y : e.x;
        u32 a = dst, b = w >> 16 & 1 ? (w & 1 ? e.y : e.x) : w & 0xFFFF, r = 0;
        switch (op) {
          case 16: r = a + b, e.c = r >> 16 & 1; break;
          case 17: case 23: r = a - b, e.c = a >= b; break;
          case 18: r = a & b; break;
          case 19: r = a | b; break;
          case 20: r = a ^ b; break;
          case 21: b &= 31; r = b > 15 ? 0 : a << b; if (b) e.c = b > 16 ? 0 : a >> (16 - b) & 1; break;
          case 22: b &= 31; r = b > 15 ? 0 : a >> b; if (b) e.c = b > 16 ? 0 : a >> (b - 1) & 1; break;
        }
        r &= 0xFFFF;
        e.z = r == 0;
        if (op != 23) dst = u16(r);
      }
    }
    e.pc = u16(next);
  }

  // ------------------------------------------------------------ all steps from a state
  template <class F> void each(const State &from, F found) const {
    for (int who = 0; who < 3; who++) {
      if (who == 2 && !from.irq) continue;
      if (who < 2 && too_early(from, who)) continue;
      Choices ch;
      do {
        State s = from;
        u32 label = 0;
        story.clear();
        if (who == 2) {               // the host lets the report go
          s.irq = 0, s.flags |= 2, label = FREE;
          story = " | the host lets the report go";
        } else step(s, who, ch, label);
        found(s, label);
      } while (ch.again());
    }
  }
};

// Is a run of the golden model a run of this model? The file has one line for each
// instruction of the golden model: engine, pc, the pc after it, the flags, and the
// address and value of a store. `host` is the moment when the host lets a report go.
// What the computer and the device do is not in the file, so all states that fit are kept.
struct Follower {
  const System &sys;
  mutable bool too_early = false;     // a packet came before the other engine made STEPS steps
  static bool same(u32 golden, u32 mine) {
    if (mine == System::POISON) return true;      // a copy that nobody uses
    return is_report(mine) ? int(golden >> 6) == endpoint_of(mine) : golden == mine;
  }
  void instruction(const State &from, int who, int pc, int next, u32 flags, int address, u32 value,
                   std::vector<State> &out) const {
    State s = from;
    Engine &e = s.e[who];
    if (e.pc == sys.slot0) {
      if (pc >= sys.slot0 && pc < sys.pass) return out.push_back(s);
      if (pc != sys.pass && pc != sys.hit) return;
      e.pc = u16(pc);
    }
    if (e.pc != pc) {                 // the golden engine still goes around in a loop that waits
      u32 w = sys.words[pc];
      State there = s;
      there.e[who].pc = u16(pc);
      if (sys.for_lane(s, who) && (sys.for_lane(there, who) || w >> 27 == 0)) out.push_back(s);
      return;
    }
    Choices ch;
    bool found = false;
    do {
      State t = s;
      u32 label = 0;
      bool counts = sys.visible(s, who);
      try {
        if (counts) sys.count(t, who);
        sys.run(t, who, ch, label);
        if (counts) {
          State ahead = t;
          sys.quick(ahead, who), t.slow[who] = ahead.slow[who];
          if (t.slow[who]) t.ran[who] = STEPS;
        }
      } catch (const std::runtime_error &) { continue; }
      bool good = sys.wrong.empty() && t.e[who].pc == next && t.flags == flags;
      sys.wrong.clear();
      if (!good) continue;
      sys.tidy(t.port[who]), sys.trim(t, who);
      if (address >= 0 && (address < 0x310 || address == 0x36F || (address & 15) < 3) &&
          !same(value, t.mem[place_of(address)])) continue;
      found = true;
      if (sys.too_early(s, who)) too_early = true;
      else out.push_back(t);
    } while (ch.again());
    if (!found && sys.for_lane(s, who)) out.push_back(s);
  }
  int follow(const char *path) const {
    std::ifstream f(path);
    std::string line;
    State s = sys.first();
    std::vector<State> now = {s}, later;
    size_t n = 0, most = 1;
    while (std::getline(f, line)) {
      later.clear();
      if (line == "host") {
        for (State t : now) t.flags |= 2, t.irq = 0, later.push_back(t);
      } else {
        int who, pc, next, address;
        u32 flags, value;
        std::istringstream(line) >> who >> pc >> next >> flags >> address >> value;
        for (const State &t : now) instruction(t, who, pc, next, flags, address, value, later);
      }
      Seen known(1 << 10);
      std::vector<State> before = now;
      now.clear();
      for (const State &t : later)
        if (known.add(print_of(t), u32(now.size())) == now.size()) now.push_back(t);
      n++;
      if (now.empty()) {
        printf("differs at line %zu: %s%s\n", n, line.c_str(), too_early ? " (a packet came too early)" : "");
        if (before.size() > 3) before.resize(3);
        for (const State &t : before)
          printf("  here: up %x down %x flags %x, packets %x %x, turns %d %d\n", t.e[0].pc, t.e[1].pc, t.flags,
                 t.port[0].pid, t.port[1].pid, t.port[0].turn, t.port[1].turn);
        return 1;
      }
      most = std::max(most, now.size());
    }
    printf("follows %zu instructions, up to %zu states at once\n", n, most);
    return 0;
  }
};

struct Graph {
  const System &sys;
  size_t limit;
  std::vector<u32> from, to, parent;  // from: where the edges of a state begin
  std::vector<u8> label_of;           // the number of an edge's label in `labels`
  std::vector<u32> labels;
  std::vector<State> now, later;
  Seen seen{1 << 20};
  std::string wrong;
  u32 wrong_at = 0;
  Graph(const System &system, size_t most) : sys(system), limit(most) {
    from.reserve(most), parent.reserve(most), to.reserve(3 * most), label_of.reserve(3 * most);   // no copies later
  }
  u32 label(size_t edge) const { return labels[label_of[edge]]; }
  u8 number_of_label(u32 l) {
    size_t i = 0;
    while (i < labels.size() && labels[i] != l) i++;
    if (i == labels.size()) labels.push_back(l);
    if (i > 255) throw std::runtime_error("too many labels");
    return u8(i);
  }

  bool build() {
    State first = sys.start();
    seen.add(print_of(first), 0), parent.push_back(0);
    now.push_back(first);
    u32 number = 0, count = 1;
    while (!now.empty()) {
      for (const State &s : now) {
        from.push_back(u32(to.size()));
        sys.each(s, [&](const State &t, u32 l) {
          if (!sys.wrong.empty()) {
            if (wrong.empty()) wrong = sys.wrong, wrong_at = number;
            sys.wrong.clear();
            return;
          }
          u32 k = seen.add(print_of(t), count);
          if (k == count) count++, parent.push_back(number), later.push_back(t);
          to.push_back(k), label_of.push_back(number_of_label(l));
        });
        number++;
      }
      if (count > limit || !wrong.empty()) return false;
      now.clear(), now.swap(later);
    }
    from.push_back(u32(to.size()));
    return true;
  }
  size_t states() const { return from.size() - 1; }

  // Strong components of the states with `part` == mine, along edges that `keep` allows.
  template <class Keep> void components(const std::vector<u32> &members, std::vector<u32> &comp, u32 mine, u32 &fresh,
                                        std::vector<std::vector<u32>> &out, Keep keep) const {
    static std::vector<u32> low, index;
    static u32 clock = 0;
    low.resize(states()), index.resize(states());
    for (u32 v : members) index[v] = 0;
    std::vector<u32> stack;
    std::vector<std::pair<u32, uint64_t>> calls;
    for (u32 root : members) {
      if (index[root]) continue;
      calls.push_back({root, from[root]});
      index[root] = low[root] = ++clock, stack.push_back(root);
      while (!calls.empty()) {
        auto &[v, i] = calls.back();
        if (i < from[v + 1]) {
          uint64_t k = i++;
          u32 t = to[k];
          if (!keep(label(k)) || comp[t] != mine) continue;
          if (!index[t]) {
            index[t] = low[t] = ++clock, stack.push_back(t);
            calls.push_back({t, from[t]});
          } else low[v] = std::min(low[v], index[t]);
          continue;
        }
        u32 done = v;
        calls.pop_back();
        if (!calls.empty()) low[calls.back().first] = std::min(low[calls.back().first], low[done]);
        if (low[done] != index[done]) continue;
        std::vector<u32> group;
        u32 t;
        do {
          t = stack.back(), stack.pop_back(), group.push_back(t);
          comp[t] = fresh;            // done: nobody in `mine` looks at it again
        } while (t != done);
        out.push_back(group), fresh++;
      }
    }
  }

  // An endless run in which endpoint `bit` + 1 is asked for ever and gets nothing new.
  // `gone` has the labels that do not happen any more. Returns its states, or none: of all
  // such runs the one that begins first.
  std::vector<u32> starved(int bit, u32 gone) const {
    std::vector<u32> best;
    u32 best_first = ~0u, best_off = 0;
    const u32 pairs[3][2] = {{FETCH, REPORT}, {OFFERED, TAKEN}, {THANKED, HEARD}};
    std::vector<u32> comp(states(), 0), all(states());
    for (u32 i = 0; i < states(); i++) all[i] = i;
    u32 fresh = 1;
    std::vector<std::pair<std::vector<u32>, u32>> todo = {{all, gone | GAVE << bit}};
    while (!todo.empty()) {
      auto [members, off] = todo.back();
      todo.pop_back();
      u32 mine = comp[members[0]];
      std::vector<std::vector<u32>> groups;
      components(members, comp, mine, fresh, groups, [off = off](u32 l) { return !(l & off); });
      for (auto &g : groups) {
        u32 has = 0, c = comp[g[0]];
        for (u32 v : g)
          for (uint64_t k = from[v]; k < from[v + 1]; k++)
            if (!(label(k) & off) && comp[to[k]] == c) has |= label(k);
        if (!(has & ASKED << bit) || !(has & DOWN) || !(has & FREE)) continue;
        u32 more = 0;
        for (auto &pair : pairs)
          if (has & pair[0] << bit && !(has & pair[1] << bit)) more |= pair[0] << bit;
        if (!more) {
          u32 first = *std::min_element(g.begin(), g.end());
          if (first < best_first) best = g, best_first = first, best_off = off;
        } else todo.push_back({g, off | more});
      }
    }
    last_off = best_off;
    return best;
  }
  mutable u32 last_off = 0;

  // The story of a way to `group` and once around in it, with all that has to happen.
  void tell(const std::vector<u32> &group, int bit) const {
    std::vector<char> in(states(), 0);
    for (u32 v : group) in[v] = 1;
    u32 first = *std::min_element(group.begin(), group.end());
    std::vector<u32> way;
    for (u32 v = first; v; v = parent[v]) way.push_back(v);
    std::reverse(way.begin(), way.end());
    State s = sys.start();
    u32 at = 0;
    for (u32 v : way) s = walk(s, at, v, ~0u), at = v;
    printf("  for ever:\n");
    u32 want = ASKED << bit | DOWN | FREE, off = last_off;
    for (u32 v : group)
      for (uint64_t k = from[v]; k < from[v + 1]; k++)
        if (in[to[k]] && !(label(k) & off)) want |= label(k) & (REPORT | TAKEN | HEARD) << bit;
    u32 begin = at;
    while (want || at != begin) {     // the shortest way to an edge that is still wanted
      std::map<u32, std::pair<u32, u32>> came;
      std::vector<u32> line = {at};
      came[at] = {at, 0};
      u32 end = ~0u, end_label = 0, end_from = 0;
      for (size_t i = 0; i < line.size() && end == ~0u; i++)
        for (uint64_t k = from[line[i]]; k < from[line[i] + 1]; k++) {
          u32 t = to[k];
          if (!in[t] || label(k) & off) continue;
          if (want ? label(k) & want : t == begin) { end = t, end_label = label(k), end_from = line[i]; break; }
          if (!came.count(t)) came[t] = {line[i], label(k)}, line.push_back(t);
        }
      if (end == ~0u) throw std::runtime_error("no way around");
      std::vector<std::pair<u32, u32>> steps = {{end, end_label}};
      for (u32 v = end_from; v != at; v = came[v].first) steps.push_back({v, came[v].second});
      std::reverse(steps.begin(), steps.end());
      for (auto &[v, l] : steps) s = walk(s, at, v, l), at = v, want &= ~l;
    }
  }
  State walk(const State &s, u32, u32 to_state, u32 with) const {
    State result;
    bool done = false;
    const Seen &numbers = seen;
    sys.each(s, [&](const State &t, u32 l) {
      if (!sys.wrong.empty()) { sys.wrong.clear(); return; }
      if (done || (with != ~0u && l != with) || const_cast<Seen &>(numbers).add(print_of(t), ~0u) != to_state) return;
      done = true, result = t;
      if (!sys.story.empty()) printf("    %s\n", sys.story.c_str() + 3);
    });
    if (!done) throw std::runtime_error("the way back is lost");
    return result;
  }
  void tell_wrong() const {
    std::vector<u32> way;
    for (u32 v = wrong_at; v; v = parent[v]) way.push_back(v);
    std::reverse(way.begin(), way.end());
    State s = sys.start();
    for (u32 v : way) s = walk(s, 0, v, ~0u);
    printf("    then: %s\n", wrong.c_str());
  }
};

static System load(const char *path) {
  System s;
  std::ifstream f(path);
  std::string line, key;
  u32 a, b;
  while (std::getline(f, line)) {
    std::istringstream in(line);
    in >> key >> std::hex >> a;
    if (key == "word") in >> b, s.words[a] = b;
    else if (key == "dead") {         // pc, depth, two return addresses, registers, words
      u32 depth, one, two;
      in >> depth >> one >> two >> b;
      System::Dead &d = s.dead[System::key(int(a), int(depth), int(one), int(two))];
      d.registers = u8(b), s.code[a] = 1;
      while (in >> b) d.words.push_back(u8(place_of(int(b))));
    }
    else if (key == "up") s.entry[0] = int(a);
    else if (key == "down") s.entry[1] = int(a);
    else if (key == "slot0") s.slot0 = int(a);
    else if (key == "pass") s.pass = int(a);
    else if (key == "hit") s.hit = int(a);
    else if (key == "send") s.send = int(a);
    else if (key == "sent") s.sent = int(a);
    else if (key == "look") s.look = int(a);
    else throw std::runtime_error("unknown line: " + line);
  }
  return s;
}

int main(int argc, char **argv) {
  try {
    System sys = load(argv[1]);
    size_t limit = 200'000'000;
    for (int i = 2; i < argc; i++) {
      std::string a = argv[i];
      if (a == "control") sys.control = atoi(argv[++i]);
      else if (a == "any_turn") sys.turns = false;
      else if (a == "follow") return sys.control = 7, Follower{sys}.follow(argv[i + 1]);
      else limit = strtoull(argv[i], nullptr, 10);
    }
    Graph g(sys, limit);
    bool all = g.build();
    printf("states %zu steps %zu complete %d\n", g.parent.size(), g.to.size(), all);
    printf("longest %d at %x\n", sys.longest, sys.longest_at);
    printf("not_reached");
    for (int a = 0; a < 1024; a++) if (sys.code[a] && !sys.reached[a]) printf(" %x", a);
    printf("\n");
    if (!g.wrong.empty()) {
      printf("lost 1\n");
      g.tell_wrong();
    } else printf("lost 0\n");
    if (!all) return 0;
    for (int bit = 0; bit < 2; bit++) {
      const u32 other = 1u << !bit;
      const struct { const char *name; u32 gone; } kinds[] = {
        {"other_forgotten", CONTROL | ASKED * other},
        {"asked_in_turn", CONTROL | AGAIN * other},
        {"no_errors", CONTROL | LOST | HIT | ODD | ODD << 1},
        {"at_all", CONTROL},
        {"requests_for_ever", 0},
      };
      for (auto &kind : kinds) {
        if ((!sys.turns && kind.gone & AGAIN * other) || (!sys.control && !kind.gone)) continue;
        auto group = g.starved(bit, kind.gone);
        printf("starved %d %s %zu\n", bit + 1, kind.name, group.size());
        if (!group.empty()) g.tell(group, bit);
      }
    }
  } catch (const std::exception &e) {
    printf("error %s\n", e.what());
    return 2;
  }
}
