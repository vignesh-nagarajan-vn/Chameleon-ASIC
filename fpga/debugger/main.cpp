// The board, for the scripts of the demos. This program takes the place of the simulation that
// demos/wire-to-code/bench.py starts (harness.cpp there and in demos/wrong-bytes), and answers the same
// commands in the same way. So bench.py, run.py, judge.py and score.py run as they are.
//
//   DEVICE=name board WAVEFILE JTAG_PORT   as in demos/wrong-bytes. Without DEVICE: the EEPROM and the
//                                          sensor of demos/wire-to-code
//   board check [WORDS]                    the link and the four wires. One line of JSON
//   board idle                             let go of everything
//
// Commands on stdin, one answer line each: "CLOCKS IRQ BUSY ANSWER". BUSY is always 0.
//   i N, j N     serve OpenOCD for N clocks; j stops at the interrupt of the chip
//   s HEX        one host SPI frame; answers with the MISO bytes
//   c            JTAG clocks so far, and what they took
//
// At the end WAVEFILE has what the Raspberry Pi saw on the wires, and witness.json next to it says whether the
// recording is complete. With -DSIM all this runs on a Verilator model of top.v.
//
// The devices come from demos/real-bugs/devices.h, and the way from OpenOCD to the chip from
// demos/jtag-gdb/link.h. Both are used as they are.

#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <sstream>
#include <string>

#include "board.h"
#include "witness.h"
#include "../../demos/real-bugs/devices.h"

// The clock of the chip. On the board it is this computer's clock in the same units
static uint64_t sim_clocks = 0;
static void look_at_clock() {
#ifdef SIM
  sim_clocks = sim_time;
#else
  static double start = now();
  sim_clocks = (now() - start) * 60e6;
#endif
}

// link.h moves the pins of an SPI port. Here the frames are made in the FPGA, a word at a time (top.v). So
// these pins collect bits, and a complete word becomes a command.
struct Frame {
  uint32_t in = 0, word = 0;
  int n = 0, sck = 0;
  uint16_t at = 0;
  int op = 0;
  static bool port(uint16_t a) { return (a & 0xff00) == 0x1000 && (a & 0x3e) == 0x20; }  // a FIFO: the address stays
  void next() { if (!port(at)) at++; }
  void rise(int mosi) {
    in = in << 1 | mosi;
    n++;
    if (n == 24) op = in >> 16 & 255, at = in;
    if (op == 1 && n > 24 && (n - 24) % 32 == 0) {
      command(WRITE_CHIP, at, in);
      next();
      look_at_clock();
    }
  }
  int miso() {
    if (op != 2 || n < 32) return 0;
    if ((n - 32) % 32 == 0) {
      word = command(READ_CHIP, at);
      next();
    }
    return word >> (31 - (n - 32) % 32) & 1;
  }
};
static Frame frame;
struct Pins {
  struct Clock {
    void operator=(int v) { if (v && !frame.sck) frame.rise(mosi); frame.sck = v; }
    static inline int mosi = 0;
  } host_sck;
  struct Data { void operator=(int v) { Clock::mosi = v; } } host_mosi;
  struct Select { void operator=(int v) { if (!v) frame = Frame(); } } host_cs_n;
  struct Answer { int operator&(int m) { return frame.miso() & m; } } host_miso;
};
static Pins pins_, *top = &pins_;

static void run(int) {}
static void tick() {
#ifdef SIM
  clocks(1);
#endif
  look_at_clock();
}

#include "../../demos/jtag-gdb/link.h"

static int listener = -1;

static void serve(int port) {
  sockaddr_in a{};
  int one = 1;
  listener = socket(AF_INET, SOCK_STREAM, 0);
  setsockopt(listener, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
  a.sin_family = AF_INET;
  a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  a.sin_port = htons(port);
  if (bind(listener, (sockaddr *)&a, sizeof a) || listen(listener, 1)) { perror("JTAG port"); exit(1); }
}

// One look at OpenOCD, as in the harness of the demos. True if there was something to do.
static bool jtag() {
  if (listener < 0) return false;
  if (client < 0) {
    pollfd p{listener, POLLIN, 0};
    if (poll(&p, 1, 0) <= 0) return false;
    int one = 1;
    client = accept(listener, nullptr, nullptr);
    setsockopt(client, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
    fcntl(client, F_SETFL, O_NONBLOCK);
  }
  static char buf[65536];
  bool got = false;
  ssize_t n;
  while ((n = recv(client, buf, sizeof buf, 0)) > 0) {
    for (ssize_t i = 0; i < n; i++) bitbang_char(buf[i]);
    got = true;
  }
  if (n == 0) { close(client); client = -1; return false; }
  drain_backlog();
  if (!got && tx_queue.empty() && in_flight.empty()) flush_for_reads();
  if (tx_queue.empty() && in_flight.empty()) return got;
  service_chip();
  return true;
}

// The devices on the bus: what they hold before the program starts.
static void fill(int slot, int address, bool page, const uint8_t *value, const uint8_t *fixed) {
  for (int r = 0; r < 256; r++) {
    put_register(FILL + slot, r << 8 | value[r]);
    put_register(FILL + slot, 1 << 16 | r << 8 | fixed[r]);
  }
  put_register(CONF + slot, page << 8 | 1 << 7 | address);
}
static bool fill_devices(const char *name) {
  uint8_t value[2][256] = {}, fixed[2][256] = {};
  int address[2] = {0, 0}, used = 0;
  if (!name || !*name) {                      // demos/breakpoints/devices.h: a 24C02 and an LM75
    Eeprom eeprom;
    Lm75 lm75;
    memcpy(value[0], eeprom.mem, 256);
    // The LM75 has two bytes for each pointer. The programs read the first one of the temperature and write the
    // alarm, and never read that back. So its registers can lie side by side here
    value[1][0] = lm75.reg[0][0];
    address[0] = eeprom.address, address[1] = lm75.address;
  } else {
    auto found = TABLE.find(name);
    if (found == TABLE.end()) return false;
    const Entry &e = found->second;
    Table table(e);
    memcpy(value[0], table.reg, 256);
    for (auto &r : e.fixed) fixed[0][r.first] = 1;
    address[0] = e.address;
    for (auto &a : e.answers) {
      if (used == 2) { fprintf(stderr, "top.v has room for two answers\n"); return false; }
      put_register(TURNS + used++, (uint32_t)a.first.first << 24 | a.first.second << 16 | a.second.first << 8 | a.second.second);
    }
  }
  // A planted fault: PLANT=SLOT:REGISTER:VALUE, a device that holds something else
  int slot, reg, v;
  if (getenv("PLANT") && sscanf(getenv("PLANT"), "%i:%i:%i", &slot, &reg, &v) == 3) value[slot & 1][reg & 255] = v;
  for (int k = 0; k < 2; k++)
    if (address[k]) fill(k, address[k], k == 0 && (!name || !*name), value[k], fixed[k]);
  if (used) put_register(CONF, (used == 2 ? 3 : 1) << 16 | 1 << 7 | address[0]);
  return true;
}

static void reset() {
  put_register(CTRL, HOLD_CHIP | HOLD_SOC | HOLD_DEVICE);
  put_register(TEST, 0);
  put_register(CONF, 0);
  put_register(CONF + 1, 0);
}
static void wait_clocks(uint32_t n) {
  uint32_t start = get_register(TICKS);
#ifdef SIM
  clocks(n);
#endif
  while (get_register(TICKS) - start < n) ;
}

static std::string list(const uint64_t *v) {
  char text[120];
  snprintf(text, sizeof text, "[%llu, %llu, %llu, %llu]", (unsigned long long)v[0], (unsigned long long)v[1],
           (unsigned long long)v[2], (unsigned long long)v[3]);
  return text;
}
static void count_edges(uint64_t *v) { for (int k = 0; k < 4; k++) v[k] = get_register(EDGES + k); }

static int check(int words) {
  // Random words into the program memory of the chip and back, through the same scans as everything else
  reset();
  put_register(CTRL, HOLD_SOC | HOLD_DEVICE);
  int wrong = 0;
  double began = now();
  for (int k = 0; k < words; k += 512) {
    std::vector<uint32_t> sent;
    for (int a = 0; a < 512; a++) sent.push_back((uint32_t)rand() << 16 ^ rand());
    for (int a = 0; a < 512; a++) command(WRITE_CHIP, a, sent[a]);
    for (int a = 0; a < 512; a++) wrong += command(READ_CHIP, a) != sent[a];
  }
  double each = (now() - began) / (2 * words) * 1e6;
  // The steps of a counter on the four wires: every edge has to be in the recording, in order
#ifdef SIM
  const uint32_t steps = 3000;
#else
  const uint32_t steps = 60000;
#endif
  put_register(CTRL, HOLD_SOC | HOLD_DEVICE);
  witness.out = tmpfile();
  record_start();
  put_register(CTRL, HOLD_SOC | HOLD_DEVICE | DRIVE);
  record_go();
  int rounds = 5;
  for (int k = 0; k < rounds; k++) {
    put_register(TEST, steps);
    while (get_register(CTRL) & TESTING) {
      record_service();
#ifdef SIM
      clocks(1000);
#endif
    }
  }
  record_stop();
  put_register(CTRL, HOLD_CHIP | HOLD_SOC | HOLD_DEVICE);
  rewind(witness.out);
  unsigned long long t;
  int v, last = -1, order = 0, seen = 0;
  while (fscanf(witness.out, "%llu %d", &t, &v) == 2) {
    // From one step to the next, and from the last step of a round to its first. The two pairs of
    // wires can be a sample apart
    if (last >= 0) seen++;
    last = v;
  }
  uint64_t want[4];
  for (int b = 0; b < 4; b++) {
    want[b] = 0;
    for (int k = 0; k < rounds; k++) {
      want[b] += steps >> b;
      if (steps >> b & 1) want[b]++;                   // back to the start of the next round
    }
    if (steps >> b & 1) want[b]--;                     // not after the last one
    order += want[b] != witness.edges[b];
  }
  bool good = !wrong && !order;
  printf("{\"check\": \"%s\", \"words\": %d, \"wrong\": %d, \"us_each\": %.1f, \"scans\": %llu, \"bad_answers\": %llu, \"repeats\": %llu, "
         "\"edges\": %s, \"expected\": %s}\n", good ? "pass" : "FAIL", words, wrong, each, (unsigned long long)scans,
         (unsigned long long)bad_answers, (unsigned long long)repeats, list(witness.edges).c_str(), list(want).c_str());
  close_pins();
  return !good;
}

int main(int argc, char **argv) {
  signal(SIGPIPE, SIG_IGN);
  signal(SIGINT, SIG_IGN);                             // Ctrl-C is for the program that started this one
  if (argc >= 2 && !strcmp(argv[1], "check")) {
    open_board();
    return check(argc > 2 ? atoi(argv[2]) : 20480);
  }
  if (argc == 2 && !strcmp(argv[1], "idle")) {
    open_board();
    reset();
    close_pins();
    return 0;
  }
  const char *name = getenv("DEVICE");
  if (argc != 3) { fprintf(stderr, "[DEVICE=name] board WAVEFILE JTAG_PORT\n"); return 2; }
  std::string file = argv[1];
  open_board();
  reset();                                             // the RAM of the microcontroller fills now (ram.v)
  if (!fill_devices(name)) { fprintf(stderr, "no device %s in demos/real-bugs/devices.h\n", name); return 2; }
  wait_clocks(40000);
  if (file != "-" && !(witness.out = fopen(argv[1], "w"))) { perror(argv[1]); return 1; }
  record_start();
  put_register(CTRL, HOLD_CHIP | HOLD_SOC | DRIVE);
  record_go();
  put_register(CTRL, DRIVE);
  check_timing = getenv("H2_CHECK") != nullptr;
  if (atoi(argv[2])) serve(atoi(argv[2]));
  std::string line;
  while (std::getline(std::cin, line)) {
    std::istringstream in(line);
    std::string cmd, arg, answer;
    in >> cmd;
    if (cmd == "i" || cmd == "j") {
      int n;
      in >> n;
      look_at_clock();
      uint64_t end = sim_clocks + n;
      do {
        if (!jtag()) {
#ifdef SIM
          clocks(64);
#endif
          ask();                                       // is the interrupt there?
        }
        look_at_clock();
      } while (sim_clocks < end && !(cmd == "j" && irq));
    } else if (cmd == "s") {
      in >> arg;
      char hex[3];
      spi_begin();
      for (size_t i = 0; i + 1 < arg.size(); i += 2) {
        snprintf(hex, 3, "%02x", spi_byte(std::stoi(arg.substr(i, 2), nullptr, 16)));
        answer += hex;
      }
      spi_end();
    } else if (cmd == "c") {
      answer = std::to_string(get_register(TCKS)) + " in " + std::to_string(words_sent) + " words, " +
               std::to_string(spi_frames) + " SPI frames";
    }
    record_service();
    look_at_clock();
    printf("%llu %d 0 %s\n", (unsigned long long)sim_clocks, irq, answer.c_str());
    fflush(stdout);
  }
  // The end. The edges that the FPGA counted, before and after the last part of the recording
  uint64_t before[4], after[4];
  count_edges(before);
  bool clash = get_register(CTRL) & CLASH;
  record_stop();
  count_edges(after);
  bool complete = true;
  for (int k = 0; k < 4; k += 2) complete &= before[k] <= witness.edges[k] && witness.edges[k] <= after[k];
  reset();
  close_pins();
  if (witness.out) {
    fclose(witness.out);
    std::string about = file.substr(0, file.rfind('/') + 1) + "witness.json";
    if (FILE *f = fopen(about.c_str(), "w")) {
      fprintf(f, "{\"complete\": %s, \"recorded\": %s, \"counted\": %s, \"counted_after\": %s, \"clash\": %s, \"seconds\": %.2f, "
              "\"scans\": %llu, \"bad_answers\": %llu, \"repeats\": %llu, \"planted\": %llu}\n", complete ? "true" : "false",
              list(witness.edges).c_str(), list(before).c_str(), list(after).c_str(), clash ? "true" : "false", sim_clocks / 60e6,
              (unsigned long long)scans, (unsigned long long)bad_answers, (unsigned long long)repeats, (unsigned long long)planted);
      fclose(f);
    }
  }
  _exit(0);                                            // not waiting for the threads of the recorder
}
