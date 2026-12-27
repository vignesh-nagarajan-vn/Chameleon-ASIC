// The chip on a board with nothing but wires, fast enough for real rates.
// board.py talks to it. The pin numbers are those of test/blind_bench.py: 0 to
// 7 are uo_out, 8 to 15 the pads of uio, 16 to 20 ui_in[4:0].
//
// Commands on stdin, one answer line each, which starts with the clock:
//   i N             run N clocks
//   u PIN LEVEL N   run until a pin has a level, at most N clocks
//   s HEX           one host SPI frame at 5 MHz; answers with the MISO bytes
//   o MASK          these pads have a pull-up and are open drain
//   w FROM TO       a wire: input TO follows pin FROM one clock later. With
//                   several wires to one input, any 0 wins (open drain)
//   d PIN LEVEL     the outside drives a pin to 0 or 1, or lets go (2)
//   e PIN LEVEL AT WAIT...   drives PIN to LEVEL at clock AT, then inverts it
//                   after each WAIT. Runs in the background of the others
//   h HOST PIN LEVEL N   sets ui_in[7:5] to HOST and PIN as in `d`, runs N
//                   clocks and answers with the pins
// Every change of the pins goes to the file argv[1] as "CLOCK PINS".

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <vector>

#include "Vtt_um_vignesh_nagarajan_vn_chameleon.h"
#include "verilated.h"

static Vtt_um_vignesh_nagarajan_vn_chameleon *top;
static uint64_t clocks = 0, next_event = UINT64_MAX;
static FILE *wave;
static int ext[21], pullup = 0, fights = 0;
static uint32_t wire_from[21];  // the pins an input follows, as a mask
static bool wired = false;
static uint32_t last = UINT32_MAX;
static std::multimap<uint64_t, std::pair<int, int>> events;

static uint32_t pads() {
  int oe = top->uio_oe, drive = top->uio_out, p = 0;
  for (int k = 0; k < 8; k++) {
    int chip = oe >> k & 1 ? drive >> k & 1 : 2, out = ext[8 + k], level;
    if (pullup >> k & 1) level = chip != 0 && out != 0;
    else {
      if (chip != 2 && out != 2 && chip != out) fights++;
      level = chip != 2 ? chip : out != 2 ? out : 0;
    }
    p |= level << k;
  }
  uint32_t v = top->uo_out | p << 8;
  for (int k = 0; k < 5; k++) v |= (ext[16 + k] == 1) << (16 + k);
  return v;
}

static void tick() {
  if (clocks >= next_event) {
    while (!events.empty() && events.begin()->first <= clocks) {
      ext[events.begin()->second.first] = events.begin()->second.second;
      events.erase(events.begin());
    }
    next_event = events.empty() ? UINT64_MAX : events.begin()->first;
  }
  if (wired)
    for (int k = 8; k < 21; k++)
      if (wire_from[k]) ext[k] = (last & wire_from[k]) == wire_from[k];
  uint32_t v = pads();
  if (v != last) {
    fprintf(wave, "%llu %u\n", (unsigned long long)clocks, v);
    last = v;
    top->uio_in = v >> 8 & 255;
    top->ui_in = (top->ui_in & 0xE0) | (v >> 16 & 31);
  }
  top->clk = 0;
  top->eval();
  top->clk = 1;
  top->eval();
  clocks++;
}

static void run(uint64_t n) { while (n--) tick(); }

enum { MOSI = 5, SCK = 6, CS_N = 7, MISO = 7 };

static void pin(int n, int v) { top->ui_in = (top->ui_in & ~(1 << n)) | v << n; }

static uint8_t spi_byte(uint8_t out) {
  uint8_t in = 0;
  for (int b = 7; b >= 0; b--) {
    pin(MOSI, out >> b & 1);
    run(6);
    in = in << 1 | (top->uo_out >> MISO & 1);
    pin(SCK, 1);
    run(6);
    pin(SCK, 0);
  }
  return in;
}

int main(int argc, char **argv) {
  if (argc != 2) { fprintf(stderr, "harness WAVEFILE\n"); return 2; }
  wave = fopen(argv[1], "w");
  top = new Vtt_um_vignesh_nagarajan_vn_chameleon;
  for (int &e : ext) e = 2;
  top->ena = 1;
  top->ui_in = 1 << CS_N;
  top->rst_n = 0;
  run(10);
  top->rst_n = 1;
  run(10);
  std::string line;
  while (std::getline(std::cin, line)) {
    std::istringstream in(line);
    std::string cmd, answer;
    in >> cmd;
    if (cmd == "i") {
      uint64_t n;
      in >> n;
      run(n);
    } else if (cmd == "u") {
      int p, level;
      uint64_t n;
      in >> p >> level >> n;
      while (n-- && int(last >> p & 1) != level) tick();
      answer = int(last >> p & 1) == level ? "1" : "0";
    } else if (cmd == "s") {
      std::string arg;
      in >> arg;
      char b[3];
      pin(CS_N, 0);
      run(6);
      for (size_t i = 0; i + 1 < arg.size(); i += 2) {
        snprintf(b, 3, "%02x", spi_byte(std::stoi(arg.substr(i, 2), nullptr, 16)));
        answer += b;
      }
      run(6);
      pin(CS_N, 1);
      run(12);
    } else if (cmd == "o") {
      in >> pullup;
    } else if (cmd == "w") {
      int from, to;
      in >> from >> to;
      wire_from[to] |= 1u << from;
      wired = true;
    } else if (cmd == "d") {
      int p, level;
      in >> p >> level;
      ext[p] = level;
    } else if (cmd == "h") {
      int host, p, level;
      uint64_t n;
      in >> host >> p >> level >> n;
      top->ui_in = (top->ui_in & 31) | host << 5;
      ext[p] = level;
      run(n);
      answer = std::to_string(pads());
    } else if (cmd == "e") {
      int p, level;
      uint64_t at, wait;
      in >> p >> level >> at;
      events.insert({at, {p, level}});
      while (in >> wait) {
        at += wait;
        level ^= 1;
        events.insert({at, {p, level}});
      }
      next_event = events.begin()->first;
    }
    fflush(wave);
    printf("%llu %d %s\n", (unsigned long long)clocks, fights, answer.c_str());
    fflush(stdout);
  }
  fclose(wave);
  return 0;
}
