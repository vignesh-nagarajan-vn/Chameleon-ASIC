// H2 harness: OpenOCD remote_bitbang -> host SPI -> Chameleon engine 0 ->
// JTAG pins -> Hazard3.
//
// The Verilator model is h2_top (rtl/h2_top.v). This file plays the part of
// the host board: it drives only Chameleon's host SPI pins (docs/host-interface.md),
// loads programs/jtag into engine 0, and moves TMS/TDI vectors through the
// engine's TX FIFO and TDO bits back from its RX FIFO. It never drives the
// JTAG wires; those come out of Chameleon's pins.
//
// Word format (programs/jtag/README.md): 16 (TMS, TDI) pairs per TX word,
// first pair in bits 1:0, TMS in the even bit. One RX word back per TX word,
// with the 16 TDO bits in 31:16, first bit in bit 16.
//
// OpenOCD's remote_bitbang protocol sends one character per pin change:
// '0'..'7' = (TCK << 2) | (TMS << 1) | TDI, and 'R' asks for TDO. A JTAG
// clock is a TCK rising edge, so each 0->1 TCK write becomes one pair. An 'R'
// asks for the TDO of the next pair.
//
// The engine only clocks whole words. When OpenOCD waits for TDO bits that sit
// in a partly filled word, the harness pads the word, but only with TAP moves
// that change nothing: it parks the TAP in Pause-DR or Pause-IR and pads with
// TMS = 0 there, then rejoins OpenOCD's path through Exit2. Section "TAP
// translator" below explains the cases.

#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <signal.h>
#include <sys/socket.h>
#include <unistd.h>

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>

#include "Vh2_top.h"
#include "verilated.h"
#if VM_TRACE
#include "verilated_vcd_c.h"
static VerilatedVcdC *vcd;
#endif

// ---------------------------------------------------------------------------
// Simulation

static Vh2_top *top;
static uint64_t sim_clocks = 0;
static uint64_t tck_rises = 0;
static int prev_tck = 0;

static void tick() {
  top->clk = 0;
  top->eval();
  top->clk = 1;
  top->eval();
  sim_clocks++;
#if VM_TRACE
  if (vcd) vcd->dump(sim_clocks * 2);
#endif
  if (top->jtag_tck && !prev_tck) tck_rises++;
  prev_tck = top->jtag_tck;
}

static void run(int n) {
  for (int i = 0; i < n; i++) tick();
}

#include "link.h"

// ---------------------------------------------------------------------------
// Program load

struct Load {
  uint32_t base;
  std::vector<uint32_t> words, cfg;
};

static Load read_load(const char *path) {
  Load l;
  std::ifstream f(path);
  if (!f) {
    fprintf(stderr, "harness: cannot open %s\n", path);
    exit(1);
  }
  std::string key;
  while (f >> key) {
    if (key == "base") {
      f >> std::hex >> l.base;
    } else if (key == "word") {
      uint32_t w;
      f >> std::hex >> w;
      l.words.push_back(w);
    } else if (key == "cfg") {
      uint32_t w;
      f >> std::hex >> w;
      l.cfg.push_back(w);
    }
  }
  return l;
}

static void load_engine(const Load &l) {
  uint32_t id = host_read(REG_ID, 1)[0];
  printf("harness: chip ID 0x%08x (\"%c%c\", interface version %u)\n", id,
         (id >> 24) & 0xff, (id >> 16) & 0xff, id & 0xffff);
  if ((id >> 16) != 0x4348) {
    fprintf(stderr, "harness: bad chip ID\n");
    exit(1);
  }
  host_write(CONTROL, {CTRL_STOP});
  host_write(l.base, l.words);
  std::vector<uint32_t> back = host_read(l.base, l.words.size());
  if (back != l.words) {
    fprintf(stderr, "harness: program readback mismatch\n");
    exit(1);
  }
  host_write(CFG0, l.cfg);
  host_write(CONTROL, {CTRL_FIFO_CLEAR});
  host_write(CONTROL, {CTRL_START});
  printf("harness: loaded programs/jtag (%zu words at 0x%03x) into engine 0 "
         "over host SPI, started\n",
         l.words.size(), l.base);
}

// ---------------------------------------------------------------------------

static volatile sig_atomic_t stop_now = 0;
static void on_signal(int) { stop_now = 1; }

int main(int argc, char **argv) {
  Verilated::commandArgs(argc, argv);
  const char *load_path = nullptr;
  int port = 9824;
  bool selftest = false;
  for (int i = 1; i < argc; i++) {
    if (!strcmp(argv[i], "--load") && i + 1 < argc) load_path = argv[++i];
    else if (!strcmp(argv[i], "--port") && i + 1 < argc) port = atoi(argv[++i]);
    else if (!strcmp(argv[i], "--sck-half") && i + 1 < argc) SCK_HALF = atoi(argv[++i]);
    else if (!strcmp(argv[i], "--selftest")) selftest = true;
    else if (!strcmp(argv[i], "--check-timing")) check_timing = true;
  }
  if (!load_path) {
    fprintf(stderr, "usage: harness --load jtag.load [--port N] [--sck-half N] [--selftest]\n");
    return 1;
  }
  signal(SIGINT, on_signal);
  signal(SIGTERM, on_signal);
  signal(SIGPIPE, SIG_IGN);

  top = new Vh2_top;
#if VM_TRACE
  if (getenv("H2_VCD")) {
    Verilated::traceEverOn(true);
    vcd = new VerilatedVcdC;
    top->trace(vcd, 99);
    vcd->open(getenv("H2_VCD"));
  }
#endif
  top->host_cs_n = 1;
  top->host_sck = 0;
  top->host_mosi = 0;
  // Async resets in Verilator act on the falling edge, so start high and drop.
  top->rst_n = 1;
  top->eval();
  top->rst_n = 0;
  run(20);
  top->rst_n = 1;
  run(20);

  auto t0 = std::chrono::steady_clock::now();
  load_engine(read_load(load_path));

  if (selftest) {
    // Reset the TAP, shift out IDCODE, as OpenOCD would.
    std::string s;
    auto clk = [&](int tms, int tdi, bool rd) {
      char lo = '0' + (tms << 1 | tdi), hi = '4' + (tms << 1 | tdi);
      s += lo;
      if (rd) s += 'R';
      s += hi;
    };
    for (int i = 0; i < 6; i++) clk(1, 0, false);
    clk(0, 0, false);
    clk(1, 0, false); clk(0, 0, false); clk(0, 0, false);  // to Shift-DR
    for (int i = 0; i < 32; i++) clk(i == 31, 0, true);
    clk(1, 0, false); clk(0, 0, false);                    // Update, Idle
    for (char c : s) bitbang_char(c);
    drain_backlog();
    flush_for_reads();
    while (!tx_queue.empty() || !in_flight.empty()) service_chip();
    uint32_t idcode = 0;
    for (int i = 0; i < 32; i++) idcode |= (uint32_t)(replies[i] == '1') << i;
    printf("harness: selftest IDCODE 0x%08x through Chameleon, %llu TCK\n", idcode,
           (unsigned long long)tck_rises);
    // The replies were collected locally (no client); drop the tail words.
    return idcode == 0x1CA30FFF ? 0 : 1;
  }

  int srv = socket(AF_INET, SOCK_STREAM, 0);
  int one = 1;
  setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
  sockaddr_in addr{};
  addr.sin_family = AF_INET;
  addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  addr.sin_port = htons(port);
  if (bind(srv, (sockaddr *)&addr, sizeof addr) || listen(srv, 1)) {
    perror("harness: bind");
    return 1;
  }
  printf("harness: remote_bitbang server on 127.0.0.1:%d\n", port);
  fflush(stdout);

  // Keep the chip and the core running while waiting for OpenOCD.
  while (!stop_now) {
    pollfd pf{srv, POLLIN, 0};
    if (poll(&pf, 1, 0) > 0) break;
    run(1000);
  }
  client = accept(srv, nullptr, nullptr);
  setsockopt(client, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
  fcntl(client, F_SETFL, O_NONBLOCK);
  printf("harness: OpenOCD connected\n");
  fflush(stdout);
  auto t_conn = std::chrono::steady_clock::now();

  char buf[65536];
  bool open = true;
  while (open && !stop_now) {
    bool got = false;
    for (;;) {
      ssize_t n = recv(client, buf, sizeof buf, 0);
      if (n > 0) {
        for (ssize_t i = 0; i < n; i++) bitbang_char(buf[i]);
        got = true;
        continue;
      }
      if (n == 0) open = false;
      break;
    }
    drain_backlog();
    bool busy = !tx_queue.empty() || !in_flight.empty();
    if (!got && !busy) {
      // OpenOCD is waiting on TDO bits still in the partial word, or idle.
      flush_for_reads();
      busy = !tx_queue.empty();
    }
    if (busy) service_chip();
    else run(256);  // nothing to move: let the core run
  }

  auto t1 = std::chrono::steady_clock::now();
  double wall = std::chrono::duration<double>(t1 - t0).count();
  double session = std::chrono::duration<double>(t1 - t_conn).count();
  uint32_t hs = host_read(HOST_STATUS, 1)[0];
  uint32_t fs = host_read(FIFO_STATUS, 1)[0];
  printf("harness: OpenOCD disconnected\n");
  printf("harness: wall %.1f s (session %.1f s), %llu clocks simulated "
         "(%.3f s of chip time at 60 MHz, %.2f M clocks/s)\n",
         wall, session, (unsigned long long)sim_clocks, sim_clocks / 60e6,
         sim_clocks / wall / 1e6);
  printf("harness: %llu JTAG clocks (TCK rising edges at the pins), %llu words "
         "through engine 0, %llu SPI frames\n",
         (unsigned long long)tck_rises, (unsigned long long)words_sent,
         (unsigned long long)spi_frames);
  printf("harness: pairs: %llu from OpenOCD, %llu pad in Pause, %llu path "
         "back from Pause; %llu early flushes; %llu TDO bits returned\n",
         (unsigned long long)orig_pairs, (unsigned long long)pad_pairs,
         (unsigned long long)path_pairs, (unsigned long long)flushes,
         (unsigned long long)tdo_bits_returned);
  printf("harness: HOST_STATUS 0x%x (%s), FIFO_STATUS 0x%02x (%s)\n", hs,
         (hs & 2) ? "TX_DROP set: a word was lost" : "no TX word dropped", fs,
         (fs & 0xf) == 0 ? "both FIFOs empty: every RX word was read in order"
                         : "words left over: the RX timing was wrong");
  delete top;
  return ((hs & 2) || (fs & 0xf)) ? 3 : 0;
}
