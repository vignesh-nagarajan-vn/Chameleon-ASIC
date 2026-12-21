// G5 spike: raw Verilator speed of the Chameleon TT top (src/chameleon.v with
// the behavioral SRAM model). Clocks the chip for N cycles with the pins
// toggling at the USB low-speed bit rate, and reports clocks per second.
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include "Vtt_um_vignesh_nagarajan_vn_chameleon.h"
#include "verilated.h"

int main(int argc, char** argv) {
  Verilated::commandArgs(argc, argv);
  long n = argc > 1 ? atol(argv[1]) : 10000000;
  auto* top = new Vtt_um_vignesh_nagarajan_vn_chameleon;
  top->ena = 1; top->rst_n = 0; top->ui_in = 0; top->uio_in = 0;
  for (int i = 0; i < 20; i++) { top->clk = 0; top->eval(); top->clk = 1; top->eval(); }
  top->rst_n = 1;
  unsigned acc = 0;
  auto t0 = std::chrono::steady_clock::now();
  for (long c = 0; c < n; c++) {
    if (c % 40 == 0) top->ui_in = (top->ui_in ^ 3) & 0x1f;  // a D+/D- pair at 1.5 Mbit/s
    top->clk = 0; top->eval();
    top->clk = 1; top->eval();
    acc += top->uo_out;
  }
  double s = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
  printf("%ld clocks in %.3f s: %.2f M clocks/s (%.1fx slower than 60 MHz) [%u]\n",
         n, s, n / s / 1e6, 60e6 / (n / s), acc & 1);
  top->final();
  delete top;
  return 0;
}
