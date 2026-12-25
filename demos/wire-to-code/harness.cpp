// The board of demos/wire-to-code. The Verilator model is w2c_top: the chip and
// a Hazard3 microcontroller that share a clock. This file adds what is outside:
//
//   - the sensor and the EEPROM on the I2C bus (../breakpoints/devices.h)
//   - the host's SPI. Two programs use it in turn: bench.py, frame by frame,
//     and OpenOCD, whose JTAG clocks go through engine 0 (../jtag-gdb/link.h)
//
// Commands on stdin, one answer line each: "CLOCKS IRQ BUSY ANSWER", as
// breakpoints/harness.cpp gives them. BUSY is always 0.
//   i N     run N clocks and serve OpenOCD meanwhile
//   j N     the same, but stop as soon as the chip raises its interrupt
//   s HEX   one host SPI frame; answers with the MISO bytes
//   t MILLIDEGREES   the temperature of the sensor
//   c       JTAG clocks so far, and what they took
// Changes on the I2C lines go to the file argv[1] as "CLOCK LINES".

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
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include "../breakpoints/devices.h"
#include "Vw2c_top.h"
#include "verilated.h"

static Vw2c_top *top;
static uint64_t sim_clocks = 0, tck_rises = 0;
static FILE *wave;
static Lm75 lm75;
static Eeprom eeprom;
static int last_lines = -1, was_tck = 0;

static void tick() {
  top->clk = 0;
  top->eval();
  top->clk = 1;
  top->eval();
  sim_clocks++;
  int lines = top->lines;
  if (top->clash) { fprintf(stderr, "the chip drove a line high\n"); exit(1); }
  if (lines != last_lines) {
    fprintf(wave, "%llu %d\n", (unsigned long long)sim_clocks, lines);
    last_lines = lines;
  }
  lm75.clock(lines >> 2 & 1, lines >> 3 & 1);
  eeprom.clock(lines >> 2 & 1, lines >> 3 & 1);
  top->device_sda = lm75.pull.sda || eeprom.pull.sda;
  if (top->jtag_tck && !was_tck) tck_rises++;
  was_tck = top->jtag_tck;
}

static void run(int n) { while (n-- > 0) tick(); }

#include "../jtag-gdb/link.h"

static int listener = -1;

static void serve(int port) {
  sockaddr_in a{};
  int one = 1;
  listener = socket(AF_INET, SOCK_STREAM, 0);
  setsockopt(listener, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
  a.sin_family = AF_INET;
  a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  a.sin_port = htons(port);
  if (bind(listener, (sockaddr *)&a, sizeof a) || listen(listener, 1)) {
    perror("harness: JTAG port");
    exit(1);
  }
}

// One look at OpenOCD. True if there was something to do.
static bool jtag() {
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

int main(int argc, char **argv) {
  if (argc != 3) { fprintf(stderr, "harness WAVEFILE JTAG_PORT\n"); return 2; }
  signal(SIGPIPE, SIG_IGN);
  wave = fopen(argv[1], "w");
  top = new Vw2c_top;
  top->host_cs_n = 1;
  top->rst_n = 1;
  top->eval();
  top->rst_n = 0;
  run(20);
  top->rst_n = 1;
  run(20);
  serve(atoi(argv[2]));
  std::string line;
  while (std::getline(std::cin, line)) {
    std::istringstream in(line);
    std::string cmd, arg, answer;
    in >> cmd;
    if (cmd == "i" || cmd == "j") {
      int n;
      in >> n;
      uint64_t end = sim_clocks + n;
      while (sim_clocks < end && !(cmd == "j" && top->host_irq))
        if (!jtag()) run(64);
    } else if (cmd == "s") {
      in >> arg;
      char hex[3];
      spi_begin();
      for (size_t i = 0; i + 1 < arg.size(); i += 2) {
        snprintf(hex, 3, "%02x", spi_byte(std::stoi(arg.substr(i, 2), nullptr, 16)));
        answer += hex;
      }
      spi_end();
    } else if (cmd == "t") {
      int t;
      in >> t;
      lm75.reg[0][0] = t / 1000;
      lm75.reg[0][1] = t % 1000 >= 500 ? 0x80 : 0;
    } else if (cmd == "c") {
      answer = std::to_string(tck_rises) + " in " + std::to_string(words_sent) + " words, " +
               std::to_string(spi_frames) + " SPI frames";
    }
    printf("%llu %d 0 %s\n", (unsigned long long)sim_clocks, top->host_irq, answer.c_str());
    fflush(stdout);
  }
  fclose(wave);
  return 0;
}
