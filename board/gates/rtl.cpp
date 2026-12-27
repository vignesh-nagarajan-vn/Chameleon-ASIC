// The RTL behind the same pins, for choose.py: rtl POWER... < pipe. Each argument is the seed
// of the random registers at power-up of one run. In, for each run: the number of records, then the records
// of cover.cpp. Out: one 32-bit word for each record in which somebody looks.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>

#include "Vtop.h"
#include "verilated.h"

int main(int argc, char **argv) {
  struct Record { uint32_t clocks, in, look; };
  uint32_t head[2];                                   // the seed, and how many records
  while (fread(head, 4, 2, stdin) == 2) {
    std::vector<Record> test(head[1]);
    if (fread(test.data(), sizeof(Record), head[1], stdin) != head[1]) return 1;
    VerilatedContext context;
    context.randReset(2);
    context.randSeed(head[0]);
    Vtop top(&context);
    top.ena = 1;
    for (const Record &r : test) {
      top.ui_in = r.in, top.rst_n = r.in >> 16 & 1;
      auto pads = [&] { return uint8_t((top.uio_out & top.uio_oe) | (r.in >> 8 & ~top.uio_oe)); };
      for (uint32_t c = 0; c < r.clocks; c++) {
        top.uio_in = pads();
        top.clk = 0, top.eval();
        top.clk = 1, top.eval();
      }
      if (r.look) {
        const uint32_t word = (top.uo_out | pads() << 8) & r.look;
        fwrite(&word, 4, 1, stdout);
      }
    }
    fflush(stdout);
  }
}
