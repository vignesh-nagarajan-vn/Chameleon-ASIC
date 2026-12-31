// The witness: a recording of the four wires, made outside the FPGA. The programmable part of the I/O chip of
// a Raspberry Pi 5 (PIO) looks at two pairs of pins every 200 ns, and Linux carries the samples away. How to
// use it was learned with fpga/acorn/pi/wave.c, on five boards.
//
// The interface to the kernel is misc/rp1_pio_if.h (GPL-2.0 WITH Linux-syscall-note), which the few
// structures below repeat, because not every Raspberry Pi has the file.
//
// What comes out is lines.txt of the demos: "CLOCK LINES" for every change, in clocks of 60 MHz. If a buffer
// came too late, samples are missing. Then the number of edges differs from the one that the FPGA counted, and
// main.cpp says so.
#pragma once

#include <cstdint>
#include <cstdio>
#include <vector>

static const int SAMPLE = 12;  // clocks of 60 MHz: 200 ns, which are 40 of the 200 MHz of the Pi's PIO

struct Witness {
  FILE *out = nullptr;
  std::vector<std::pair<uint64_t, int>> side[2];  // changes that wait for the other side
  uint64_t at[2] = {0, 0};                        // samples seen
  int level[2] = {-1, -1}, lines = -1;
  uint64_t edges[4] = {0, 0, 0, 0};

  // One sample of one side, {SDA, SCL}
  void sample(int k, int v) {
    if (v != level[k]) {
      if (level[k] >= 0) for (int b = 0; b < 2; b++) edges[2 * k + b] += (v ^ level[k]) >> b & 1;
      side[k].push_back({at[k], v});
      level[k] = v;
    }
    at[k]++;
  }

  // Put the two sides into one list, as far as both are known
  void merge() {
    uint64_t known = at[0] < at[1] ? at[0] : at[1];
    size_t i[2] = {0, 0};
    static int last[2] = {3, 3};
    for (;;) {
      uint64_t t = known;
      for (int k = 0; k < 2; k++) if (i[k] < side[k].size() && side[k][i[k]].first < t) t = side[k][i[k]].first;
      if (t == known) break;
      for (int k = 0; k < 2; k++) if (i[k] < side[k].size() && side[k][i[k]].first == t) last[k] = side[k][i[k]++].second;
      int v = last[0] | last[1] << 2;
      if (v != lines && out) fprintf(out, "%llu %d\n", (unsigned long long)t * SAMPLE, v);
      lines = v;
    }
    for (int k = 0; k < 2; k++) side[k].erase(side[k].begin(), side[k].begin() + i[k]);
  }
};

static Witness witness;

#ifdef SIM
static bool recording = false;
static void each_clock(unsigned wires) {
  if (!recording || sim_time % SAMPLE) return;
  // A planted fault: the recorder is deaf for 40 us in every 2 ms, as if a buffer came too late
  static const bool deaf = getenv("DEAF");
  if (deaf && sim_time % 120000 < 2400) return;
  witness.sample(0, wires & 3);
  witness.sample(1, wires >> 2 & 3);
}
static void record_start() {}
static void record_go() { recording = true; }
static void record_service() { witness.merge(); }
static void record_stop() { clocks(6000); recording = false; witness.merge(); }
#else
#include <pthread.h>
#include <sys/ioctl.h>
#include <sys/mman.h>

namespace pio {
struct program { uint16_t count, origin, code[32]; };
struct mask { uint16_t mask; };
struct init { uint16_t sm, pc; uint32_t clkdiv, execctrl, shiftctrl, pinctrl; };
struct one { uint16_t sm; };
struct dirs { uint16_t sm, spare; uint32_t dirs, mask; };
struct enable { uint16_t mask; uint8_t on, spare; };
struct function { uint16_t gpio, fn; };
struct set { uint16_t gpio, value; };
struct config { uint16_t sm, dir; uint32_t size, count; };
struct move { uint16_t sm, dir; uint32_t bytes; void *data; };
#define PIO(n, type) _IOW(102, n, struct pio::type)
}  // namespace pio

// PIO asks for at most 32 samples of 1 pin in a word. Two pins are 16 samples, 3.2 us, and eight words fit into
// its store. A buffer is 32 KiB: 105 ms. The kernel gives up on a buffer that takes a second.
static const uint32_t BUFFER = 32768, OLD = 8;         // bytes. Words at the start that are left from before
static const uint32_t MOST = 1u << 30;                 // bytes for one side: 14 minutes
static const uint32_t EMPTY = 0x99999999;              // both wires change every 200 ns: not a bus
static const int AHEAD = 32;                           // buffers that are marked EMPTY before they fill
static int pio_fd = -1;
static uint32_t *store[2];
static uint32_t marked[2], used[2];                    // buffers

static void pio_ask(unsigned long request, void *args, const char *what) {
  if (ioctl(pio_fd, request, args) < 0) { perror(what); exit(1); }
}
static void *record_side(void *side) {
  int k = (int)(intptr_t)side;
  pio::move m = {(uint16_t)k, 1, MOST, store[k]};
  ioctl(pio_fd, PIO(2, move), &m);                     // ends with a timeout, after the machines have stopped
  return nullptr;
}
static void mark(int k) {
  for (; marked[k] < used[k] + AHEAD && marked[k] < MOST / BUFFER; marked[k]++)
    for (uint32_t w = 0; w < BUFFER / 4; w++) store[k][marked[k] * (BUFFER / 4) + w] = EMPTY;
}
static void take(int k, bool all) {
  const uint32_t n = BUFFER / 4;
  while (used[k] + 1 < marked[k]) {
    uint32_t *b = store[k] + used[k] * n;
    // The kernel copies one buffer after the other. This one is complete when the next one has begun
    if (((volatile uint32_t *)b)[all ? 0 : n] == EMPTY) break;
    __sync_synchronize();
    for (uint32_t w = used[k] ? 0 : OLD; w < n; w++) {
      uint32_t v = b[w];
      if (v == (uint32_t)witness.level[k] * 0x55555555u) { witness.at[k] += 16; continue; }
      for (int s = 0; s < 32; s += 2) witness.sample(k, v >> s & 3);
    }
    madvise(b, BUFFER, MADV_DONTNEED);
    used[k]++;
    mark(k);
  }
}
static void record_service() {
  static double last = 0;
  if (now() - last < 0.05) return;
  last = now();
  take(0, false);
  take(1, false);
  witness.merge();
}
static void record_start() {
  static const int base[2] = {14, 3};                  // GPIO 14 and 15, 3 and 4
  if ((pio_fd = open("/dev/pio0", O_RDWR)) < 0) { perror("/dev/pio0"); exit(1); }
  pio::mask claim = {3};
  pio_ask(PIO(20, mask), &claim, "PIO claim");
  pio::program code = {1, 0, {0x4002}};                // in pins, 2
  pio_ask(PIO(11, program), &code, "PIO program");
  for (int k = 0; k < 2; k++) {
    pio::init start = {(uint16_t)k, 0, 40u << 16, 0, 1u << 31 | 1 << 18 | 1 << 16, (uint32_t)base[k] << 15};
    pio::one clear = {(uint16_t)k};
    pio::config buffers = {(uint16_t)k, 1, BUFFER, 4};
    pio::dirs in = {(uint16_t)k, 0, 0, 3u << base[k]};
    pio_ask(PIO(30, init), &start, "PIO init");
    pio_ask(PIO(33, one), &clear, "PIO clear");
    pio_ask(PIO(3, config), &buffers, "PIO buffers");
    pio_ask(PIO(36, dirs), &in, "PIO directions");
    for (int p = base[k]; p < base[k] + 2; p++) {
      pio::set on = {(uint16_t)p, 1};
      pio::function to = {(uint16_t)p, 7};
      pio_ask(PIO(56, set), &on, "PIO input");
      pio_ask(PIO(51, function), &to, "PIO pin");
    }
    store[k] = (uint32_t *)mmap(nullptr, MOST, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
    if (store[k] == MAP_FAILED) { perror("memory for the recording"); exit(1); }
    mark(k);
  }
}
static void record_go() {                              // after the FPGA drives the wires
  static pthread_t thread[2];
  for (int k = 0; k < 2; k++) pthread_create(&thread[k], nullptr, record_side, (void *)(intptr_t)k);
  usleep(20000);
  pio::enable start = {3, 1, 0};
  pio_ask(PIO(37, enable), &start, "PIO start");
  usleep(1000);                                        // take() skips the first 8 words, 25.6 us. Nothing may move on the wires before that
}
static void record_stop() {
  usleep(350000);                                      // three buffers more
  record_service();
  pio::enable stop = {3, 0, 0};
  pio_ask(PIO(37, enable), &stop, "PIO stop");
  usleep(20000);
  take(0, true);
  take(1, true);
  witness.merge();
}
#endif
