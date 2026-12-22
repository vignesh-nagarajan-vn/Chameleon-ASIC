// Clocks the chip for scripts/eth10_margin.py: one ui_in value in and one
// uo_out value out per clock, nothing else. Built with Verilator.
#include <cstdint>
#include "Vtop.h"
#include "verilated.h"

extern "C" void *chip_new() { return new Vtop(new VerilatedContext); }

extern "C" void chip_run(void *chip, const uint8_t *ui, uint8_t *uo, long n, int rst_n) {
  Vtop *t = static_cast<Vtop *>(chip);
  t->ena = 1;
  t->rst_n = rst_n;
  t->uio_in = 0;
  for (long i = 0; i < n; i++) {
    t->clk = 0;
    t->ui_in = ui[i];
    t->eval();
    t->clk = 1;
    t->eval();
    uo[i] = t->uo_out;
  }
}
