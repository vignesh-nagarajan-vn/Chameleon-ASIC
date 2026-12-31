// The way from this computer to the registers of top.v: the JTAG pins of the FPGA, scans with a CRC, and
// commands. On the Raspberry Pi the pins are moved through /dev/gpiomem0, as fpga/acorn/host.c does it. With
// -DSIM they are those of the Verilator model.
#pragma once

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <ctime>

static double now() {
  timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return t.tv_sec + t.tv_nsec * 1e-9;
}

#ifdef SIM
#include "Vboard.h"
#include "verilated.h"
static Vboard *model;
static uint64_t sim_time = 0;                           // clocks of the chip
static void each_clock(unsigned wires);                 // the recorder, witness.h
static void clocks(int n) {
  while (n-- > 0) {
    model->clk = 1;
    model->eval();
    model->clk = 0;
    model->eval();
    sim_time++;
    each_clock(model->w);
  }
}
// How many clocks a scan takes more than its edges. A board is slower than this model: SLOW=5000 is about
// the time of a Raspberry Pi, where it has to ask over PCI Express for every bit
static int scan_extra = getenv("SLOW") ? atoi(getenv("SLOW")) : 0;
static int tms_ = 1, tdi_ = 0;
static void jtag_pins(int tck, int tms, int tdi) {
  model->tms = tms_ = tms;
  model->tdi = tdi_ = tdi;
  model->tck = tck;
  model->eval();
  clocks(2);
}
static void jtag_rise() { jtag_pins(1, tms_, tdi_); }
static int jtag_tdo() { return model->tdo; }
static void open_pins() {
  model = new Vboard;
  model->tms = 1;
  clocks(20);
}
static void close_pins() {}
#else
#include <fcntl.h>
#include <sys/file.h>
#include <sys/mman.h>
#include <unistd.h>
enum { P_TMS = 8, P_TDO = 9, P_TDI = 10, P_TCK = 11 };
static volatile uint32_t *gpio, *rio;
static uint32_t shadow;
static int slow = getenv("SLOW") ? atoi(getenv("SLOW")) : 1;
static const uint32_t MASK = 1u << P_TMS | 1u << P_TDI | 1u << P_TCK;
static void jtag_out(uint32_t v) {
  rio[0x1000 / 4] = shadow ^ v;  // the XOR alias: other pins keep their level
  shadow = v;
  for (int k = 0; k < slow; k++) rio[0x1000 / 4] = 0;
}
static void jtag_pins(int tck, int tms, int tdi) {
  jtag_out((uint32_t)tck << P_TCK | (uint32_t)tms << P_TMS | (uint32_t)tdi << P_TDI);
}
static void jtag_rise() { jtag_out(shadow | 1u << P_TCK); }
static int jtag_tdo() { return rio[0x08 / 4] >> P_TDO & 1; }
static void open_pins() {
  int fd = open("/dev/gpiomem0", O_RDWR | O_SYNC);
  if (fd < 0) { perror("/dev/gpiomem0"); exit(1); }
  // The run before may still be writing its recording. load.sh and chamhost take the same lock
  for (double end = now() + 20; flock(fd, LOCK_EX | LOCK_NB); usleep(50000))
    if (now() > end) { fprintf(stderr, "the JTAG pins are in use by another program\n"); exit(1); }
  gpio = (volatile uint32_t *)mmap(nullptr, 0x30000, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
  if (gpio == MAP_FAILED) { perror("mmap"); exit(1); }
  rio = gpio + 0x10000 / 4;
  rio[0x3000 / 4] = MASK;                    // low
  rio[0x2004 / 4] = MASK;                    // outputs
  rio[0x3004 / 4] = 1u << P_TDO;
  for (int p = 8; p <= 11; p++) {
    gpio[(0x20000 + 4 + 4 * p) / 4] = 0x56;  // input on, 4 mA, Schmitt trigger, pull-down
    gpio[(8 * p + 4) / 4] = 0x85;            // function 5: these registers
  }
}
static void close_pins() { rio[0x3004 / 4] = MASK; }  // inputs again
#endif

static int bit(int tms, int tdi, int want) {
  int v = 0;
  jtag_pins(0, tms, tdi);
  if (want) v = jtag_tdo();
  jtag_rise();
  return v;
}
static void walk(const char *tms) { for (; *tms; tms++) bit(*tms - '0', 0, 0); }

static uint8_t crc8(uint64_t v) {  // of 56 bits, first bit first
  uint8_t c = 0xff;
  for (int k = 0; k < 56; k++) c = c << 1 ^ ((v >> k & 1) ^ c >> 7 ? 7 : 0);
  return c;
}
static uint64_t sealed(uint64_t v) {  // the CRC goes last, its highest bit first
  uint8_t c = crc8(v);
  for (int k = 0; k < 8; k++) v |= (uint64_t)(c >> (7 - k) & 1) << (56 + k);
  return v;
}

// A planted fault: one bit of every LINK_ERRORS-th scan is wrong, on the way there or back
static uint32_t link_errors = getenv("LINK_ERRORS") ? atoi(getenv("LINK_ERRORS")) : 0;
static uint64_t scans = 0, bad_answers = 0, repeats = 0, planted = 0;

static uint64_t scan(uint64_t out, bool want) {
  uint64_t in = 0, spoil = 0;
  scans++;
  if (link_errors && rand() % link_errors == 0) spoil = 1ull << rand() % 64, planted++;
  bool there = rand() & 1;
  if (there) out ^= spoil;
  walk("100");
  for (int k = 0; k < 64; k++) in |= (uint64_t)bit(k == 63, out >> k & 1, want) << k;
  walk("1000000");
#ifdef SIM
  clocks(scan_extra);
#endif
  return there ? in : in ^ spoil;
}

static bool irq = false;      // the interrupt of the chip, as of the last scan that came back
static int number = -1;       // of the last command

struct Reply { uint8_t number; bool done; uint32_t data; int refused; };

static Reply ask() {
  static const uint64_t NOTHING = sealed(0);
  for (int k = 0; k < 1000; k++) {
    uint64_t v = scan(NOTHING, true);
    if (sealed(v & ~0ull >> 8) == v) {
      irq = v >> 40 & 1;
      return {(uint8_t)(v & 15), (bool)(v >> 4 & 1), (uint32_t)(v >> 8), (int)(v >> 48 & 255)};
    }
    bad_answers++;
  }
  fprintf(stderr, "no answer from the FPGA over JTAG\n");
  exit(1);
}

enum { WRITE_CHIP = 1, READ_CHIP, WRITE, READ_ };
static uint32_t command(int op, uint16_t address, uint32_t data = 0) {
  if (number < 0) number = ask().number;
  number = (number + 1) & 15;
  uint64_t out = sealed((uint64_t)data << 24 | (uint64_t)address << 8 | (uint64_t)number << 4 | op);
  for (int k = 0; k < 1000; k++) {
    if (k) repeats++;
    scan(out, false);
    Reply r = ask();
    while (r.number == number && !r.done) r = ask();
    if (r.number == number) return r.data;
  }
  fprintf(stderr, "the FPGA takes no command\n");
  exit(1);
}
static void put_register(int n, uint32_t v) { command(WRITE, n, v); }
static uint32_t get_register(int n) { return command(READ_, n); }

// Registers of top.v
enum { ID = 0, CTRL = 1, TICKS = 2, TCKS = 3, EDGES = 4, PINS = 8 };
enum { CONF = 2, TURNS = 4, FILL = 8, TEST = 10 };
enum { HOLD_CHIP = 1, HOLD_SOC = 2, HOLD_DEVICE = 4, DRIVE = 8, CLASH = 128, TESTING = 64 };
static const uint32_t MAGIC = 0x43484433;

static void open_board() {
  open_pins();
  walk("111110");
  walk("1100");  // USER1 of the Artix-7
  for (int k = 0; k < 6; k++) bit(k == 5, 2 >> k & 1, 0);
  walk("10");
  uint32_t id = get_register(ID);
  if (id != MAGIC) { fprintf(stderr, "no debugger build in this FPGA: %08x\n", id); exit(1); }
}
