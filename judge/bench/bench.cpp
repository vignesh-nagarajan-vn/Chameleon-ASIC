// The chip and the circuits of one protocol, wire to wire. judge/run.py builds and drives it.
//
//   ui[0]  the wire into the chip: a sender circuit drives it, and a receiver circuit of
//          the same protocol listens to the same wire
//   uo[0]  the wire out of the chip: a receiver circuit reads it
//   ui[7:5], uo[7]  the host's SPI, 5 MHz (docs/host-interface.md)
//
// Time is counted in clocks of the chip (60 MHz). The circuits have clocks of their own,
// with their own frequency error. Every edge on a wire is late by 0 to 2 * jitter chips.
//
// One job on stdin, one line for each item:
//   P ADDRESS WORD...              the host writes words before time 0
//   N USERS                        values in front of the count of units in a frame
//   F ADDRESS WORD...              a frame that the chip has to send
//   T UNITS FLIP GLITCH PAUSE WORD...  a frame of the sender circuit. FLIP: which symbol of
//                                  payload goes out wrong. GLITCH: which chip of the frame is
//                                  inverted on the wire. -1 for none. PAUSE: clocks after it
//   J OUT IN CHIP_OUT CHIP_IN SKEW_OUT SKEW_LISTEN SKEW_SEND JITTER SEED
//                                  circuit numbers, clocks a chip, errors as fractions
//   G CLOCKS QUIET                 run, at most so long, until nothing happens for QUIET
// The answer:
//   H OK ERRORS UNITS VALUE...     a frame on the wire out of the chip, read by the circuit
//   L OK ERRORS UNITS VALUE...     a frame on the wire into the chip, read by the listener
//   R WORD...                      a frame that the chip reported to the host
//   C CHIPS                        the chips of a frame of the sender circuit, and of the gap
//                                  after it up to one chip before the next frame may begin
//   D CLOCKS SENT                  the end

#include <cstdint>
#include <cstdio>
#include <deque>
#include <iostream>
#include <random>
#include <sstream>
#include <string>
#include <vector>

#include "Vchip.h"
#include "Vjudge_group.h"
#include "verilated.h"

using Words = std::vector<uint32_t>;

struct Wire {
  std::mt19937_64 *rng;
  double jitter = 0;  // clocks
  char name = 0;      // print every edge, for a third reader
  int driven = 0, level = 0;
  std::deque<std::pair<double, int>> edges;
  void drive(double time, int value) {
    if (value == driven) return;
    driven = value;
    double late = std::uniform_real_distribution<double>(0, 2 * jitter)(*rng);
    edges.push_back({time + late, value});
    if (name) printf("%c %.0f %d\n", name, time + late, value);
  }
  int at(double time) {
    while (!edges.empty() && edges.front().first <= time) {
      level = edges.front().second;
      edges.pop_front();
    }
    return level;
  }
};

struct Sent {
  int units, flip, glitch;
  int64_t pause;
  Words words;
};

static Vchip *chip;
// The same circuits twice: at the wire out of the chip and at the wire into it
static Vjudge_group *hear, *judge;
static int64_t now;
static int host_pins;
static bool running;
static std::mt19937_64 rng;
static Wire into, out;
static double next_hear, next_listen, next_send, period_hear, period_listen, period_send;
static std::vector<Sent> to_send;
static size_t send_begun;
static int send_symbols, send_chip;
static bool sending;
static double hold;
static double first_frame;  // the receiver circuit has to see idle line first, after its reset
static int64_t busy_at;  // the last time that something happened
static std::string sent_chips;
static std::vector<uint32_t> heard, listened;

static void report(char kind, int ok, int errors, int units, std::vector<uint32_t> &values) {
  printf("%c %d %d %d", kind, ok, errors, units);
  for (uint32_t v : values) printf(" %u", v);
  printf("\n");
  values.clear();
  busy_at = now;
}

static void read_clock(Vjudge_group *side, double time, int line, char kind, std::vector<uint32_t> &values) {
  side->read_line = line;
  side->read_clock = 0;
  side->eval();
  side->read_clock = 1;
  side->eval();
  if (side->read_valid) values.push_back(side->read_value);
  if (side->read_frame) report(kind, side->read_ok, side->read_errors, side->read_units, values);
}

static void send_clock(double time) {
  const bool more = send_begun < to_send.size();
  const Sent *frame = sending ? &to_send[send_begun - 1] : more ? &to_send[send_begun] : nullptr;
  judge->send_start = !sending && more && time >= hold;
  judge->send_units = frame ? frame->units : 0;
  judge->send_flip = 0;
  judge->send_word = 0;
  judge->send_clock = 0;
  judge->eval();
  if (frame && judge->send_index < frame->words.size()) judge->send_word = frame->words[judge->send_index];
  judge->eval();
  if (sending && judge->send_payload) {
    judge->send_flip = send_symbols == frame->flip;
    send_symbols++;
    judge->eval();
  }
  const bool begin = judge->send_start && judge->send_ready;
  judge->send_clock = 1;
  judge->eval();
  if (begin) {
    sending = true;
    send_begun++;
    send_symbols = 0;
    send_chip = -2;  // the first chip leaves the flop two clocks after this one
    sent_chips.clear();
  }
  int level = judge->send_line;
  if (sending) {
    send_chip++;
    const Sent &f = to_send[send_begun - 1];
    if (send_chip >= 0) sent_chips.push_back('0' + level);
    if (send_chip >= 0 && send_chip == f.glitch) level ^= 1;
    if (send_chip > 0 && judge->send_ready) {
      printf("C %s\n", sent_chips.c_str());
      sending = false;
      hold = f.pause ? time + f.pause : 0;
    }
    busy_at = now;
  }
  into.drive(time, level);
}

static void tick() {
  if (running) {
    for (;;) {  // the clocks of the circuits before this clock of the chip, in order
      double first = std::min(next_hear, std::min(next_listen, next_send));
      if (first >= now) break;
      if (first == next_hear) {
        read_clock(hear, first, out.at(first), 'H', heard);
        next_hear += period_hear;
      } else if (first == next_listen) {
        read_clock(judge, first, into.at(first), 'L', listened);
        next_listen += period_listen;
      } else {
        send_clock(first);
        next_send += period_send;
      }
    }
    host_pins = (host_pins & ~1) | into.at(now);
  }
  chip->ui_in = host_pins;
  chip->clk = 0;
  chip->eval();
  chip->clk = 1;
  chip->eval();
  if (running) out.drive(now, chip->uo_out & 1);
  now++;
}
static void run(int n) { while (n--) tick(); }

// The host
enum { MOSI = 5, SCK = 6, CS_N = 7, MISO = 7 };
static void pin(int n, int v) { host_pins = (host_pins & ~(1 << n)) | v << n; }
static uint32_t shift(uint32_t word, int bits) {
  uint32_t in = 0;
  for (int b = bits - 1; b >= 0; b--) {
    pin(MOSI, word >> b & 1);
    run(6);
    in = in << 1 | (chip->uo_out >> MISO & 1);
    pin(SCK, 1);
    run(6);
    pin(SCK, 0);
  }
  return in;
}
static void select(int command, int address) {
  pin(CS_N, 0);
  run(6);
  shift(command << 16 | address, 24);
}
static void release() { run(6); pin(CS_N, 1); run(12); }
static void write(int address, const Words &words) {
  select(1, address);
  for (uint32_t w : words) shift(w, 32);
  release();
}
static Words read(int address, int count) {
  Words words;
  select(2, address);
  shift(0, 8);
  while (count--) words.push_back(shift(0, 32));
  release();
  return words;
}
static int engine(int e, int offset) { return 0x1000 + 0x40 * e + offset; }
enum { TX_FIFO = 0x20, RX_FIFO = 0x21, FIFO_STATUS = 0x22 };

struct Job {
  std::vector<std::pair<int, Words>> setup, frames;
  uint32_t users = 0;
};

static void reset_all(int select_out, int select_in) {
  running = false;
  hear->select = select_out;
  judge->select = select_in;
  for (Vjudge_group *side : {hear, judge}) {
    side->clear = 1;
    side->read_line = side->send_start = side->send_flip = 0;
    for (int i = 0; i < 4; i++) {
      side->read_clock = side->send_clock = i & 1;
      side->eval();
    }
    side->clear = side->read_clock = side->send_clock = 0;
    side->eval();
  }
  host_pins = 1 << CS_N;
  chip->ena = 1;
  chip->uio_in = 0;
  chip->rst_n = 0;
  int idle = judge->send_line;  // a sender in reset holds the line at idle
  host_pins |= idle;
  run(10);
  chip->rst_n = 1;
  run(10);
  into.edges.clear();
  into.driven = into.level = idle;
}

int main() {
  // Verilator 5.055 refuses two models with one name
  chip = new Vchip("chip");
  hear = new Vjudge_group("hear");
  judge = new Vjudge_group("judge");
  Job job;
  std::string text;
  while (std::getline(std::cin, text)) {
    std::istringstream in(text);
    std::string kind;
    in >> kind;
    if (kind == "P" || kind == "F") {
      int address;
      uint32_t word;
      Words words;
      in >> address;
      while (in >> word) words.push_back(word);
      (kind == "P" ? job.setup : job.frames).push_back({address, words});
    } else if (kind == "N") {
      in >> job.users;
    } else if (kind == "W") {
      out.name = 'O', into.name = 'I';
    } else if (kind == "T") {
      Sent s;
      uint32_t word;
      in >> s.units >> s.flip >> s.glitch >> s.pause;
      while (in >> word) s.words.push_back(word);
      to_send.push_back(s);
    } else if (kind == "J") {
      int select_out, select_in;
      double chip_out, chip_in, skew_out, skew_listen, skew_send, jitter;
      uint64_t seed;
      in >> select_out >> select_in >> chip_out >> chip_in >> skew_out >> skew_listen >> skew_send >> jitter >> seed;
      rng.seed(seed);
      reset_all(select_out, select_in);
      for (auto &w : job.setup) write(w.first, w.second);
      run(200);
      std::uniform_real_distribution<double> part(0, 1);
      into.rng = out.rng = &rng;
      into.jitter = jitter * chip_in;
      out.jitter = jitter * chip_out;
      out.edges.clear();
      out.driven = out.level = chip->uo_out & 1;
      now = 0;
      period_hear = chip_out / 16 * (1 + skew_out);
      period_listen = chip_in / 16 * (1 + skew_listen);
      period_send = chip_in * (1 + skew_send);
      next_hear = part(rng) * period_hear;
      next_listen = part(rng) * period_listen;
      next_send = part(rng) * period_send;
      first_frame = 20 * chip_out;
      hold = std::max(40 * chip_in, first_frame);  // in a pair, the chip answers on the slower line too
      send_begun = 0;
      sending = false;
      heard.clear();
      listened.clear();
      running = true;
    } else if (kind == "G") {
      int64_t most, rest;
      in >> most >> rest;
      size_t begun = 0, sent = 0;
      busy_at = 0;
      while (now < most && now - busy_at < rest) {
        if (read(engine(1, FIFO_STATUS), 1)[0] >> 2 & 3) {
          busy_at = now;
          uint32_t w = read(engine(1, RX_FIFO), 1)[0];
          int from = w & 0xFFFF, to = w >> 16;
          Words values;
          if (to > from && to - from <= 64) values = read(from, to - from);
          printf("R");
          for (uint32_t v : values) printf(" %u", v);
          printf("\n");
        }
        if (read(engine(0, FIFO_STATUS), 1)[0] >> 2 & 3) {
          read(engine(0, RX_FIFO), 1);
          sent++;
        }
        if (now > first_frame && begun == sent && begun < job.frames.size()) {
          auto &f = job.frames[begun++];
          write(f.first, f.second);
          write(engine(0, TX_FIFO), {uint32_t(f.second.size()) - job.users});
        }
        if (send_begun < to_send.size() || sending || sent < job.frames.size()) busy_at = now;
      }
      printf("D %lld %zu\n", (long long)now, sent);
      fflush(stdout);
      running = false;
      job = Job();
      to_send.clear();
    }
  }
}
