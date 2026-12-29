// The pins of host.c on the Verilator model of the board (cells.v).
#include "Vboard.h"
#include "verilated.h"
static Vboard *top;
static void clocks(int n) { while (n--) { top->clk = 1; top->eval(); top->clk = 0; top->eval(); } }
extern "C" {
void sim_open(void) { top = new Vboard; top->tck = 0; top->tms = 1; clocks(20); }
void sim_pins(int tck, int tms, int tdi) { top->tms = tms; top->tdi = tdi; top->tck = tck; top->eval(); clocks(2); }
int sim_tdo(void) { return top->tdo; }
void sim_idle(int n) { clocks(n); }
void sim_wires(unsigned drive, unsigned value) { top->drive = drive; top->value = value; top->eval(); }
}
