// The two I2C buses around the chip: every legal controller, every legal device,
// and what must hold between them. Written from NXP UM10204 rev. 7 and from
// programs/i2c_break/README.md, before the program was opened.
//
// Time goes in slots of 4 clocks (66.7 ns), the rate at which the engine looks at
// its pins. Minimum times are rounded down and maximum times up, so the set of
// allowed timings only grows. Every wait has a minimum and no maximum: a counter
// runs up to the minimum and then the party may act at any later slot.
//
// Controller (upstream): START, address, R/W, bytes, STOP, repeated START.
//   Between bytes it does what the acknowledge bit allows (3.1.6). It may also
//   break off with a START or a STOP in any clock in which it can (3.1.10 note
//   4, 3.1.16): it can move SDA only while the chip does not hold it.
// Device (downstream): acknowledges or not, sends any data, changes SDA at any
//   time up to tVD;DAT after the falling edge, and may hold SCL low for any time.
#pragma once
#include <cstring>
#include "bits.hpp"

struct Rules {                        // in slots; fast mode, UM10204 table 10
  int hold_start = 9;                 // tHD;STA 0.6 us
  int low = 19;                       // tLOW 1.3 us
  int high = 9;                       // tHIGH 0.6 us
  int setup_start = 9;                // tSU;STA 0.6 us
  int setup_stop = 9;                 // tSU;STO 0.6 us
  int setup_data = 1;                 // tSU;DAT 100 ns
  int bus_free = 19;                  // tBUF 1.3 us
  int valid = 14;                     // tVD;DAT, tVD;ACK 0.9 us, rounded up
  int rise = 0;                       // a released line rises 0..rise slots later
  bool break_off = true;              // START and STOP in the middle of a byte
  bool empty_transfer = false;        // START, then STOP at once: an "illegal format" (3.1.10)
  bool hold_clock = true;             // the device may hold SCL
};

enum Line { USCL, USDA, DSCL, DSDA };
enum Phase : uint8_t { FREE, START_HOLD, LOW, RISING, HIGH };
enum Kind : uint8_t { ADDRESS, WRITE, READ, END, NOBODY };   // what the byte of a slot is
enum Plan : uint8_t { PLAIN, TO_START, TO_STOP };
enum Token : uint8_t { NONE, T_START, T_STOP, T_BYTE, T_ACK, T_NACK };

struct Bus {                          // plain bytes, so states compare with memcmp
  // the lines as they were in the last slot
  uint8_t level[4];
  Bit sda_tag[2];                     // what the two SDA lines carry
  uint8_t waited[4];                  // slots a released line has stayed low
  // controller
  uint8_t phase, timer, kind, k, plan, want, moved, since;
  uint8_t scl, sda;                   // its drivers: 1 is released
  uint8_t reading;                    // the R/W bit of this transfer
  // device
  uint8_t d_kind, d_k, d_started, d_want, d_moved, d_timer, d_since, d_scl, d_sda, d_reading;
  // from one bus to the other
  uint8_t pending[4];                 // what the controller did and the device has not seen
  uint8_t acked;                      // the device's answer, not yet given to the controller: 0, 1, 2 none
  uint8_t edited;                     // bit 0: the byte in the chip has been changed by the host
  // the chip's own timing: slots since the last change of each line
  uint8_t steady[4];
  uint8_t held;                       // the lines that the chip pulled in the last slot
};

struct Judge {
  Rules rules;
  std::string *log = nullptr;

  void start(Bus &b) const {
    memset(&b, 0, sizeof b);
    for (int i = 0; i < 4; i++) b.level[i] = 1, b.steady[i] = 19;
    b.sda_tag[0] = b.sda_tag[1] = ONE;
    b.scl = b.sda = b.d_scl = b.d_sda = 1;
    b.phase = FREE, b.d_kind = NOBODY, b.acked = 2;
  }

  // Has the chip something to do that does not need anyone else to move first?
  bool owes(const Bus &b) const {
    if (!b.d_scl) return false;
    if (b.phase == RISING) return true;
    for (uint8_t t : b.pending) if (t && t != T_START) return true;
    return false;
  }

  // What the chip does to a line: `pull` low or not, and the tag of the bit.
  struct Drive { bool pull[4]; Bit tag[4]; };

  // One slot. `fresh` tells which tags mean a new byte from now on: bit 0 the
  // controller's, bit 1 the device's. Returns what went wrong, or null.
  const char *step(Bus &b, const Drive &chip, Choices &ch, int &fresh) const {
    fresh = 0;
    const char *bad = nullptr;
    Bus was = b;
    bad = controller(b, was, ch, fresh);
    if (bad) return bad;
    device(b, was, ch);
    // The lines: low if anyone pulls, high again after at most `rise` slots.
    bool out[4] = {!b.scl, !b.sda, !b.d_scl, !b.d_sda};
    for (int i = 0; i < 4; i++) {
      bool low = out[i] || chip.pull[i];
      if (low) b.level[i] = 0, b.waited[i] = 0;
      else if (!b.level[i]) {
        if (b.waited[i] >= rules.rise || ch.pick(2)) b.level[i] = 1, b.waited[i] = 0;
        else b.waited[i]++;
      }
      if (b.level[i] != was.level[i]) b.steady[i] = 0;
      else if (b.steady[i] < 19) b.steady[i]++;
    }
    tags(b, chip);
    if ((bad = upstream(b, was, chip))) return bad;
    if ((bad = upstream_bit(b, was, ch, fresh))) return bad;
    if ((bad = downstream(b, was, ch, fresh))) return bad;
    // A new clock may begin with SDA changing in the same slot (tHD;DAT is 0).
    settle(b, USDA, !b.sda || chip.pull[USDA]);
    settle(b, DSDA, !b.d_sda || chip.pull[DSDA]);
    tags(b, chip);
    b.held = 0;
    for (int i = 0; i < 4; i++) b.held |= uint8_t(chip.pull[i] << i);
    return nullptr;
  }

 private:
  static void settle(Bus &b, int line, bool low) {
    if (low == !b.level[line]) return;
    if (!low) return;                 // it rises from the next slot on
    b.level[line] = 0, b.steady[line] = 0, b.waited[line] = 0;
  }

  // What SDA carries: the bit of whoever has the right to it in this clock, or a
  // plain level while the line still shows something else.
  static void tags(Bus &b, const Drive &chip) {
    bool ours = (b.kind == ADDRESS || b.kind == WRITE) && b.k < 8 && b.phase >= LOW;
    bool sent = b.moved && b.plan == PLAIN && b.level[USDA] == b.want && !(b.kind == ADDRESS && b.k == 7);
    b.sda_tag[0] = carried(b.level[USDA], ours, sent, tag(CONTROLLER, b.k), chip, USDA, !b.sda);
    ours = b.d_kind == READ && b.d_k < 8;
    sent = b.d_moved && b.level[DSDA] == b.d_want;
    b.sda_tag[1] = carried(b.level[DSDA], ours, sent, tag(DEVICE, b.d_k), chip, DSDA, !b.d_sda);
  }
  static Bit carried(int level, bool ours, bool sent, Bit bit, const Drive &chip, int line, bool we_pull) {
    if (ours && !chip.pull[line]) return sent ? tag(source_of(bit), bit & 7, level) : Bit(level);
    if (!ours && !we_pull && is_tag(chip.tag[line]) && level_of(chip.tag[line]) == level)
      return chip.tag[line];
    return Bit(level);
  }

  bool push(Bus &b, uint8_t token) const {
    for (uint8_t &t : b.pending) if (!t) { t = token; return true; }
    return false;
  }
  static void pop(Bus &b) {
    memmove(b.pending, b.pending + 1, 3);
    b.pending[3] = 0;
  }

  // The controller enters a low phase and decides what this clock is for.
  void plan(Bus &b, Choices &ch, int &fresh) const {
    b.phase = LOW, b.timer = 0, b.plan = PLAIN, b.since = 0;
    if (b.k == 0 && (b.kind == ADDRESS || b.kind == WRITE)) fresh |= 1;
    bool target_drives = (b.kind == READ && b.k < 8) || (b.kind != READ && b.kind != END && b.k == 8);
    if (b.kind == END) {
      b.plan = ch.pick(2) ? TO_STOP : TO_START;
    } else if (rules.break_off) {
      int p = ch.pick(3);
      bool first = b.kind == ADDRESS && b.k == 0;
      b.plan = uint8_t(first && !rules.empty_transfer && p == TO_STOP ? PLAIN : p);
    }
    if (b.plan == TO_START) b.want = 1;
    else if (b.plan == TO_STOP) b.want = 0;
    else b.want = target_drives ? 1 : uint8_t(ch.pick(2));
    if (b.kind == ADDRESS && b.k == 7 && b.plan == PLAIN) b.reading = b.want;
    b.moved = b.want == b.sda;
    if (!b.moved && ch.act()) b.sda = b.want, b.moved = 1;    // tHD;DAT may be 0
  }

  const char *controller(Bus &b, const Bus &was, Choices &ch, int &fresh) const {
    switch (b.phase) {
      case FREE:
        if (was.level[USCL] && was.level[USDA]) {
          if (b.timer < rules.bus_free) b.timer++;
          else if (ch.act()) b.sda = 0, b.phase = START_HOLD, b.timer = 0;
        } else b.timer = 0;
        break;
      case START_HOLD:
        if (b.timer < rules.hold_start) b.timer++;
        else if (ch.act()) {
          b.scl = 0, b.kind = ADDRESS, b.k = 0;
          plan(b, ch, fresh);
        }
        break;
      case LOW:
        if (b.timer < rules.low) b.timer++;
        if (!b.moved) {
          if (ch.act()) b.sda = b.want, b.moved = 1, b.since = 0;
        } else {
          int needed = rules.setup_data + rules.rise;
          if (b.since < needed) b.since++;
          if (b.since >= needed && b.timer >= rules.low && ch.act()) b.scl = 1, b.phase = RISING;
        }
        break;
      case RISING:                    // the chip may hold SCL low for any time
        if (was.level[USCL]) b.phase = HIGH, b.timer = 1;
        break;
      case HIGH: {
        if (b.timer < rules.low) b.timer++;
        bool ours = b.kind == END || (b.kind == READ ? b.k == 8 : b.k < 8);
        if (ours && was.level[USDA] != b.sda && b.waited[USDA] == 0 && b.plan != TO_STOP)
          return "the chip holds SDA low in a clock of the controller";
        bool other_low = !was.level[USDA];
        if (b.plan == TO_START && !other_low) {
          if (b.timer >= rules.setup_start && ch.act()) b.sda = 0;
        } else if (b.plan == TO_STOP && !b.sda) {
          if (b.timer >= rules.setup_stop && ch.act()) b.sda = 1, b.since = 0;
        } else if (b.plan == TO_STOP && b.since <= rules.rise) {
          b.since++;                  // SDA is on its way up, or the chip holds it
          if (b.since > rules.rise && ours) return "the chip holds SDA low and stops a STOP";
        } else if (b.timer >= rules.high && ch.act()) {
          b.scl = 0;                  // the end of a normal clock: see upstream()
        }
        break;
      }
    }
    return nullptr;
  }

  // The device in a low phase. What it does there was chosen in device_plan().
  void device(Bus &b, const Bus &was, Choices &ch) const {
    if (was.level[DSCL]) return;
    if (b.d_timer < rules.valid) b.d_timer++;
    if (!b.d_moved) {
      bool late = b.d_scl && b.d_timer + rules.rise >= rules.valid;
      if (late || ch.act()) b.d_sda = b.d_want, b.d_moved = 1, b.d_since = 0;
    } else if (b.d_since < rules.setup_data + rules.rise) b.d_since++;
    else if (!b.d_scl && ch.act()) b.d_scl = 1;
  }

  // The device enters a low phase: what does it do with SDA, does it hold SCL?
  void device_plan(Bus &b, Choices &ch, int &fresh) const {
    b.d_timer = 0, b.d_since = 0;
    if (b.d_kind == READ && b.d_k == 0) fresh |= 2;
    bool mine = (b.d_kind == READ && b.d_k < 8) || ((b.d_kind == ADDRESS || b.d_kind == WRITE) && b.d_k == 8);
    b.d_want = mine ? uint8_t(ch.pick(2)) : 1;
    b.d_moved = b.d_want == b.d_sda;
    if (!b.d_moved && ch.act()) b.d_sda = b.d_want, b.d_moved = 1;
    if (rules.hold_clock && ch.pick(2)) b.d_scl = 0;
  }

  // What the controller's bus shows after this slot.
  const char *upstream(Bus &b, const Bus &was, const Drive &chip) const {
    bool scl = b.level[USCL], scl0 = was.level[USCL], sda = b.level[USDA], sda0 = was.level[USDA];
    if (scl0 && !scl && b.scl) return "the chip pulls the controller's SCL low while it is high";
    if (!scl0 && scl && sda != sda0) return "SDA changes as the controller's SCL rises";
    if (!scl0 && scl && was.steady[USDA] < rules.setup_data) return "SDA is late before the controller's SCL";
    if (scl0 && scl && b.sda && was.sda && chip.pull[USDA] != (was.held >> USDA & 1))
      return "the chip moves SDA while the controller's SCL is high";
    if (scl0 && scl && sda != sda0) {
      bool by_controller = b.sda != was.sda || was.waited[USDA];
      if (!by_controller) return sda ? "the chip makes a STOP for the controller" : "the chip makes a START for the controller";
      if (b.phase == HIGH && b.kind != END && b.kind != READ && b.k == 8) {
        // In the ninth clock this can only happen when nobody acknowledged.
        if (b.acked != 1) return "the controller could break off in a ninth clock that the device acknowledged";
      }
      b.acked = 2;
      if (!push(b, sda ? T_STOP : T_START)) return "the chip falls behind the controller";
      if (log) *log += sda ? " P" : " S";
      b.timer = 0;
      if (sda) b.phase = FREE;
      else b.phase = START_HOLD;
    }
    return nullptr;
  }

  // The controller has pulled SCL low: the clock that ends here was a bit.
  const char *upstream_bit(Bus &b, const Bus &was, Choices &ch, int &fresh) const {
    if (b.phase != HIGH || b.scl || !was.scl) return nullptr;
    int level = was.level[USDA];
    Bit carried = was.sda_tag[0];
    if (b.kind == END) return "a clock too many for the controller";
    if (b.kind == READ) {
      if (b.k < 8) {
        if (!right(carried, DEVICE, b.k, b.edited)) return "a bit of a read byte does not come from the device";
        b.k++;
      } else {
        if (!push(b, level ? T_NACK : T_ACK)) return "the chip falls behind the controller";
        b.kind = level ? END : READ, b.k = 0, b.edited = 0;
      }
    } else if (b.k < 8) {
      if (++b.k == 8 && !push(b, T_BYTE)) return "the chip falls behind the controller";
    } else {
      if (b.acked == 2) return "the controller gets an answer before the device gave one";
      if (b.acked != level) return "the controller gets another answer than the device gave";
      b.acked = 2, b.edited = 0;
      b.kind = level ? END : b.kind == ADDRESS && b.reading ? READ : WRITE;
      b.k = 0;
    }
    plan(b, ch, fresh);
    return nullptr;
  }

  static bool right(Bit carried, int source, int k, int edited) {
    return same_tag(carried, edited ? HOST : source, k) && level_of(carried) >= 0;
  }

  // What the device's bus shows, and whether the controller asked for it.
  const char *downstream(Bus &b, const Bus &was, Choices &ch, int &fresh) const {
    bool scl = b.level[DSCL], scl0 = was.level[DSCL], sda = b.level[DSDA], sda0 = was.level[DSDA];
    if (!scl0 && scl) {
      if (sda != sda0) return "SDA changes as the device's SCL rises";
      if (!b.d_moved) return "the low phase is too short for the device";
      if (was.steady[DSCL] + 1 < rules.low) return "tLOW too short on the device's bus";
      if (was.steady[DSDA] < rules.setup_data) return "SDA is late before the device's SCL";
    }
    if (scl0 && scl && sda != sda0) {
      if (b.d_sda != was.d_sda) return "device model";
      uint8_t asked = b.pending[0];
      if (was.steady[DSCL] + 1 < (sda ? rules.setup_stop : rules.setup_start) && b.d_kind != NOBODY)
        return "START or STOP too soon after the device's SCL rises";
      if (sda) {
        if (asked != T_STOP) return "the device gets a STOP that nobody sent";
        b.d_kind = NOBODY;
      } else {
        if (asked != T_START) return "the device gets a START that nobody sent";
        if (b.d_kind == NOBODY && was.steady[DSDA] + 1 < rules.bus_free) return "tBUF too short on the device's bus";
        b.d_started = 1;
      }
      if (log) *log += sda ? " p" : " s";
      pop(b);
      b.d_sda = 1;                    // every device lets go
      return nullptr;
    }
    if (!(scl0 && !scl)) return nullptr;
    // SCL falls: the clock that ends here was a bit, or the hold time of a START.
    if (was.steady[DSCL] + 1 < rules.high && !b.d_started) return "tHIGH too short on the device's bus";
    Bit carried = was.sda_tag[1];
    if (b.d_started) {
      if (was.steady[DSDA] + 1 < rules.hold_start) return "tHD;STA too short on the device's bus";
      b.d_started = 0, b.d_kind = ADDRESS, b.d_k = 0;
    } else if (b.d_kind == NOBODY || b.d_kind == END) {
      return "a clock too many for the device";
    } else if (b.d_kind == READ) {
      if (b.d_k < 8) {
        if (sda0 != was.d_sda) return "the chip damages a bit of the device";
        b.d_k++;
      } else {
        uint8_t asked = b.pending[0];
        if (asked == T_ACK || asked == T_NACK) {
          if (sda0 != (asked == T_NACK)) return "the device gets another answer than the controller gave";
          pop(b);
        } else if (asked == T_START || asked == T_STOP) {
          // README: the chip reads a byte ahead. The controller has broken off,
          // so this byte is one that nobody took, and it has to be refused.
          if (!sda0) return "the device gets an ACK that nobody gave";
        } else return "the device gets an answer before the controller gave one";
        b.d_kind = sda0 ? END : READ, b.d_k = 0;
      }
    } else if (b.d_k < 8) {
      if (b.pending[0] != T_BYTE) return "the device gets a bit that nobody sent";
      if (b.d_kind == ADDRESS && b.d_k == 7) {
        if (sda0 != b.reading) return "the R/W bit changes on the way";
        b.d_reading = sda0;
      } else if (!right(carried, CONTROLLER, b.d_k, b.edited))
        return "a bit of a written byte does not come from the controller";
      b.d_k++;
    } else {
      if (sda0 != was.d_sda) return "the chip damages the device's answer";
      pop(b);
      if (b.pending[0] == NONE) b.acked = sda0;
      b.d_kind = sda0 ? END : b.d_kind == ADDRESS && b.d_reading ? READ : WRITE;
      b.d_k = 0;
    }
    if (log) *log += sda0 ? " 1" : " 0";
    device_plan(b, ch, fresh);
    return nullptr;
  }
};
