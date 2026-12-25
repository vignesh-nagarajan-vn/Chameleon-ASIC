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
#include <algorithm>
#include <cstring>
#include <string>
#include "bits.hpp"

struct Timing {                       // in slots; UM10204 table 10
  int hold_start, low, high, setup_start, setup_stop, setup_data, bus_free;
};
struct Rules {
  // What the controller may do: fast mode, minimum times rounded down. It includes
  // every controller in standard mode, which only waits longer.
  Timing up = {9, 19, 9, 9, 9, 1, 19};
  int up_setup = 4;                   // tSU;DAT that the chip owes it: 250 ns, standard mode
  // What the chip owes the device: fast mode, minimum times rounded up.
  Timing down = {9, 20, 9, 9, 9, 2, 20};
  int valid = 14;                     // tVD;DAT, tVD;ACK of the device: 0.9 us, rounded up
  int rise = 0;                       // a released line rises 0..rise slots later
  bool break_off = true;              // START and STOP in the middle of a byte
  bool break_ninth = true;            // also in a ninth clock that nobody acknowledged
  bool empty_transfer = false;        // START, then STOP at once: an "illegal format" (3.1.10)
  bool hold_clock = true;             // the device may hold SCL
  int follow = 0;                     // the bit of every byte whose value is followed, 0 is the first

  void standard_mode() {              // for the devices
    down = {60, 71, 60, 71, 60, 4, 71};
    valid = 52;                       // 3.45 us
  }
};

enum Line { USCL, USDA, DSCL, DSDA };
enum Phase : uint8_t { FREE, START_HOLD, LOW, RISING, HIGH };
enum Kind : uint8_t { ADDRESS, WRITE, READ, END, NOBODY };   // what the byte of a slot is
enum Token : uint8_t { NONE, T_START, T_STOP, T_BYTE, T_ACK, T_NACK };
// What is complete on a bus after a slot, for order.py: its letters S P W R B k n D a x.
enum Event : uint8_t { E_NONE, E_START, E_STOP, E_WRITE, E_READ, E_BYTE, E_TAKEN, E_REFUSED, E_DATA, E_MORE, E_LAST };

struct Bus {                          // plain bytes, so states compare with memcmp
  // the lines as they were in the last slot
  uint8_t level[4];
  uint8_t data[2];                    // SDA shows a data bit that is not followed
  uint8_t waited[4];                  // slots a released line has stayed low
  // controller
  uint8_t phase, timer, kind, k, since;
  uint8_t stopping;                   // it has released SDA for a STOP in this high phase
  uint8_t moved;                      // SDA has changed in this low phase
  uint8_t want;                       // only for an example: the level it goes to
  uint8_t scl, sda;                   // its drivers: 1 is released
  uint8_t reading;                    // the R/W bit of this transfer
  // device
  uint8_t d_kind, d_k, d_started, d_moved, d_want, d_timer, d_since, d_scl, d_sda, d_reading;
  // from one bus to the other
  uint8_t pending[4];                 // what the controller did and the device has not seen
  uint8_t acked;                      // the device's answer, not yet given to the controller: 0, 1, 2 none
  uint8_t written, read;              // the followed bit of the byte on its way
  // the chip's own timing: slots since the last change of each line
  uint8_t steady[4];
  uint8_t events[4];                  // what this slot completed, for whoever asks; not kept
  uint8_t held;                       // the lines that the chip pulled in the last slot
};

struct Judge {
  Rules rules;
  std::string *log = nullptr;

  void start(Bus &b) const {
    memset(&b, 0, sizeof b);
    for (int i = 0; i < 4; i++) b.level[i] = 1, b.steady[i] = 99;
    b.scl = b.sda = b.d_scl = b.d_sda = 1;
    b.phase = FREE, b.d_kind = NOBODY, b.acked = 2;
  }

  // Has the chip something to do that does not need anyone else to move first?
  bool owes(const Bus &b) const {
    if (!b.d_scl) return false;
    if (b.phase == RISING || (b.phase == LOW && (b.held >> USCL & 1) && may_release(b))) return true;
    for (uint8_t t : b.pending) if (t && t != T_START) return true;
    return false;
  }

  // One slot. `chip` has a 1 for each line that the chip pulls low. Returns what
  // went wrong, or null.
  const char *step(Bus &b, uint8_t chip, Choices &ch) const {
    const char *bad = nullptr;
    Bus was = b;
    bad = controller(b, was, chip, ch);
    if (bad) return bad;
    device(b, was, ch);
    // The lines: low if anyone pulls, high again after at most `rise` slots.
    bool out[4] = {!b.scl, !b.sda, !b.d_scl, !b.d_sda};
    for (int i = 0; i < 4; i++) {
      bool low = out[i] || (chip >> i & 1);
      if (low) b.level[i] = 0, b.waited[i] = 0;
      else if (!b.level[i]) {
        if (b.waited[i] >= rules.rise || ch.pick(2)) b.level[i] = 1, b.waited[i] = 0;
        else b.waited[i]++;
      }
      // `steady` is about the chip's timing: a change by someone else does not count.
      bool other = i == USDA ? b.sda != was.sda : i == DSDA && b.d_sda != was.d_sda;
      if (b.level[i] != was.level[i]) b.steady[i] = other && (chip >> i & 1) == (was.held >> i & 1) ? 99 : 0;
      else if (b.steady[i] < 99) b.steady[i]++;
    }
    if ((bad = upstream(b, was, chip))) return bad;
    if ((bad = upstream_bit(b, was, ch))) return bad;
    if ((bad = downstream(b, was, ch))) return bad;
    // A new clock may begin with SDA changing in the same slot (tHD;DAT is 0).
    settle(b, USDA, !b.sda || (chip >> USDA & 1));
    settle(b, DSDA, !b.d_sda || (chip >> DSDA & 1));
    b.held = chip;
    trim(b);
    // Which SDA lines show data that the proof does not follow?
    b.data[0] = b.phase >= LOW && (b.kind == ADDRESS || b.kind == WRITE) && b.k < 8
                && b.k != rules.follow && !(b.kind == ADDRESS && b.k == 7);
    b.data[1] = b.d_kind == READ && b.d_k < 8 && b.d_k != rules.follow;
    return nullptr;
  }

 private:
  // Drops what no rule looks at again, so that equal futures are equal states.
  void trim(Bus &b) const {
    auto most = [](uint8_t &t, int limit) { if (t > limit) t = uint8_t(limit); };
    const Timing &down = rules.down;
    b.steady[USCL] = 0;
    most(b.steady[USDA], rules.up_setup);
    if (b.level[DSCL]) most(b.steady[DSCL], std::max(down.high, std::max(down.setup_start, down.setup_stop)));
    else most(b.steady[DSCL], down.low);
    most(b.steady[DSDA], !b.level[DSCL] ? down.setup_data : b.d_kind == NOBODY ? std::max(down.bus_free, down.hold_start) : down.hold_start);
    if (b.phase == RISING) b.timer = b.since = 0;
    if (b.phase == HIGH && !b.stopping) b.since = 0;
    if (b.phase <= START_HOLD) b.kind = END, b.k = b.since = b.stopping = 0;
    if (b.phase != LOW) b.want = b.moved = 0;
    bool byte = false;
    for (uint8_t t : b.pending) byte |= t == T_BYTE;
    if (b.kind != READ) b.read = 2;
    if (!byte && !((b.kind == ADDRESS || b.kind == WRITE) && b.k > rules.follow)) b.written = 2;
    if (!byte && b.kind != ADDRESS) b.reading = 0;
    if (b.d_scl) b.d_since = 0;
    if (b.level[DSCL]) b.d_want = b.d_moved = 0;
    if (b.d_kind != ADDRESS) b.d_reading = 0;
    if (b.level[DSCL]) b.d_timer = 0;
  }

  void settle(Bus &b, int line, bool low) const {
    if (low == !b.level[line] || (!low && rules.rise)) return;
    b.level[line] = !low, b.steady[line] = 99, b.waited[line] = 0;
  }

  bool push(Bus &b, uint8_t token) const {
    uint8_t last = NONE;
    for (uint8_t &t : b.pending) {
      if (!t) {
        // START, some bits, START: for a device that saw neither, one is enough.
        if (token != T_START || last != T_START) t = token;
        return true;
      }
      last = t;
    }
    return false;
  }
  static void tell(Bus &b, uint8_t event) {
    for (uint8_t &e : b.events) if (!e) { e = event; return; }
  }
  static void pop(Bus &b) {
    memmove(b.pending, b.pending + 1, 3);
    b.pending[3] = 0;
  }

  // Does the target drive SDA in this clock?
  static bool target(const Bus &b) { return b.kind == READ ? b.k < 8 : b.kind != END && b.k == 8; }
  // May the controller send a START or a STOP in this clock? After a byte that
  // ends a transfer it must.
  bool may_break(const Bus &b) const {
    return b.kind == END || (rules.break_off && (rules.break_ninth || b.kind == READ || b.k < 8));
  }
  bool may_stop(const Bus &b) const {
    return may_break(b) && (rules.empty_transfer || b.kind != ADDRESS || b.k);
  }
  // In a clock of the target the controller lets go of SDA, unless it wants a STOP.
  bool may_release(const Bus &b) const {
    return b.timer >= rules.up.low && b.since >= rules.up.setup_data + rules.rise
        && (b.sda || !target(b) || may_stop(b));
  }

  // The controller enters a low phase. SDA may change in the same slot: tHD;DAT is 0.
  void low_phase(Bus &b, Choices &ch) const {
    b.phase = LOW, b.timer = b.since = b.stopping = b.moved = 0;
    if (ch.eager) {
      bool free = target(b) || b.kind == END || b.k == 8 || (b.kind == ADDRESS && b.k == 7);
      b.want = uint8_t(free ? ch.pick(2) : b.k & 1);
    }
    move(b, ch);
  }
  // While SCL is low, SDA may change once, at any time.
  void move(Bus &b, Choices &ch) const {
    if (b.sda && target(b) && !may_stop(b)) return;
    if (b.moved || !(ch.eager ? b.sda != b.want : ch.act())) return;
    b.sda = !b.sda, b.since = 0, b.moved = 1;
  }

  const char *controller(Bus &b, const Bus &was, uint8_t chip, Choices &ch) const {
    int limit = std::max({rules.up.high, rules.up.setup_start, rules.up.setup_stop});
    switch (b.phase) {
      case FREE:
        if (was.level[USCL] && was.level[USDA]) {
          if (b.timer < rules.up.bus_free) b.timer++;
          else if (ch.act()) b.sda = 0, b.phase = START_HOLD, b.timer = 0;
        } else b.timer = 0;
        break;
      case START_HOLD:
        if (b.timer < rules.up.hold_start) b.timer++;
        else if (ch.act()) {
          b.scl = 0, b.kind = ADDRESS, b.k = 0;
          low_phase(b, ch);
        }
        break;
      case LOW:
        if (b.timer < rules.up.low) b.timer++;
        if (b.since < rules.up.setup_data + rules.rise) b.since++;
        // As long as the chip holds SCL, nobody can see whether the controller does.
        if (may_release(b) && !(chip >> USCL & 1) && ch.act()) b.scl = 1, b.phase = RISING;
        else move(b, ch);
        break;
      case RISING:                    // the chip may hold SCL low for any time
        if (was.level[USCL]) b.phase = HIGH, b.timer = 1;
        break;
      case HIGH: {
        if (b.timer < limit) b.timer++;
        bool rising = b.sda && was.waited[USDA];
        if (b.stopping && b.since <= rules.rise) {
          b.since++;                  // SDA is on its way up, or somebody holds it
          if (b.since > rules.rise && !target(b)) return "the chip holds SDA low and stops a STOP";
          break;
        }
        if (!b.stopping && !target(b) && was.level[USDA] != b.sda && !rising)
          return "the chip holds SDA low in a clock of the controller";
        enum { CLOCK, START, STOP };
        int ways[3], n = 0;
        if (b.timer >= rules.up.high && b.kind != END && (b.sda || !target(b))) ways[n++] = CLOCK;
        if (b.timer >= rules.up.setup_start && b.sda && was.level[USDA] && may_break(b)) ways[n++] = START;
        if (b.timer >= rules.up.setup_stop && !b.sda && may_stop(b)) ways[n++] = STOP;
        if (!n || !ch.act()) break;
        int way = ways[ch.mostly(n)];
        if (way == CLOCK) b.scl = 0;  // the end of a normal clock: see upstream_bit()
        else if (way == START) b.sda = 0;
        else b.sda = 1, b.stopping = 1, b.since = 0;
        break;
      }
    }
    return nullptr;
  }

  // Does the device drive SDA in this clock?
  static bool mine(const Bus &b) {
    return b.d_kind == READ ? b.d_k < 8 : (b.d_kind == ADDRESS || b.d_kind == WRITE) && b.d_k == 8;
  }
  void device_move(Bus &b, Choices &ch) const {
    if (b.d_sda && !mine(b)) return;
    if (b.d_moved || !(ch.eager ? b.d_sda != b.d_want : ch.act())) return;
    b.d_sda = !b.d_sda, b.d_since = 0, b.d_moved = 1;
  }
  // The device in a low phase. It may change SDA once, until tVD;DAT is over, or for as
  // long as it holds SCL.
  void device(Bus &b, const Bus &was, Choices &ch) const {
    if (was.level[DSCL]) return;
    if (b.d_timer < rules.valid) b.d_timer++;
    if (b.d_since < 1 + rules.rise) b.d_since++;
    bool settled = b.d_since >= 1 + rules.rise && (mine(b) || b.d_sda);
    if (!b.d_scl && settled && ch.act()) b.d_scl = 1;
    else if (!b.d_scl || b.d_timer + rules.rise < rules.valid) device_move(b, ch);
    else if (!mine(b) && !b.d_sda) b.d_sda = 1;
  }

  // The device enters a low phase: does it hold SCL?
  void device_low(Bus &b, Choices &ch) const {
    b.d_timer = b.d_since = b.d_moved = 0;
    if (ch.eager) b.d_want = !mine(b) ? 1 : uint8_t(b.d_k == 8 ? ch.pick(2) : b.d_k & 1);
    device_move(b, ch);
    if (rules.hold_clock && ch.pick(2)) b.d_scl = 0;
  }

  // What the controller's bus shows after this slot.
  const char *upstream(Bus &b, const Bus &was, uint8_t chip) const {
    bool scl = b.level[USCL], scl0 = was.level[USCL], sda = b.level[USDA], sda0 = was.level[USDA];
    if (scl0 && !scl && b.scl) return "the chip pulls the controller's SCL low while it is high";
    if (!scl0 && scl && sda != sda0) return "SDA changes as the controller's SCL rises";
    // SDA of the controller itself is its own matter.
    if (!scl0 && scl && target(b) && was.steady[USDA] + 1 < rules.up_setup) return "SDA is late before the controller's SCL";
    if (scl0 && scl && b.sda && was.sda && (chip >> USDA & 1) != (was.held >> USDA & 1))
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
      tell(b, sda ? E_STOP : E_START);
      if (log) *log += sda ? " P" : " S";
      b.timer = 0;
      if (sda) b.phase = FREE;
      else b.phase = START_HOLD;
    }
    return nullptr;
  }

  // The controller has pulled SCL low: the clock that ends here was a bit.
  const char *upstream_bit(Bus &b, const Bus &was, Choices &ch) const {
    if (b.phase != HIGH || b.scl || !was.scl) return nullptr;
    int level = was.level[USDA];
    if (b.kind == END) return "a clock too many for the controller";
    if (b.kind == READ) {
      if (b.k < 8) {
        if (b.k == rules.follow && level != b.read) return "the controller reads another bit than the device sent";
        b.k++;
      } else {
        if (!push(b, level ? T_NACK : T_ACK)) return "the chip falls behind the controller";
        tell(b, level ? E_LAST : E_MORE);
        b.kind = level ? END : READ, b.k = 0;
      }
    } else if (b.k < 8) {
      if (b.k == rules.follow) b.written = uint8_t(level);
      if (b.kind == ADDRESS && b.k == 7) b.reading = uint8_t(level);
      if (++b.k == 8 && !push(b, T_BYTE)) return "the chip falls behind the controller";
      if (b.k == 8) tell(b, b.kind != ADDRESS ? E_BYTE : b.reading ? E_READ : E_WRITE);
    } else {
      if (b.acked == 2) return "the controller gets an answer before the device gave one";
      if (b.acked != level) return "the controller gets another answer than the device gave";
      b.acked = 2;
      b.kind = level ? END : b.kind == ADDRESS && b.reading ? READ : WRITE;
      b.k = 0;
    }
    low_phase(b, ch);
    return nullptr;
  }

  // What the device's bus shows, and whether the controller asked for it.
  const char *downstream(Bus &b, const Bus &was, Choices &ch) const {
    bool scl = b.level[DSCL], scl0 = was.level[DSCL], sda = b.level[DSDA], sda0 = was.level[DSDA];
    if (!scl0 && scl) {
      if (sda != sda0) return "SDA changes as the device's SCL rises";
      if (b.d_timer < rules.valid && b.d_kind != NOBODY) return "the low phase is too short for the device";
      if (was.steady[DSCL] + 1 < rules.down.low) return "tLOW too short on the device's bus";
      if (!mine(b) && was.steady[DSDA] + 1 < rules.down.setup_data) return "SDA is late before the device's SCL";
    }
    if (scl0 && scl && sda != sda0) {
      if (b.d_sda != was.d_sda) return "device model";
      uint8_t asked = b.pending[0];
      if (was.steady[DSCL] + 1 < (sda ? rules.down.setup_stop : rules.down.setup_start) && b.d_kind != NOBODY)
        return "START or STOP too soon after the device's SCL rises";
      if (sda) {
        // A repeated START that no address followed may be left out before a STOP.
        if (asked == T_START && b.pending[1] == T_STOP && b.d_kind != NOBODY && !b.d_started) pop(b), asked = T_STOP;
        if (asked != T_STOP) return "the device gets a STOP that nobody sent";
        b.d_kind = NOBODY;
      } else {
        if (asked != T_START) return "the device gets a START that nobody sent";
        if (b.d_kind == NOBODY && was.steady[DSDA] + 1 < rules.down.bus_free) return "tBUF too short on the device's bus";
        b.d_started = 1;
      }
      if (log) *log += sda ? " p" : " s";
      pop(b);
      b.d_sda = 1;                    // every device lets go
      return nullptr;
    }
    if (!(scl0 && !scl)) return nullptr;
    // SCL falls: the clock that ends here was a bit, or the hold time of a START.
    if (was.steady[DSCL] + 1 < rules.down.high && !b.d_started) return "tHIGH too short on the device's bus";
    if (b.d_started) {
      if (was.steady[DSDA] + 1 < rules.down.hold_start) return "tHD;STA too short on the device's bus";
      b.d_started = 0, b.d_kind = ADDRESS, b.d_k = 0;
    } else if (b.d_kind == NOBODY || b.d_kind == END) {
      return "a clock too many for the device";
    } else if (b.d_kind == READ) {
      if (b.d_k < 8) {
        if (sda0 != was.d_sda) return "the chip damages a bit of the device";
        if (b.d_k == rules.follow) b.read = sda0;
        if (++b.d_k == 8) tell(b, E_DATA);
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
      }
      if (b.d_k == rules.follow && sda0 != b.written) return "the device gets another bit than the controller sent";
      b.d_k++;
    } else {
      if (sda0 != was.d_sda) return "the chip damages the device's answer";
      tell(b, sda0 ? E_REFUSED : E_TAKEN);
      pop(b);
      if (b.pending[0] == NONE) b.acked = sda0;
      b.d_kind = sda0 ? END : b.d_kind == ADDRESS && b.d_reading ? READ : WRITE;
      b.d_k = 0;
    }
    if (log) *log += sda0 ? " 1" : " 0";
    device_low(b, ch);
    return nullptr;
  }
};
