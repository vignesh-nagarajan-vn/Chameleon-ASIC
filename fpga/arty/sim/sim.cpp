// The board of cells.v with a model of its Ethernet PHY, a TI DP83848J, for host.c.
//
// The PHY has a clock of its own (PPM), an MII whose data moves LATE ns after RX_CLK rises, and the
// registers of clause 22 that the programs use. Until the link is negotiated to 10 Mbit/s the MII
// runs at 25 MHz, as in the real part, and the chip cannot follow it.
// It complains when the chip breaks a time that the PHY asks for. The numbers are those of TI's data
// sheet SNLS250E (April 2015), section 5.6. At 10 Mbit/s TXD and TX_EN have to stand still from 25 ns
// before TX_CLK falls until it rises (T2.11.2 and T2.11.3).
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <string>
#include <vector>
#include "Vboard.h"
#include "verilated.h"

static Vboard *top;
static double now = 0;                                   // ns
static const double CLOCK = 1000.0 / (getenv("MHZ") ? atof(getenv("MHZ")) : 60);
static double env(const char *n, double d) { return getenv(n) ? atof(getenv(n)) : d; }

struct Phy {
  double ppm = env("PPM", 80), late = env("LATE", 280), low = env("LOW", 0);  // of 100 to 300 ns; LOW: how much longer than 200 ns TX_CLK is low, -10 to 10
  bool up = false, ten = true;
  double link_at = -1;
  uint16_t reg[32];
  // the MII
  double next = 0;
  bool high = false;
  std::deque<int> rx;                                    // nibbles, -1: RX_DV low
  double change = -1;
  int then = 0;
  std::vector<uint8_t> tx;                               // nibbles of the frame that the chip is sending
  std::vector<std::string> got;
  double txd_moved = 0, fell = 0, rose = 0, first = 999, last = -999;  // when TXD moves, after the rise of TX_CLK
  int txd_was = 0;
  long bad_times = 0;
  void bad(const char *what) {
    if (bad_times++ < 5) fprintf(stderr, "%.0f ns: %s\n", now, what);
  }
  // MDIO
  bool mdc = false, was_reset = true;
  int ones = 0, bit = -1, drive = -1, want = -1;
  double want_at = 0, reset_end = 0, mdio_moved = 0, mdc_rose = -1e9;
  uint32_t shift = 0;
  int mdio_was = 1;

  void defaults() {
    memset(reg, 0, sizeof reg);
    reg[0] = 0x3100, reg[1] = 0x7849, reg[2] = 0x2000, reg[3] = 0x5c90, reg[4] = 0x01e1, reg[6] = 4, reg[0x19] = 0x8021;
    up = false, ten = false, link_at = now + 200e3;
    next = now + 100, high = false;
    rx.clear();
  }
  double half() { return (ten && up ? 200.0 : 20.0) * (1 + ppm * 1e-6); }
  uint16_t read(int r) {
    if (r == 1) return reg[1] | (up ? 0x24 : 0);
    if (r == 5) return up ? 0x45e1 : 0;
    if (r == 0x10) return (up ? 1 : 0) | (up && ten ? 2 : 0) | (up ? 0x14 : 0);
    return reg[r];
  }
  void write(int r, uint16_t v) {
    if (r == 0 && v & 0x8000) { defaults(); return; }
    if (r == 0) {
      if (v & 0x0200) { up = false; link_at = now + 200e3; }
      reg[0] = v & ~0x0200;
    } else if (r == 4 || r == 0x19) reg[r] = v;
  }
  void mdio_edge(int line) {                             // MDC rises
    if (now - mdio_moved < 10 && drive < 0) bad("MDIO moves at the rise of MDC");
    if (now - mdc_rose < 40) bad("MDC is too fast");
    mdc_rose = now;
    if (bit < 0) {
      if (line) ones++;
      else { if (ones >= 32) bit = 1, shift = 0; ones = 0; }
      return;
    }
    shift = shift << 1 | line;
    bit++;
    bool rd = bit >= 14 && ((shift >> (bit - 4)) & 7) == 6 && true;
    (void)rd;
    if (bit == 4) op = shift & 0xf;
    if (bit == 14) who = shift >> 5 & 31, which = shift & 31;
    if (bit >= 14 && op == 6 && who == 1) {
      int k = bit - 14;                                  // 0: this rise ends the address, Z follows
      if (k == 0) set(-1);
      else if (k == 1) set(0), value = read(which);
      else if (k <= 17) set(value >> (17 - k) & 1);
      if (k == 18) set(-1);
    }
    if (bit == 32) {
      if (op == 5 && who == 1) write(which, shift & 0xffff);
      if (!(op == 6 && who == 1)) bit = -1;
    } else if (bit == 33) bit = -1;
  }
  int op = 0, who = 0, which = 0;
  uint16_t value = 0;
  void set(int v) { want = v, want_at = now + 290, drive = v < 0 ? drive : !v; if (v < 0) want_at = now + 20; }

  void step() {
    if (!top->rstn) { was_reset = true; drive = -1; bit = -1; ones = 0; up = false; }
    else if (was_reset) { was_reset = false; defaults(); }
    if (link_at > 0 && now > link_at) {
      link_at = -1;
      up = true;
      ten = !(reg[0] & 0x1000 ? reg[4] & 0x0180 : reg[0] & 0x2000);
    }
    if (want_at > 0 && now >= want_at) drive = want, want_at = 0;
    top->phy_drives = drive >= 0;
    top->phy_mdio = drive > 0;
    if (drive >= 0 && top->chip_drives) bad("two sides drive MDIO");
    if (top->mdio != mdio_was) mdio_was = top->mdio, mdio_moved = now;
    if (top->mdc && !mdc) mdio_edge(top->mdio);
    mdc = top->mdc;

    int txd = top->tx_en << 4 | top->txd;
    if (txd != txd_was) {
      if (up && ten && ((txd | txd_was) & 16)) {
        double after = high ? now - rose : now - next;           // below 0: before the rise
        first = std::min(first, after), last = std::max(last, after);
      }
      txd_was = txd, txd_moved = now;
    }
    if (was_reset) return;
    if (change > 0 && now >= change) {
      top->rx_dv = then >= 0;
      top->rxd = then < 0 ? 0 : then;
      change = -1;
    }
    if (now >= next) {
      high = !high;
      next += half() + (up && ten ? (high ? -low : low) : 0);
      top->rx_clk = top->tx_clk = high;
      bool counts = up && ten && (txd & 16 || !tx.empty());     // TXD means nothing without TX_EN
      if (!high) {
        fell = now;
        if (counts && now - txd_moved < 25) bad("TXD moves less than 25 ns before TX_CLK falls");
        return;
      }
      rose = now;
      if (up && ten) {
        if (counts && txd_moved >= fell) bad("TXD moves while TX_CLK is low");
        if (txd & 16) tx.push_back(txd & 15);
        else if (!tx.empty()) finish();
      }
      if (rx.empty()) then = -1;
      else then = rx.front(), rx.pop_front();
      change = now + (ten && up ? late : 10);
    }
  }
  void finish() {                                        // the chip ended a frame
    size_t k = 0;
    while (k < tx.size() && tx[k] == 5) k++;
    std::string s;
    if (k >= tx.size() || tx[k] != 13) s = "no-sfd ";
    char b[32];
    snprintf(b, sizeof b, "%.0f %zu ", now, k);
    s += b;
    for (k++; k < tx.size(); k += 2) {
      if (k + 1 == tx.size()) { s += "odd"; break; }
      snprintf(b, sizeof b, "%02x", tx[k] | tx[k + 1] << 4);
      s += b;
    }
    got.push_back(s);
    tx.clear();
  }
};
static Phy *phy;

static void clocks(int n) {
  while (n--) {
    now += CLOCK / 2;
    phy->step();
    top->clk = 1;
    top->eval();
    now += CLOCK / 2;
    phy->step();
    top->clk = 0;
    top->eval();
  }
}
extern "C" {
void sim_open(void) { top = new Vboard; phy = new Phy; top->tck = 0; top->tms = 1; clocks(20); }
void sim_pins(int tck, int tms, int tdi) { top->tms = tms; top->tdi = tdi; top->tck = tck; top->eval(); clocks(2); }
int sim_tdo(void) { return top->tdo; }
void sim_idle(int us) { clocks((int)(us * 1000.0 / CLOCK)); }
// A frame from the cable: PRE nibbles of preamble, then the SFD and the bytes, FCS and all.
void sim_frame(int pre, const char *hex, int gap) {
  if (!phy->up || !phy->ten) return;
  while (pre-- > 0) phy->rx.push_back(5);
  phy->rx.push_back(13);
  for (; hex[0] && hex[1]; hex += 2) {
    char b[3] = {hex[0], hex[1], 0};
    int v = strtol(b, NULL, 16);
    phy->rx.push_back(v & 15);
    phy->rx.push_back(v >> 4);
  }
  while (gap-- > 0) phy->rx.push_back(-1);
}
int sim_busy(void) { return !phy->rx.empty(); }
void sim_got(void) {
  for (auto &s : phy->got) printf("%s;", s.c_str());
  phy->got.clear();
}
void sim_state(void) { printf("%.0f up %d ten %d bad_times %ld txd %.0f to %.0f", now, phy->up, phy->ten, phy->bad_times, phy->first, phy->last); }
}
