// The host's side of the chip for OpenOCD: host SPI frames, and the translator
// from OpenOCD's remote_bitbang characters to words for programs/jtag. The file
// that includes this has the simulation: `top` with the pins host_mosi, host_sck,
// host_cs_n and host_miso, `tick`, `run` and `sim_clocks`. The words and the
// protocol are described at the top of harness.cpp.
#pragma once

#include <sys/socket.h>

#include <algorithm>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <string>
#include <vector>

// ---------------------------------------------------------------------------
// Host SPI (docs/host-interface.md): mode 0, MSB first, oversampled by the
// chip. SCK_HALF clocks high and SCK_HALF clocks low: 6 gives 5 MHz at 60 MHz,
// the documented limit.

static int SCK_HALF = 6;
static uint64_t spi_frames = 0;

static uint8_t spi_byte(uint8_t out) {
  uint8_t in = 0;
  for (int b = 7; b >= 0; b--) {
    top->host_mosi = (out >> b) & 1;
    top->host_sck = 0;
    run(SCK_HALF);
    in = (in << 1) | (top->host_miso & 1);  // sampled at the rising edge
    top->host_sck = 1;
    run(SCK_HALF);
  }
  return in;
}

static void spi_begin() {
  top->host_sck = 0;
  top->host_cs_n = 0;
  run(SCK_HALF);
}

static void spi_end() {
  top->host_sck = 0;
  run(SCK_HALF);
  top->host_cs_n = 1;
  run(8);  // CS_N high for at least 4 clocks between frames
  spi_frames++;
}

static void spi_word(uint32_t w) {
  for (int s = 24; s >= 0; s -= 8) spi_byte(w >> s);
}

static void host_write(uint16_t addr, const std::vector<uint32_t> &words) {
  spi_begin();
  spi_byte(0x01);
  spi_byte(addr >> 8);
  spi_byte(addr & 0xff);
  for (uint32_t w : words) spi_word(w);
  spi_end();
}

static std::vector<uint32_t> host_read(uint16_t addr, int n) {
  std::vector<uint32_t> out;
  spi_begin();
  spi_byte(0x02);
  spi_byte(addr >> 8);
  spi_byte(addr & 0xff);
  spi_byte(0x00);  // turnaround
  for (int i = 0; i < n; i++) {
    uint32_t w = 0;
    for (int k = 0; k < 4; k++) w = (w << 8) | spi_byte(0);
    out.push_back(w);
  }
  spi_end();
  return out;
}

// Register map (host-interface.md section 3), engine 0
static const uint16_t ENG0 = 0x1000;
static const uint16_t CFG0 = ENG0 + 0x00;
static const uint16_t CONTROL = ENG0 + 0x08;
static const uint16_t TX_FIFO = ENG0 + 0x20;
static const uint16_t RX_FIFO = ENG0 + 0x21;
static const uint16_t FIFO_STATUS = ENG0 + 0x22;
static const uint16_t REG_ID = 0x1400;
static const uint16_t HOST_STATUS = 0x1407;
static const uint32_t CTRL_START = 1, CTRL_STOP = 2, CTRL_FIFO_CLEAR = 8;

// ---------------------------------------------------------------------------
// TAP translator

enum Tap {
  TLR, RTI, SDS, CDR, SDR, E1D, PDR, E2D, UDR, SIS, CIR, SIR, E1I, PIR, E2I, UIR
};
static const Tap NEXT[16][2] = {
    {RTI, TLR}, {RTI, SDS}, {CDR, SIS}, {SDR, E1D}, {SDR, E1D}, {PDR, UDR},
    {PDR, E2D}, {SDR, UDR}, {RTI, SDS}, {CIR, TLR}, {SIR, E1I}, {SIR, E1I},
    {PIR, UIR}, {PIR, E2I}, {SIR, UIR}, {RTI, SDS}};
static const char *TAP_NAME[16] = {"TLR", "RTI", "SDS", "CDR", "SDR", "E1D",
                                   "PDR", "E2D", "UDR", "SIS", "CIR", "SIR",
                                   "E1I", "PIR", "E2I", "UIR"};
static bool is_shift(Tap s) { return s == SDR || s == SIR; }
static bool is_exit1(Tap s) { return s == E1D || s == E1I; }

struct Pair {
  uint8_t tms, tdi;
  bool read;        // OpenOCD wants this pair's TDO
  bool synthetic;   // added by the harness (padding or path back)
  Tap r_after;      // real TAP state after this pair
  Tap v_after;      // OpenOCD's TAP state after this pair (original pairs)
};

// Cases: when OpenOCD waits for a TDO bit in a partly filled word, the last
// pair it read is in Shift-xR (it has just sampled TDO there). Pairs after it
// are taken back out of the word and replayed later. Then:
//   - that pair stays in Shift-xR (TMS 0): its TMS becomes 1. The bit still
//     shifts (Shift-xR shifts on every TCK edge), and the TAP goes to Exit1.
//   - Exit1-xR: one TMS 0 moves to Pause-xR, and TMS 0 holds it there.
// From Pause-xR, OpenOCD's next pair is rejoined:
//   - OpenOCD in Exit1 (TMS 0 to Pause): already there, send TMS 0.
//   - OpenOCD in Exit1 (TMS 1 to Update): TMS 1 to Exit2, TMS 1 to Update.
//   - OpenOCD in Shift: TMS 1 to Exit2, TMS 0 back to Shift, then the pair.
// Pause, Exit2 and Exit1 never capture, shift or update, so the TAP and every
// register see exactly OpenOCD's scans, with extra clocks in Pause only.

static Tap real_state = TLR;     // TAP state after the last pair queued
static Tap virt_state = TLR;     // OpenOCD's TAP state
static bool parked = false;      // real_state is Pause-xR standing in for virt_state
static std::vector<Pair> word;   // pairs of the word being filled
static std::deque<Pair> backlog; // OpenOCD pairs waiting to be queued (replays)

struct Sent {
  uint32_t bits;
  std::vector<Pair> pairs;
};
static std::deque<Sent> tx_queue;   // words ready, not yet written to the chip
static std::deque<Sent> in_flight;  // written, RX word not read yet
static uint64_t words_sent = 0, pad_pairs = 0, path_pairs = 0, orig_pairs = 0;
static uint64_t flushes = 0;

static void close_word() {
  Sent s;
  s.bits = 0;
  for (int i = 0; i < 16; i++)
    s.bits |= (uint32_t)(word[i].tms & 1) << (2 * i) |
              (uint32_t)(word[i].tdi & 1) << (2 * i + 1);
  s.pairs = word;
  tx_queue.push_back(s);
  word.clear();
}

static void put(uint8_t tms, uint8_t tdi, bool read, bool synthetic) {
  Pair p;
  p.tms = tms;
  p.tdi = tdi;
  p.read = read;
  p.synthetic = synthetic;
  real_state = NEXT[real_state][tms];
  p.r_after = real_state;
  p.v_after = virt_state;
  word.push_back(p);
  if (word.size() == 16) close_word();
}

// Queue one OpenOCD pair, rejoining OpenOCD's path first if parked.
static void queue_pair(uint8_t tms, uint8_t tdi, bool read) {
  if (parked) {
    if (is_exit1(virt_state)) {
      if (tms) {
        put(1, 0, false, true);  // Pause -> Exit2
        path_pairs++;
        // the pair itself takes Exit2 -> Update below
      }
      // TMS 0: Exit1 -> Pause, and we are in Pause: the pair holds Pause.
    } else if (is_shift(virt_state)) {
      put(1, 0, false, true);  // Pause -> Exit2
      put(0, 0, false, true);  // Exit2 -> Shift
      path_pairs += 2;
    } else {
      fprintf(stderr, "harness: parked in an unexpected state %s\n",
              TAP_NAME[virt_state]);
      exit(2);
    }
    parked = false;
  }
  virt_state = NEXT[virt_state][tms];
  orig_pairs++;
  put(tms, tdi, read, false);
  if (real_state != virt_state) {
    fprintf(stderr, "harness: TAP path lost: real %s, OpenOCD %s\n",
            TAP_NAME[real_state], TAP_NAME[virt_state]);
    exit(2);
  }
}

// OpenOCD waits for TDO: send the partial word, padded without side effects.
static void flush_for_reads() {
  int last = -1;
  for (int i = 0; i < (int)word.size(); i++)
    if (word[i].read) last = i;
  if (last < 0) return;  // every pending read is in a word already queued
  flushes++;
  // Take the pairs after the last read back out; they are replayed later.
  for (int i = (int)word.size() - 1; i > last; i--) {
    if (word[i].synthetic) {
      fprintf(stderr, "harness: synthetic pair after a read\n");
      exit(2);
    }
    orig_pairs--;
    Pair p = word[i];
    backlog.push_front(p);
  }
  word.resize(last + 1);
  real_state = word[last].r_after;
  virt_state = word[last].v_after;
  if (word.size() == 16) {
    close_word();
    return;
  }
  if (is_shift(real_state)) {
    // The read pair stays in Shift with TMS 0: send it with TMS 1 instead.
    Pair &p = word[last];
    p.tms = 1;
    real_state = real_state == SDR ? E1D : E1I;
    p.r_after = real_state;
  }
  if (is_exit1(real_state)) {
    put(0, 0, false, true);  // Exit1 -> Pause
    pad_pairs++;
    parked = true;
  } else {
    fprintf(stderr, "harness: read outside Shift (%s)\n", TAP_NAME[real_state]);
    exit(2);
  }
  while (!word.empty()) {  // hold Pause until the word is full
    put(0, 0, false, true);
    pad_pairs++;
  }
}

// ---------------------------------------------------------------------------
// remote_bitbang parser

static int last_tck = 0;
static bool read_next = false;

static void bitbang_char(char c) {
  if (c >= '0' && c <= '7') {
    int v = c - '0';
    int tck = (v >> 2) & 1, tms = (v >> 1) & 1, tdi = v & 1;
    if (tck && !last_tck) {
      Pair p{(uint8_t)tms, (uint8_t)tdi, read_next, false, TLR, TLR};
      backlog.push_back(p);
      read_next = false;
    }
    last_tck = tck;
  } else if (c == 'R') {
    read_next = true;
  }
  // 'r' 's' 't' 'u' (TRST, SRST): no such pins on the chain, ignored.
  // 'B' 'b' (LED), 'Q' (quit, the socket closes next): ignored.
}

static void drain_backlog() {
  while (!backlog.empty()) {
    Pair p = backlog.front();
    backlog.pop_front();
    queue_pair(p.tms, p.tdi, p.read);
  }
}

// ---------------------------------------------------------------------------
// Moving words through the chip

static int client = -1;
static std::string replies;
static uint64_t tdo_bits_returned = 0;

static void send_replies() {
  if (replies.empty() || client < 0) return;
  size_t off = 0;
  while (off < replies.size()) {
    ssize_t n = send(client, replies.data() + off, replies.size() - off, 0);
    if (n <= 0) {
      if (errno == EAGAIN || errno == EINTR) continue;
      break;
    }
    off += n;
  }
  replies.clear();
}

// The host knows the engine's timing, as a real host driver would: with
// DIV 1.0 the engine ticks every 4 clocks, and programs/jtag spends 4 ticks per
// pair, so a word takes 16 x 16 = 256 clocks once it is in the TX FIFO. The
// host reads RX words only after that time plus a margin, so it never needs to
// poll FIFO_STATUS. At most 2 words are in flight (the RX FIFO depth), so the
// engine never stalls on a full RX FIFO and the timing holds. H2_CHECK=1
// reads FIFO_STATUS before every RX read and stops if a word is missing.
static const int MAX_IN_FLIGHT = 2;
static const uint64_t WORD_CLOCKS = 16 * 4 * 4;
static const uint64_t MARGIN = 32;
static bool check_timing = false;
static uint64_t last_ready = 0;
static std::deque<uint64_t> ready_at;
static uint64_t idle_wait_clocks = 0;

static void service_chip() {
  if (!tx_queue.empty() && (int)in_flight.size() < MAX_IN_FLIGHT) {
    spi_begin();
    spi_byte(0x01);
    spi_byte(TX_FIFO >> 8);
    spi_byte(TX_FIFO & 0xff);
    while (!tx_queue.empty() && (int)in_flight.size() < MAX_IN_FLIGHT) {
      spi_word(tx_queue.front().bits);
      // The word is in the TX FIFO a few clocks after its last bit.
      uint64_t start = std::max<uint64_t>(sim_clocks, last_ready);
      last_ready = start + WORD_CLOCKS + MARGIN;
      ready_at.push_back(last_ready);
      in_flight.push_back(tx_queue.front());
      tx_queue.pop_front();
      words_sent++;
    }
    spi_end();
  }
  if (in_flight.empty()) return;
  // Wait until every word in flight has its RX word, then read them in one frame.
  while (sim_clocks < ready_at.back()) {
    tick();
    idle_wait_clocks++;
  }
  int n = in_flight.size();
  if (check_timing) {
    uint32_t st = host_read(FIFO_STATUS, 1)[0];
    if ((int)((st >> 2) & 3) < n) {
      fprintf(stderr, "harness: timing check failed: RX level %u, expected %d\n",
              (st >> 2) & 3, n);
      exit(4);
    }
  }
  std::vector<uint32_t> rx = host_read(RX_FIFO, n);
  for (uint32_t w : rx) {
    Sent s = in_flight.front();
    in_flight.pop_front();
    ready_at.pop_front();
    for (int i = 0; i < 16; i++)
      if (s.pairs[i].read) {
        replies.push_back(((w >> (16 + i)) & 1) ? '1' : '0');
        tdo_bits_returned++;
      }
  }
  send_replies();
}
