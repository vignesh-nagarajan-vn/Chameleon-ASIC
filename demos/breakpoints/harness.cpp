// The board around the chip, for demos/breakpoints: two I2C buses.
//
//   upstream    a bus controller, driven by the Linux guest's transfers
//   chip        uio[1:0] upstream SDA and SCL, uio[3:2] downstream
//   downstream  an LM75 temperature sensor at 0x48, a 24C02 EEPROM at 0x50
//
// The Verilator model is the chip's top module. This file moves pins only: a
// line is high unless somebody pulls it low. The controller and the devices
// are written from the I2C specification and the two data sheets and know
// nothing about the chip.
//
// Commands on stdin, one answer line each. Every answer starts with
// "CLOCKS IRQ BUSY".
//   i N                run N clocks
//   s HEX              one host SPI frame; answers with the MISO bytes
//   x ADDR SPEC...     start a transfer: wHEX writes bytes, rN reads N
//   r                  the result of the last transfer: "ok HEX" or "nak"
//   t MILLIDEGREES     set the temperature
//   w RISE NOISE WIDTH GAP HOLD SEED
//                      bad wires (wires.py): rise time from 30 to 70 % in
//                      clocks, noise in parts of the supply (one sigma), and
//                      spikes of WIDTH clocks, on average GAP clocks apart on
//                      each line. The controller holds SDA for HOLD clocks
//                      after SCL falls. Without it every edge is ideal.
// Changes on the four lines go to the file argv[1] as "CLOCK LINES".

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <deque>
#include <iostream>
#include <random>
#include <sstream>
#include <string>
#include <vector>

#include "Vtt_um_vignesh_nagarajan_vn_chameleon.h"
#include "verilated.h"

static Vtt_um_vignesh_nagarajan_vn_chameleon *top;
static uint64_t clocks = 0;
static FILE *wave;

struct Pull { bool scl = false, sda = false; };

// The bus controller: a list of steps, each a pull on both lines for a time.
static const int HALF = 300;                // 100 kHz at 60 MHz
struct Step {
  bool scl_low, sda_low;
  int clocks;                               // counted once SCL is really high
  enum { NONE, BIT, ACK } sample;           // SDA, at the end of the step
  bool keep = false;                        // SDA stays as it was
};

struct Controller {
  std::deque<Step> todo;
  Pull pull;
  int left = -1;
  bool busy = false, nak = false;
  int hold = 0;                             // SDA hold time after SCL falls
  std::vector<uint8_t> got;
  int bits = 0, value = 0;

  void bit(bool low, int sample) {
    if (hold) todo.push_back({true, false, hold, Step::NONE, true});
    todo.push_back({true, low, HALF - hold, Step::NONE});
    todo.push_back({false, low, HALF / 2, (decltype(Step::sample))sample});
    todo.push_back({false, low, HALF / 2, Step::NONE});
  }
  void byte(uint8_t b) {
    for (int k = 7; k >= 0; k--) bit(!(b >> k & 1), Step::NONE);
    bit(false, Step::ACK);
  }
  void start(uint8_t address) {             // also a repeated START
    if (busy) todo.push_back({true, false, HALF, Step::NONE});
    todo.push_back({false, false, HALF, Step::NONE});
    todo.push_back({false, true, HALF, Step::NONE});
    busy = true;
    byte(address);
  }
  void read(int n) {
    for (int i = 0; i < n; i++) {
      for (int k = 0; k < 8; k++) bit(false, Step::BIT);
      bit(i < n - 1, Step::NONE);
    }
  }
  void stop() {
    todo.push_back({true, true, HALF, Step::NONE});
    todo.push_back({false, true, HALF, Step::NONE});
    todo.push_back({false, false, HALF, Step::NONE});
  }
  void clock(bool scl, bool sda) {
    if (todo.empty()) return;
    Step s = todo.front();
    if (left < 0) {
      pull = {s.scl_low, s.keep ? pull.sda : s.sda_low};
      left = s.clocks;
      return;
    }
    if (!s.scl_low && !scl) return;         // stretched
    if (--left > 0) return;
    left = -1;
    todo.pop_front();
    if (s.sample == Step::BIT) {
      value = value << 1 | sda;
      if (++bits == 8) { got.push_back(value); bits = value = 0; }
    } else if (s.sample == Step::ACK && sda) {
      nak = true;
      todo.clear();
      todo.push_back({false, false, HALF / 2, Step::NONE});
      stop();
    }
    if (todo.empty()) busy = false;
  }
};

// A target with a register pointer. Devices differ in what a byte means.
struct Device {
  uint8_t address;
  explicit Device(uint8_t a) : address(a) {}
  virtual ~Device() {}
  virtual void begin(bool) {}
  virtual void write(int n, uint8_t b) = 0; // n-th byte after the address
  virtual uint8_t read(int n) = 0;
  Pull pull;

  void clock(bool scl, bool sda) {
    bool pscl = scl_, psda = sda_;
    scl_ = scl; sda_ = sda;
    if (pscl && scl && psda != sda) {       // START or STOP
      pull.sda = false;
      state = sda ? IDLE : ADDRESS;
      count = shift = 0;
      return;
    }
    if (state == IDLE) return;
    if (!pscl && scl) {
      if (count < 8) shift = (shift << 1 | sda) & 0xFF;
      else nack = sda;
      count++;
    } else if (pscl && !scl) {
      fall();
    }
  }

 private:
  enum { IDLE, ADDRESS, WRITE, READ } state = IDLE;
  bool scl_ = true, sda_ = true, nack = false, fresh = false;
  int count = 0, shift = 0, n = 0;
  uint8_t out = 0;

  void fall() {
    if (count == 8) {
      if (state == ADDRESS) {
        if (shift >> 1 != address) { state = IDLE; return; }
        state = shift & 1 ? READ : WRITE;
        begin(shift & 1);
        n = 0;
        fresh = true;
        pull.sda = true;
      } else if (state == WRITE) {
        write(n++, shift);
        pull.sda = true;
      } else {
        pull.sda = false;                   // the controller's ACK
      }
    } else if (count == 9) {
      count = shift = 0;
      pull.sda = false;
      if (state == READ) {
        if (!fresh && nack) { state = IDLE; return; }
        fresh = false;
        out = read(n++);
        pull.sda = !(out >> 7 & 1);
      }
    } else if (state == READ && count) {
      pull.sda = !(out >> (7 - count) & 1);
    }
  }
};

struct Lm75 : Device {                      // four registers, 2 bytes each
  uint8_t reg[4][2] = {{21, 0}, {0, 0}, {75, 0}, {80, 0}};
  int ptr = 0;
  Lm75() : Device(0x48) {}
  void write(int n, uint8_t b) override {
    if (n == 0) ptr = b & 3;
    else if (n <= 2 && ptr) reg[ptr][n - 1] = b;
  }
  uint8_t read(int n) override { return reg[ptr][ptr == 1 ? 0 : n & 1]; }
};

struct Eeprom : Device {                    // 256 bytes, pages of 8
  uint8_t mem[256], ptr = 0;
  Eeprom() : Device(0x50) { for (auto &b : mem) b = 0xFF; }
  void write(int n, uint8_t b) override {
    if (n == 0) { ptr = b; return; }
    mem[ptr] = b;
    ptr = (ptr & 0xF8) | ((ptr + 1) & 7);
  }
  uint8_t read(int) override { return mem[ptr++]; }
};

static Controller controller;
static Lm75 lm75;
static Eeprom eeprom;
static int last_lines = -1;

// Four open-drain lines with a pull-up and a capacitance. The controller and
// the devices have the Schmitt inputs that I2C asks for (30 and 70 %). The chip
// gets the hard case: one threshold in the middle, plus noise and spikes.
struct Wires {
  double step = 1, noise = 0;
  int width = 0;
  double gap = 0;
  double volt[4] = {1, 1, 1, 1};
  int spike[4] = {0, 0, 0, 0};
  int seen = 15;                            // by the controller and the devices
  std::mt19937_64 rng;

  void set(double rise, double n, int w, double g, uint64_t seed) {
    step = rise > 0 ? 1 - std::exp(-std::log(7 / 3.) / rise) : 1;
    noise = n; width = w; gap = g;
    rng.seed(seed);
  }
  int clock(int released) {                 // the levels at the chip's pins
    int chip = 0;
    for (int k = 0; k < 4; k++) {
      double &v = volt[k];
      if (!(released >> k & 1)) v = 0;
      else v += (1 - v) * step;
      if (v >= .7) seen |= 1 << k;
      if (v <= .3) seen &= ~(1 << k);
      double at = v;
      if (noise > 0) at += noise * std::normal_distribution<>()(rng);
      bool high = at > .5;
      if (spike[k]) spike[k]--;
      else if (width && std::uniform_real_distribution<>()(rng) * gap < 1) spike[k] = width;
      if (spike[k]) high = !(v > .5);
      chip |= high << k;
    }
    return chip;
  }
};
static Wires wires;

static void tick() {
  int oe = top->uio_oe, bad = top->uio_out & oe & 15;
  if (bad) { fprintf(stderr, "the chip drove a line high\n"); exit(1); }
  int lines = 0;
  if (!(oe & 1 || controller.pull.scl)) lines |= 1;
  if (!(oe & 2 || controller.pull.sda)) lines |= 2;
  if (!(oe & 4)) lines |= 4;
  if (!(oe & 8 || lm75.pull.sda || eeprom.pull.sda)) lines |= 8;
  int chip = wires.clock(lines);
  lines = wires.seen;
  if (lines != last_lines) {
    fprintf(wave, "%llu %d\n", (unsigned long long)clocks, lines);
    last_lines = lines;
  }
  top->uio_in = chip;
  top->clk = 0;
  top->eval();
  top->clk = 1;
  top->eval();
  clocks++;
  controller.clock(lines & 1, lines >> 1 & 1);
  lm75.clock(lines >> 2 & 1, lines >> 3 & 1);
  eeprom.clock(lines >> 2 & 1, lines >> 3 & 1);
}

static void run(int n) { while (n--) tick(); }

// Host SPI, 5 MHz (docs/host-interface.md).
enum { MOSI = 5, SCK = 6, CS_N = 7, MISO = 7, IRQ = 6 };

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

static std::string hex(const std::vector<uint8_t> &v) {
  std::string s;
  char b[3];
  for (uint8_t x : v) { snprintf(b, 3, "%02x", x); s += b; }
  return s;
}

static std::vector<uint8_t> unhex(const std::string &s) {
  std::vector<uint8_t> v;
  for (size_t i = 0; i + 1 < s.size(); i += 2) v.push_back(std::stoi(s.substr(i, 2), nullptr, 16));
  return v;
}

int main(int argc, char **argv) {
  if (argc != 2) { fprintf(stderr, "harness WAVEFILE\n"); return 2; }
  wave = fopen(argv[1], "w");
  top = new Vtt_um_vignesh_nagarajan_vn_chameleon;
  top->ena = 1;
  top->ui_in = 1 << CS_N;
  top->rst_n = 0;
  run(10);
  top->rst_n = 1;
  run(10);
  std::string line;
  while (std::getline(std::cin, line)) {
    std::istringstream in(line);
    std::string cmd, arg, answer;
    in >> cmd;
    if (cmd == "i") {
      int n;
      in >> n;
      run(n);
    } else if (cmd == "s") {
      in >> arg;
      std::vector<uint8_t> miso;
      pin(CS_N, 0);
      run(6);
      for (uint8_t b : unhex(arg)) miso.push_back(spi_byte(b));
      run(6);
      pin(CS_N, 1);
      run(12);
      answer = hex(miso);
    } else if (cmd == "x") {
      int address;
      in >> std::hex >> address;
      controller.got.clear();
      controller.nak = false;
      controller.bits = controller.value = 0;
      while (in >> arg) {
        if (arg[0] == 'r') {
          controller.start(address << 1 | 1);
          controller.read(std::stoi(arg.substr(1)));
        } else {
          controller.start(address << 1);
          for (uint8_t b : unhex(arg.substr(1))) controller.byte(b);
        }
      }
      controller.stop();
    } else if (cmd == "r") {
      answer = controller.nak ? "nak" : "ok " + hex(controller.got);
    } else if (cmd == "t") {
      int t;
      in >> t;
      lm75.reg[0][0] = t / 1000;
      lm75.reg[0][1] = t % 1000 >= 500 ? 0x80 : 0;
    } else if (cmd == "w") {
      double rise, noise, gap;
      int width;
      uint64_t seed;
      in >> rise >> noise >> width >> gap >> controller.hold >> seed;
      wires.set(rise, noise, width, gap, seed);
    }
    printf("%llu %d %d %s\n", (unsigned long long)clocks, top->uo_out >> IRQ & 1,
           controller.busy, answer.c_str());
    fflush(stdout);
  }
  fclose(wave);
  return 0;
}
