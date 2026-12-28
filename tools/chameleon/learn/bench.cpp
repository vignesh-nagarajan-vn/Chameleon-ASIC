// The chip and one wire into it, for record.py. It moves pins and words and knows
// nothing else: the host is in Python and sees only what comes back over SPI.
//
//   ui[0]            the wire, edges from the job
//   ui[7:5], uo[7]   the host's SPI, 5 MHz (docs/host-interface.md)
//
// Commands on stdin, one a line:
//   S CLOCK LEVEL ...   reset the chip and set the edges of the wire. Clock 0 comes with G
//   W ADDRESS WORD...   the host writes words
//   G                   the wire begins
//   T CLOCKS            the host waits
//   R ADDRESS COUNT     the host reads words. Answer: the words
//   N                   answer: the clock, and how many edges are still to come

#include <cstdint>
#include <cstdio>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include "Vtt_um_vignesh_nagarajan_vn_chameleon.h"
#include "verilated.h"

static Vtt_um_vignesh_nagarajan_vn_chameleon *top;
static int64_t now;
static int host_pins, line;
static bool playing;
static size_t next_edge;
static std::vector<std::pair<int64_t, int>> edges;

static void run(int64_t n) {
  while (n--) {
    if (playing) {
      while (next_edge < edges.size() && edges[next_edge].first <= now) line = edges[next_edge++].second;
      now++;
    }
    top->ui_in = host_pins | line;
    top->clk = 0;
    top->eval();
    top->clk = 1;
    top->eval();
  }
}

enum { MOSI = 5, SCK = 6, CS_N = 7, MISO = 7 };
static void pin(int n, int v) { host_pins = (host_pins & ~(1 << n)) | v << n; }
static uint32_t shift(uint32_t word, int bits) {
  uint32_t in = 0;
  for (int b = bits - 1; b >= 0; b--) {
    pin(MOSI, word >> b & 1);
    run(6);
    in = in << 1 | (top->uo_out >> MISO & 1);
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
static void release() {
  run(6);
  pin(CS_N, 1);
  run(12);
}

int main() {
  top = new Vtt_um_vignesh_nagarajan_vn_chameleon;
  std::string text;
  while (std::getline(std::cin, text)) {
    std::istringstream in(text);
    std::string kind;
    in >> kind;
    if (kind == "S") {
      int64_t clock;
      int level;
      edges.clear();
      while (in >> clock >> level) edges.push_back({clock, level});
      line = edges[0].second;
      playing = false;
      now = 0;
      next_edge = 0;
      host_pins = 1 << CS_N;
      top->ena = 1;
      top->uio_in = 0;
      top->rst_n = 0;
      run(10);
      top->rst_n = 1;
      run(10);
    } else if (kind == "W") {
      int address;
      uint32_t word;
      in >> address;
      select(1, address);
      while (in >> word) shift(word, 32);
      release();
    } else if (kind == "G") {
      playing = true;
    } else if (kind == "T") {
      int64_t clocks;
      in >> clocks;
      run(clocks);
    } else if (kind == "R") {
      int address, count;
      in >> address >> count;
      select(2, address);
      shift(0, 8);
      while (count--) printf("%u ", shift(0, 32));
      release();
      printf("\n");
      fflush(stdout);
    } else if (kind == "N") {
      printf("%lld %zu\n", (long long)now, edges.size() - next_edge);
      fflush(stdout);
    }
  }
}
