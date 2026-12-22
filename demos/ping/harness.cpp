// The cable between a Linux TAP device and Chameleon's 10BASE-T pins.
//
// The Verilator model is the chip's top module. At the start this file plays
// the host board: it loads programs/ping over the SPI pins and starts two
// engines. Then it lets go of the SPI and only moves the line:
//   Linux -> chip  the frame gets its preamble and FCS and goes to ui_in[0]
//                  as Manchester edges, timed by a clock 100 ppm fast
//   chip -> Linux  uo_out[1:0] is decoded back into a frame, and only a frame
//                  with a good FCS goes to Linux
// It never looks into a frame. ARP and ICMP answers come from the chip.
// Line code from IEEE 802.3 clauses 3, 7 and 14.
//
//   harness LOADFILE TAP PCAP      SIGTERM ends it and prints the counts

#include <arpa/inet.h>
#include <fcntl.h>
#include <linux/if.h>
#include <linux/if_tun.h>
#include <signal.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>

#include "Vtt_um_vignesh_nagarajan_vn_chameleon.h"
#include "verilated.h"

typedef std::vector<uint8_t> Frame;

static Vtt_um_vignesh_nagarajan_vn_chameleon *top;
static uint64_t clocks = 0;
static const double NS = 1000.0 / 60;       // one chip clock
static volatile sig_atomic_t stop = 0;

static uint32_t crc32(const uint8_t *p, size_t n) {
  uint32_t c = 0xFFFFFFFF;
  while (n--) {
    c ^= *p++;
    for (int k = 0; k < 8; k++) c = c >> 1 ^ (c & 1 ? 0xEDB88320 : 0);
  }
  return ~c;
}

// Linux -> chip ------------------------------------------------------------
struct Edge { double ns; int level; };
static std::deque<Edge> wire;               // edges still to come
static double free_at = 0;                  // when the line may be used again
static uint64_t to_chip = 0;

static void send_frame(Frame f) {
  const double half = 50 / 1.0001;
  if (f.size() < 60) f.resize(60);
  uint32_t fcs = crc32(f.data(), f.size());
  for (int k = 0; k < 4; k++) f.push_back(fcs >> 8 * k);
  Frame all(7, 0x55);
  all.push_back(0xD5);
  all.insert(all.end(), f.begin(), f.end());
  double t = std::max(free_at, clocks * NS + 1000);
  int level = 0;
  auto go = [&](int v) {
    if (v != level) wire.push_back({t, level = v});
    t += half;
  };
  for (uint8_t b : all)
    for (int k = 0; k < 8; k++) {
      int bit = b >> k & 1;                 // 1 is low, then high
      go(!bit);
      go(bit);
    }
  go(1);                                    // TP_IDL, 300 ns high
  t += 250;
  wire.push_back({t, 0});
  free_at = t + 9600;                       // gap between frames
  to_chip++;
}

// Chip -> Linux ------------------------------------------------------------
// The first low level is the first half of the first preamble bit. A cell is
// 6 clocks; its halves are read at clocks 1 and 4.
static int cell = -1, first_half = 0;
static bool ended = false;
static int high_clocks = 0;
static std::vector<int> bits;
static uint64_t pulses = 0, bad_frames = 0;
static std::deque<Frame> from_chip;

static void end_frame() {
  Frame f;
  static const uint64_t PREAMBLE = 0xD555555555555555;
  uint64_t head = 0;
  for (int i = 0; i < 64 && i < (int)bits.size(); i++) head |= (uint64_t)bits[i] << i;
  for (size_t i = 64; i + 8 <= bits.size(); i += 8) {
    int b = 0;
    for (int k = 0; k < 8; k++) b |= bits[i + k] << k;
    f.push_back(b);
  }
  bool good = head == PREAMBLE && bits.size() % 8 == 0 && f.size() >= 64;
  if (good) {
    uint32_t fcs = 0;
    for (int k = 0; k < 4; k++) fcs |= (uint32_t)f[f.size() - 4 + k] << 8 * k;
    good = crc32(f.data(), f.size() - 4) == fcs;
  }
  bits.clear();
  if (!good) { bad_frames++; return; }
  f.resize(f.size() - 4);
  from_chip.push_back(f);
}

static void watch(int level) {              // +1, -1 or 0, once per clock
  if (cell < 0) {
    if (ended) {                            // TP_IDL, until the line is quiet
      if (level == 0) ended = false;
    } else if (level == -1) {
      cell = 0;
      high_clocks = 0;
    } else if (level == 1) {
      high_clocks++;
    } else {
      if (high_clocks == 6) pulses++;
      high_clocks = 0;
    }
    if (cell < 0) return;
  }
  if (cell == 1) first_half = level;
  if (cell == 4) {
    if (first_half * level == -1) {
      bits.push_back(level == 1);
    } else {
      end_frame();
      cell = -1;
      ended = true;
      return;
    }
  }
  cell = (cell + 1) % 6;
}

// The clock ----------------------------------------------------------------
static int rx = 0;

static void tick() {
  while (!wire.empty() && wire.front().ns <= clocks * NS) {
    rx = wire.front().level;
    wire.pop_front();
  }
  top->ui_in = (top->ui_in & ~1) | rx;
  top->clk = 0;
  top->eval();
  top->clk = 1;
  top->eval();
  clocks++;
  watch((top->uo_out & 1) - (top->uo_out >> 1 & 1));
}

static void run(int n) { while (n--) tick(); }

// Host SPI, 5 MHz (docs/host-interface.md) ---------------------------------
enum { MOSI = 5, SCK = 6, CS_N = 7, MISO = 7 };

static void pin(int n, int v) { top->ui_in = (top->ui_in & ~(1 << n)) | v << n; }

static uint8_t spi_byte(uint8_t out) {
  uint8_t in = 0;
  for (int b = 7; b >= 0; b--) {
    pin(MOSI, out >> b & 1);
    run(6);
    in = in << 1 | (top->uo_out >> MISO & 1);
    pin(SCK, 1);
    run(6);
    pin(SCK, 0);
  }
  return in;
}

static uint32_t spi(bool write, uint16_t addr, const std::vector<uint32_t> &words) {
  pin(CS_N, 0);
  run(6);
  spi_byte(write ? 1 : 2);
  spi_byte(addr >> 8);
  spi_byte(addr);
  if (!write) spi_byte(0);
  uint32_t got = 0;
  for (uint32_t w : words)
    for (int s = 24; s >= 0; s -= 8) got = got << 8 | spi_byte(w >> s);
  run(6);
  pin(CS_N, 1);
  run(12);
  return got;
}

// TAP ----------------------------------------------------------------------
static int open_tap(const char *name) {
  int fd = open("/dev/net/tun", O_RDWR | O_NONBLOCK);
  ifreq r = {};
  r.ifr_flags = IFF_TAP | IFF_NO_PI;
  strncpy(r.ifr_name, name, IFNAMSIZ - 1);
  if (fd < 0 || ioctl(fd, TUNSETIFF, &r) < 0) {
    perror("TAP device");
    exit(1);
  }
  return fd;
}

static FILE *pcap;

static void capture(const Frame &f) {
  uint64_t us = clocks / 60;                // chip time
  uint32_t h[4] = {(uint32_t)(us / 1000000), (uint32_t)(us % 1000000),
                   (uint32_t)f.size(), (uint32_t)f.size()};
  fwrite(h, 4, 4, pcap);
  fwrite(f.data(), 1, f.size(), pcap);
}

int main(int argc, char **argv) {
  if (argc != 4) { fprintf(stderr, "harness LOADFILE TAP PCAP\n"); return 2; }
  setvbuf(stdout, nullptr, _IOLBF, 0);
  signal(SIGTERM, [](int) { stop = 1; });
  signal(SIGINT, [](int) { stop = 1; });
  top = new Vtt_um_vignesh_nagarajan_vn_chameleon;
  top->ena = 1;
  top->ui_in = 1 << CS_N;
  top->uio_in = 0;
  top->rst_n = 0;
  run(10);
  top->rst_n = 1;
  run(10);

  // Lines of the load file: "write ADDR WORD..." and "read NAME ADDR".
  std::ifstream in(argv[1]);
  std::string line;
  std::vector<std::pair<std::string, int>> counters;
  int words = 0;
  while (std::getline(in, line)) {
    std::istringstream s(line);
    std::string what, name;
    uint32_t addr, w;
    s >> what >> std::hex;
    if (what == "read") {
      s >> name >> addr;
      counters.push_back({name, addr});
      continue;
    }
    std::vector<uint32_t> data;
    s >> addr;
    while (s >> w) data.push_back(w);
    words += data.size();
    spi(true, addr, data);
  }
  uint32_t id = spi(false, 0x1400, {0});
  printf("harness: chip ID 0x%08X, %d words loaded over SPI, SPI now idle\n", id, words);
  uint64_t loaded = clocks;

  pcap = fopen(argv[3], "wb");
  uint32_t head[6] = {0xA1B2C3D4, 4 << 16 | 2, 0, 0, 65535, 1};
  fwrite(head, 4, 6, pcap);
  int tap = open_tap(argv[2]);
  printf("harness: %s is wired to the chip\n", argv[2]);

  uint64_t to_linux = 0;
  while (!stop) {
    run(60);
    // One frame at a time: the kernel keeps the others in its queue.
    if (wire.empty() && clocks * NS > free_at) {
      Frame f(2048);
      ssize_t n = read(tap, f.data(), f.size());
      if (n > 0) {
        f.resize(n);
        capture(f);
        send_frame(f);
      }
    }
    while (!from_chip.empty()) {
      Frame f = from_chip.front();
      from_chip.pop_front();
      capture(f);
      if (write(tap, f.data(), f.size()) == (ssize_t)f.size()) to_linux++;
    }
  }
  fclose(pcap);
  double ms = (clocks - loaded) * NS / 1e6;
  printf("harness: %llu frames to the chip, %llu to Linux, %llu bad, %llu link pulses, "
         "%.1f ms of chip time\n", (unsigned long long)to_chip, (unsigned long long)to_linux,
         (unsigned long long)bad_frames, (unsigned long long)pulses, ms);
  for (auto &c : counters)
    printf("chip: %s %u\n", c.first.c_str(), spi(false, c.second, {0}));
  printf("harness: HOST_STATUS 0x%x\n", spi(false, 0x1407, {0}));
  return 0;
}
