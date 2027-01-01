// Part of devices.h: the devices of bus.toml. Written from what the commit messages and the
// drivers say, without the data sheets, which I could not open. All times 10 times shorter,
// as the sleeps of those programs are (target.c).
constexpr int MS = 6000;        // clocks: a tenth of a millisecond

struct Cf1133 : Busy {          // the first answer comes 40 ms after the reset
  Cf1133() : Busy(0x20) { busy(40 * MS); reg[0xF4] = 6; reg[0xF5] = 12; reg[0xF6] = 20; reg[0xF0] = 1; reg[0x04] = 0x11; }
};

struct Fxas21002 : Busy {       // after a reset nobody answers for a while. The reset bit clears itself
  Fxas21002() : Busy(0x20) { reg[0x0C] = 0xD7; }
  void set(int r, uint8_t b) override {
    if (r == 0x13 && b & 0x40) { memset(reg, 0, sizeof reg); reg[0x0C] = 0xD7; busy(48 * MS); }
    else if (r != 0x0C) reg[r] = b;
  }
};

struct Hdc302x : Busy {         // a command of two bytes, and a result with checksums
  uint8_t high = 0, answer[6] = {};
  Hdc302x() : Busy(0x44) {}
  void pair(int at, uint16_t v) {
    answer[at] = v >> 8, answer[at + 1] = v;
    answer[at + 2] = Dht20::crc(answer + at, 2);
  }
  void write(int n, uint8_t b) override {
    if (n == 0) high = b;
    if (n != 1) return;
    if (high == 0x24) { pair(0, 0x6666 + (seeded(3) & 0xFF)), pair(3, 0x7333 + (seeded(4) & 0xFF)); busy(12 * MS); }
    else if (high == 0x36) pair(0, 0x3041), pair(3, 0);
    else if (high == 0x37) pair(0, 0x3000), pair(3, 0);
    else pair(0, 0), pair(3, 0);
  }
  uint8_t read(int n) override { return answer[n % 6]; }
};

struct Ltc2451 : Busy {         // every access starts a conversion of 1/60 s
  int n = 0;
  Ltc2451() : Busy(0x14) {}
  void begin(bool) override { busy(17 * MS); }
  void write(int, uint8_t) override {}
  uint8_t read(int k) override { return k & 1 ? seeded(5, n++) : 0x80; }
};

inline Model *make_busy(const std::string &name) {
  if (name == "cf1133") return new Cf1133;
  if (name == "fxas21002") return new Fxas21002;
  if (name == "hdc302x") return new Hdc302x;
  if (name == "ltc2451") return new Ltc2451;
  return nullptr;
}
