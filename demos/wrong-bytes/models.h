// The devices of demos/wrong-bytes. They were written from general knowledge of
// the parts, after reading the drivers, and with no data sheet at hand: README.md,
// "Limits". They never send a wrong byte: the bench changes bytes on the wire,
// never in here. The same classes answer the simulated wire (harness.cpp)
// and the replay on this computer (replay.cpp).
//
// A device that needs time for a measurement says "busy" when it is asked for
// the first time, and "ready" from the second time on. Until then its data
// registers hold the measurement before. Each measurement that the driver starts
// gives a slightly different value, so an old value cannot pass for a new one.
//
// `settings` is everything the driver has set in the device and that stays.
#pragma once

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <initializer_list>
#include <string>

#include "../breakpoints/devices.h"

struct Model : Device {
  using Device::Device;
  virtual std::string settings() { return ""; }
  static std::string hex(std::initializer_list<int> values) {
    std::string out;
    char text[8];
    for (int v : values) { snprintf(text, 8, "%s%x", out.empty() ? "" : " ", v); out += text; }
    return out;
  }
};

// The time a measurement takes, counted in questions
struct Wait {
  int left = 0;
  bool running = false;
  void start() { left = 1, running = true; }
  void stop() { running = false; }
  bool busy() { return running && left; }
  // The device is asked. True: the measurement is complete now
  bool asked() {
    if (!running) return false;
    if (left) { left--; return false; }
    running = false;
    return true;
  }
};

// A register pointer that counts up, over bytes
struct Registers : Model {
  int ptr = 0;
  using Model::Model;
  virtual uint8_t get(int reg) = 0;
  virtual void set(int reg, uint8_t b) = 0;
  void write(int n, uint8_t b) override { if (n == 0) ptr = b; else set(ptr++ & 0xFF, b); }
  uint8_t read(int) override { return get(ptr++ & 0xFF); }
};

// 16-bit registers. The pointer names a register, and a read gives its two
// bytes, then those of the next one (MAX17262), or the same again (INA219).
struct Words : Model {
  uint16_t reg[256] = {};
  int ptr = 0;
  bool big, next;
  uint8_t half = 0;
  uint16_t now = 0;
  Words(uint8_t a, bool big_, bool next_) : Model(a), big(big_), next(next_) {}
  virtual uint16_t get(int r) { return reg[r]; }
  virtual void set(int r, uint16_t v) { reg[r] = v; }
  void write(int n, uint8_t b) override {
    if (n == 0) ptr = b;
    else if (n & 1) half = b;
    else {
      set(ptr, big ? half << 8 | b : b << 8 | half);
      if (next) ptr = (ptr + 1) & 0xFF;
    }
  }
  uint8_t read(int n) override {
    if (!(n & 1)) now = get(ptr);
    else if (next) ptr = (ptr + 1) & 0xFF;
    return (n & 1) == big ? now & 0xFF : now >> 8;
  }
};

// TI INA219. 0.1 ohm, 1.234 A, 12 V.
struct Ina219 : Words {
  enum { CONFIG, SHUNT, BUS, POWER, CURRENT, CALIBRATION };
  Wait wait;
  bool ready = false;
  int count = -1;
  int32_t shunt = 0, bus = 0;           // the last measurement
  Ina219() : Words(0x40, true, false) { reset(); }
  void reset() { reg[CONFIG] = 0x399F; reg[CALIBRATION] = 0; ready = false; wait.start(); }
  static int bits(int adc) { return adc & 8 ? 0 : 3 - (adc & 3); }
  void measure() {
    int c = reg[CONFIG], limit = 4000 << (c >> 11 & 3);                 // PGA range
    int32_t s = 12340 + 100 * (count & 7), b = 3000 + 5 * (count & 7);
    if (s > limit) s = limit;
    if (b > (c >> 13 & 1 ? 8000 : 4000)) b = c >> 13 & 1 ? 8000 : 4000;
    if (c & 1) shunt = s >> bits(c >> 3 & 15) << bits(c >> 3 & 15);
    if (c & 2) bus = b >> bits(c >> 7 & 15) << bits(c >> 7 & 15);
    ready = true;
  }
  uint16_t get(int r) override {
    int32_t current = shunt * int32_t(reg[CALIBRATION]) / 4096;
    switch (r) {
      case SHUNT: return shunt;
      case BUS:
        if (wait.asked()) measure();
        return bus << 3 | ready << 1;
      case CURRENT: return current;
      case POWER:
        ready = false;
        if (reg[CONFIG] & 4 && !wait.running) wait.start();             // continuous
        return current * bus / 5000;
      default: return reg[r & 7];
    }
  }
  void set(int r, uint16_t v) override {
    if (r == CALIBRATION) reg[r] = v & 0xFFFE;
    if (r != CONFIG) return;
    if (v >> 15) {                      // RST: "all registers to default values"
      if (count >= 0) count++;
      reset();
      return;
    }
    if (reg[CALIBRATION] || count >= 0) count++;
    reg[CONFIG] = v;
    ready = false;
    if (v & 3) wait.start(); else wait.stop();
  }
  std::string settings() override { return hex({reg[CONFIG], reg[CALIBRATION]}); }
};

// HopeRF TH02. 25.5 degrees, 45 %RH.
struct Th02 : Registers {
  uint8_t config = 0, high = 0, low = 0;
  Wait wait;
  int count = -1;                       // a temperature and a humidity each
  Th02() : Registers(0x40) {}
  uint8_t get(int r) override {
    switch (r) {
      case 0x00: {                      // /RDY
        bool was = wait.busy();
        if (wait.asked()) {
          int t = (2416 + 8 * (count & 7)) << 2, h = (1104 + 4 * (count & 7)) << 4;
          int v = config & 0x10 ? t : h;
          high = v >> 8, low = v;
        }
        return was;
      }
      case 0x01: return high;
      case 0x02: return low;
      case 0x03: return config;
      case 0x11: return 0x50;
      default: return 0;
    }
  }
  void set(int r, uint8_t b) override {
    if (r != 3) return;
    config = b & 0x31;
    if (b & 1) { count += b >> 4 & 1; wait.start(); }
  }
  std::string settings() override { return hex({config & 0x20}); }
};

// ScioSense ENS210. 21.5 degrees, 40 %RH.
struct Ens210 : Registers {
  uint8_t run = 0, single = 0;
  bool low_power = true;
  Wait wait;
  int count = -1;
  uint32_t t = 0, h = 0;                // value, valid bit, CRC-7
  Ens210() : Registers(0x43) {}
  static uint32_t pack(uint16_t v) {
    uint32_t data = 1u << 16 | v, crc = 0;
    for (int i = 16; i >= 0; i--) {
      uint32_t top = (crc >> 6 ^ data >> i) & 1;
      crc = (crc << 1 & 0x7F) ^ (top ? 0x09 : 0);
    }
    return (crc ^ 0x7F) << 17 | data;
  }
  void measure(int which) {
    int n = which == run ? 0 : count & 7;       // continuous: always the same
    if (which & 1) t = pack(int((21.5 + 273.15) * 64) + 16 * n);
    if (which & 2) h = pack(40 * 512 + 128 * n);
  }
  uint8_t get(int r) override {
    if (r == 0x30 && run) measure(run);
    switch (r) {
      case 0x00: return 0x10;
      case 0x01: return 0x02;
      case 0x10: return low_power;
      case 0x11: return !low_power || run || wait.running;
      case 0x21: return run;
      case 0x22: {
        bool was = wait.busy();
        if (wait.asked()) measure(single);
        return run | (was ? single : 0);
      }
      case 0x24: return run | (wait.running ? single : 0);
      case 0x30: case 0x31: case 0x32: return t >> 8 * (r - 0x30);
      case 0x33: case 0x34: case 0x35: return h >> 8 * (r - 0x33);
      default: return 0;
    }
  }
  void set(int r, uint8_t b) override {
    if (r == 0x10) {
      if (b & 0x80) { run = single = 0; wait.stop(); low_power = true; }
      else low_power = b & 1;
    } else if (r == 0x21) run = b & 3;
    else if (r == 0x22 && (b & 3 & ~run)) { single = b & 3 & ~run; count++; wait.start(); }
  }
  std::string settings() override { return hex({run, low_power}); }
};

// Bosch BMP180. The table and the first measurement are the well-known example of
// its data sheet: 15.0 degrees and 69,964 Pa.
struct Bmp180 : Registers {
  uint8_t control = 0;
  uint32_t out = 0x800000;
  Wait wait;
  int count = -1;                       // a temperature and a pressure each
  Bmp180() : Registers(0x77) {}
  uint8_t get(int r) override {
    static const int16_t table[11] = {408, -72, -14383, 32741, 32757, 23153, 6190, 4, -32768, -8711, 2868};
    if (r >= 0xAA && r <= 0xBF) return uint16_t(table[(r - 0xAA) / 2]) >> (r & 1 ? 0 : 8);
    switch (r) {
      case 0xD0: return 0x55;
      case 0xF4:
        if (wait.asked()) {
          int n = count & 7;
          control &= ~0x20;
          if ((control & 0x1F) == 0x0E) out = uint32_t(27898 + 40 * n) << 8;
          else out = uint32_t(23843 + 30 * n) << 8;     // oversampling 0
        }
        return control;
      case 0xF6: return out >> 16;
      case 0xF7: return out >> 8;
      case 0xF8: return out;
      default: return 0;
    }
  }
  void set(int r, uint8_t b) override {
    if (r == 0xF4) {
      control = b;
      count += (b & 0x1F) == 0x0E;
      if (b >> 5 & 1) wait.start(); else wait.stop();
    }
    if (r == 0xE0 && b == 0xB6) { control = 0; wait.stop(); out = 0x800000; }
  }
};

// Aosong DHT20. 25 degrees, 45 %RH. The first byte is a command, and a read
// without one gives the last measurement.
struct Dht20 : Model {
  uint8_t command = 0, frame[7] = {0x18}, setting[8][3] = {};
  Dht20() : Model(0x38) { for (int r : {0x1B, 0x1C, 0x1E}) setting[r & 7][1] = 8, setting[r & 7][2] = r; }
  int count = 0;
  static uint8_t crc(const uint8_t *p, int n) {
    uint8_t c = 0xFF;
    while (n--) {
      c ^= *p++;
      for (int i = 0; i < 8; i++) c = c << 1 ^ (c & 0x80 ? 0x31 : 0);
    }
    return c;
  }
  void begin(bool read) override { if (!read) command = 0; }
  void write(int n, uint8_t b) override {
    if (n == 0) command = b;
    else if (command >> 4 == 0xB && n < 3) setting[command & 7][n] = b;     // 0xB0 | register
    if (command == 0xAC && n == 2) {
      uint32_t h = 471859 + 4096 * (count & 7), t = 393216 + 2048 * (count & 7);
      count++;
      uint8_t f[7] = {0x1C, uint8_t(h >> 12), uint8_t(h >> 4), uint8_t(h << 4 | t >> 16),
                      uint8_t(t >> 8), uint8_t(t)};
      f[6] = crc(f, 6);
      memcpy(frame, f, 7);
    }
  }
  uint8_t read(int n) override {
    if (command == 0x71) return 0x18 | 0x04;
    if (command == 0x1B || command == 0x1C || command == 0x1E) return n < 3 ? setting[command & 7][n] : 0xFF;
    return n < 7 ? frame[n] : 0xFF;
  }
  std::string settings() override {
    return hex({setting[3][1], setting[3][2], setting[4][1], setting[4][2], setting[6][1], setting[6][2]});
  }
};

// Maxim MAX17262, just after power-on. A cell of 3000 mAh at 3.9 V.
struct Max17262 : Words {
  int starting = 1, refresh = 0;
  Max17262() : Words(0x36, false, true) {
    reg[0x00] = 0x0002;                 // Status.POR
    reg[0x05] = 1800; reg[0x06] = 60 * 256; reg[0x08] = 25 * 256 + 128; reg[0x09] = 49920;
    const char *current = getenv("CURRENT");             // in steps of 156.25 uA. beside.py
    reg[0x0B] = current ? atoi(current) : -1280; reg[0x10] = 2950; reg[0x11] = 5760; reg[0x17] = 1234;
    reg[0x20] = 0xFFFF; reg[0x4D] = 0xFFFF - 700; reg[0xBA] = 0x870C;
    reg[0x18] = 3000; reg[0x1E] = 0x0640; reg[0x3A] = 0xA561; reg[0xDB] = 0x0400;   // defaults
  }
  uint16_t get(int r) override {
    if (r == 0x3D) return starting ? starting--, 1 : 0;                 // FStat.DNR
    if (r == 0xDB) return refresh ? refresh--, reg[r] : reg[r] & 0x7FFF;
    return reg[r];
  }
  void set(int r, uint16_t v) override {
    reg[r] = v;
    if (r == 0xDB && v >> 15) refresh = 1;
  }
  std::string settings() override {
    return hex({reg[0x00], reg[0x18], reg[0x1E], reg[0x3A], reg[0xBA], reg[0xDB] & 0x7FFF});
  }
};

// Plantower PMSA003I
struct Pmsa003i : Model {
  uint8_t frame[32];
  int ptr = 0, count = 0;
  Pmsa003i() : Model(0x12) {}
  void write(int n, uint8_t b) override { if (n == 0) ptr = b; }
  uint8_t read(int n) override {
    if (n == 0) {
      static const uint16_t values[13] = {12, 270, 31, 11, 265, 29, 1830, 540, 96, 14, 6, 3, 0x9700};
      uint16_t sum = 0;
      auto put = [&](int at, uint16_t v) { frame[at] = v >> 8, frame[at + 1] = v; };
      put(0, 0x424D);
      put(2, 28);
      for (int i = 0; i < 13; i++) put(4 + 2 * i, values[i] + (i < 12 ? count & 7 : 0));
      for (int i = 0; i < 30; i++) sum += frame[i];
      put(30, sum);
      count++;
    }
    return frame[ptr++ & 31];
  }
  void begin(bool read) override { if (read) return; ptr = 0; }
};

// TI bq27Z746. The numbers in its standard registers, least byte first.
struct Bq27z746 : Registers {
  uint8_t reg[256] = {};
  Bq27z746() : Registers(0x55) {
    static const uint16_t words[][2] = {{0x06, 2981}, {0x08, 3900}, {0x0C, uint16_t(-215)}, {0x10, 1800},
                                        {0x12, 2950}, {0x2A, 12}, {0x2C, 61}};
    for (auto &w : words) reg[w[0]] = w[1], reg[w[0] + 1] = w[1] >> 8;
  }
  uint8_t get(int r) override { return reg[r]; }
  void set(int, uint8_t) override {}
};

inline Model *make_device(const std::string &name) {
  if (name == "ina219") return new Ina219;
  if (name == "th02") return new Th02;
  if (name == "ens210") return new Ens210;
  if (name == "bmp180") return new Bmp180;
  if (name == "dht20") return new Dht20;
  if (name == "max17262") return new Max17262;
  if (name == "pmsa003i") return new Pmsa003i;
  if (name == "bq27z746") return new Bq27z746;
  return nullptr;
}
