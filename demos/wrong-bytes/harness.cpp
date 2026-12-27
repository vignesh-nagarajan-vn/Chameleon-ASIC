// The board of demos/wrong-bytes: the one of ../wire-to-code (the chip and a
// Hazard3 microcontroller) with one device of models.h on the I2C bus.
//
//   DEVICE=name harness WAVEFILE JTAG_PORT     port 0: no OpenOCD. The file can be -
//
// Commands on stdin, one answer line each: "CLOCKS IRQ BUSY ANSWER", as
// breakpoints/harness.cpp gives them. BUSY is always 0.
//   i N        run N clocks and serve OpenOCD meanwhile
//   j N        the same, but stop as soon as the chip raises its interrupt
//   s HEX      one host SPI frame; answers with the MISO bytes
//   l FILE     put a program into the microcontroller's RAM. It starts at once
//   p ADDR N   N words of that RAM, without the program noticing
//   d          the settings of the device, as models.h gives them
//   c          JTAG clocks so far, and what they took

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

#include "Vw2c_top.h"
#include "Vw2c_top___024root.h"
#include "models.h"
#include "verilated.h"

static Vw2c_top *top;
static uint64_t sim_clocks = 0, tck_rises = 0;
static FILE *wave;
static Model *device;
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
    if (wave) fprintf(wave, "%llu %d\n", (unsigned long long)sim_clocks, lines);
    last_lines = lines;
  }
  device->clock(lines >> 2 & 1, lines >> 3 & 1);
  top->device_sda = device->pull.sda;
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

int main(int argc, char **argv) {
  const char *name = getenv("DEVICE");
  if (argc != 3 || !name || !(device = make_device(name))) {
    fprintf(stderr, "DEVICE=name harness WAVEFILE JTAG_PORT\n");
    return 2;
  }
  signal(SIGPIPE, SIG_IGN);
  wave = std::string(argv[1]) == "-" ? nullptr : fopen(argv[1], "w");
  top = new Vw2c_top;
  auto &ram = top->rootp->w2c_top__DOT__soc__DOT__ram__DOT__mem;
  const uint32_t words = sizeof(ram) / 4;
  top->host_cs_n = 1;
  top->rst_n = 1;
  top->eval();
  top->rst_n = 0;
  run(20);
  top->rst_n = 1;
  run(20);
  if (atoi(argv[2])) serve(atoi(argv[2]));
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
    } else if (cmd == "l") {
      in >> arg;
      FILE *f = fopen(arg.c_str(), "rb");
      uint32_t w = 0, a = 0;
      if (!f) { perror(arg.c_str()); return 1; }
      for (; fread(&w, 1, 4, f) > 0 && a < words; w = 0) ram[a++] = w;
      fclose(f);
      while (a < words) ram[a++] = 0xA5A5A5A5;  // so that a wild write shows
      answer = std::to_string(words * 4);
    } else if (cmd == "p") {
      uint32_t a, n;
      char hex[9];
      in >> std::hex >> a >> std::dec >> n;
      for (uint32_t i = 0; i < n; i++) {
        snprintf(hex, 9, "%08x", ram[(a / 4 + i) % words]);
        answer += hex;
      }
    } else if (cmd == "d") {
      answer = device->settings();
    } else if (cmd == "c") {
      answer = std::to_string(tck_rises) + " in " + std::to_string(words_sent) + " words, " +
               std::to_string(spi_frames) + " SPI frames";
    }
    printf("%llu %d 0 %s\n", (unsigned long long)sim_clocks, top->host_irq, answer.c_str());
    fflush(stdout);
  }
  if (wave) fclose(wave);
  return 0;
}
