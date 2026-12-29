/* The host of the Acorn build, on the Raspberry Pi that carries the card. It moves the four JTAG
 * pins itself, through /dev/gpiomem0 of the Pi 5, and so reaches the registers of top.v.
 * It reads commands from stdin, one a line, and answers each with one line:
 *
 *   id                    what is there: magic, status
 *   ctrl N, map N, level N   registers of top.v
 *   tie N                 1: uio[2] and uio[6] are one wire, uio[3] and uio[7] another. 3: with uio[4] and uio[5]
 *   w ADDR WORD...        the chip's SPI port: write words (hex)
 *   r ADDR COUNT          read words
 *   q ADDR COUNT          the same in less than half the time: each scan brings back what the one before asked for,
 *                         and nobody asks whether the SPI port is done, but waits the 14 us that it needs
 *   g N                   read register N of top.v
 *   pins                  uio_oe, uio, uo, the four wires
 *   ticks                 the free clock, and the time of this computer in ns
 *   play FILE             every recording of a file; one line each, then "end"
 *
 *
 * With -DSIM the same program drives the Verilator model of top.v. */
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

enum { TMS = 8, TDO = 9, TDI = 10, TCK = 11 };

#ifdef SIM
void sim_pins(int tck, int tms, int tdi);
int sim_tdo(void);
void sim_idle(int clocks);
void sim_open(void);
void sim_wires(unsigned drive, unsigned value);
static int tms_ = 1, tdi_ = 0;
static void pins(int tck, int tms, int tdi) { tms_ = tms; tdi_ = tdi; sim_pins(tck, tms, tdi); }
static void rise(void) { sim_pins(1, tms_, tdi_); }
static int tdo(void) { return sim_tdo(); }
static void open_pins(void) { sim_open(); }
static void close_pins(void) {}
static void idle(int us) { sim_idle(us * 30); }
#else
#include <sys/file.h>
#include <sys/mman.h>
static volatile uint32_t *gpio, *rio;
static uint32_t shadow;
static int slow = 1;
#define MASK (1u << TMS | 1u << TDI | 1u << TCK)
static void put(uint32_t v) {
  rio[0x1000 / 4] = shadow ^ v; /* the XOR alias: other pins keep their level */
  shadow = v;
  for (int k = 0; k < slow; k++) rio[0x1000 / 4] = 0;
}
static void pins(int tck, int tms, int tdi) { put((uint32_t)tck << TCK | (uint32_t)tms << TMS | (uint32_t)tdi << TDI); }
static void rise(void) { put(shadow | 1u << TCK); }
static int tdo(void) { return rio[0x08 / 4] >> TDO & 1; }
static void open_pins(void) {
  int fd = open("/dev/gpiomem0", O_RDWR | O_SYNC);
  if (fd < 0) { perror("/dev/gpiomem0"); exit(1); }
  if (flock(fd, LOCK_EX | LOCK_NB)) { fprintf(stderr, "the JTAG pins are in use: load.sh or another chamhost runs\n"); exit(1); }
  gpio = mmap(NULL, 0x30000, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
  if (gpio == MAP_FAILED) { perror("mmap"); exit(1); }
  rio = gpio + 0x10000 / 4;
  if (getenv("SLOW")) slow = atoi(getenv("SLOW"));
  rio[0x3000 / 4] = MASK;                              /* low */
  rio[0x2004 / 4] = MASK;                              /* outputs */
  rio[0x3004 / 4] = 1u << TDO;
  for (int p = 8; p <= 11; p++) {
    gpio[(0x20000 + 4 + 4 * p) / 4] = 0x56;            /* input on, 4 mA, Schmitt trigger, pull-down */
    gpio[(8 * p + 4) / 4] = 0x85;                      /* function 5: these registers */
  }
}
static void close_pins(void) { rio[0x3004 / 4] = MASK; } /* inputs again */
static void idle(int us) { struct timespec t = {0, us * 1000L}; nanosleep(&t, NULL); }
#endif

static int bit(int tms, int tdi, int want) {
  int v = 0;
  pins(0, tms, tdi);
  if (want) v = tdo();
  rise();
  return v;
}
static void walk(const char *tms) { for (; *tms; tms++) bit(*tms - '0', 0, 0); }
static void ir(unsigned code) {
  walk("1100");
  for (int k = 0; k < 6; k++) bit(k == 5, code >> k & 1, 0);
  walk("10");
}
/* one scan of USER1; returns what came back */
static uint64_t scan(uint64_t out, int want) {
  uint64_t in = 0;
  walk("100");
  for (int k = 0; k < 40; k++) in |= (uint64_t)bit(k == 39, out >> k & 1, want) << k;
  walk("10000000");
  return in;
}
static void cmd(unsigned a, uint32_t d) { scan((uint64_t)a << 32 | d, 0); }
static uint32_t get(unsigned a) {
  uint64_t v;
  cmd(a, 0);
  v = scan((uint64_t)a << 32, 1);
  if (v >> 32 != a) { fprintf(stderr, "JTAG: asked for %02x, got %010llx\n", a, (unsigned long long)v); }
  return (uint32_t)v;
}
static uint32_t again(unsigned a) { /* a value that may move: read it until two reads agree closely */
  uint32_t x = get(a), y;
  while ((y = get(a)) - x > 1u << 20) x = y;
  return y;
}
static void spi_wait(void) { while (get(0x11) & 64) ; }
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }
static void settle(void) { /* a read waits for all writes before it. Then 20 us, in the simulation 20 idle steps */
#ifdef SIM
  idle(20);
#else
  tdo();
  for (double t = now() + 20e-6; now() < t;) ;
#endif
}
static int fixed(uint32_t a) { return (a & 0xff00) == 0x1000 && (a & 0x3e) == 0x20; } /* a FIFO port */

static void entries(const uint8_t *p, uint32_t n) { /* 72 bits each, one long scan */
  cmd(7, n);
  walk("100");
  for (uint32_t k = 0; k < n; k++, p += 9)
    for (int b = 0; b < 72; b++) bit(k == n - 1 && b == 71, p[b >> 3] >> (b & 7) & 1, 0);
  walk("10000000");
}

static int play_one(const char *name, const uint8_t *p, uint32_t n, uint32_t size) {
  uint32_t full, sent, pos, room, stalls = 0;
  double t0 = now(), limit = t0 + 60;
  for (uint32_t k = 0; k < n; k++) { /* twice the time at 30 MHz */
    uint32_t c;
    memcpy(&c, p + 9ull * k + 5, 4);
    limit += (c >> 1) / 15e6;
  }
  /* the memory of the chip is all zeros at the start, as in the simulation */
  cmd(1, 1u << 31);
  cmd(2, 1);
  cmd(4, 0x80);
  cmd(3, 0xfffff);
  cmd(10, 0);
  cmd(2, 0);
  for (int a = 0; a < 1024; a++) { cmd(5, a); cmd(6, 0); spi_wait(); }
  cmd(2, 1);
  cmd(8, 0);
  full = getenv("FULL") ? (uint32_t)atoi(getenv("FULL")) : size - 64;
  sent = n < full ? n : full;
  entries(p, sent);
  cmd(1, sent | (sent == n ? 1u << 31 : 0));
  cmd(2, 3);
  while (!(get(0x11) & 16)) {
    if (now() > limit) { printf("%s timeout pos %u\n", name, get(0x13)); cmd(1, 1u << 31); cmd(2, 1); return 1; }
    if (getenv("SHOW")) fprintf(stderr, "sent %u of %u, pos %u, status %x\n", sent, n, get(0x13), get(0x11));
    if (sent < n) {
      pos = get(0x13);
      while (get(0x13) != pos) pos = get(0x13);
      if (pos + 40 > sent) stalls++;
      room = pos + full - sent;
      if (room > n - sent) room = n - sent;
      if (room >= size / 8 || (room && room == n - sent)) {
        entries(p + 9ull * sent, room);
        sent += room;
        cmd(1, sent | (sent == n ? 1u << 31 : 0));
      }
    }
  }
  printf("%s clocks %llu wrong %u first %u want %06x got %06x entries %u stalls %u s %.2f\n", name,
         (unsigned long long)get(0x15) << 32 | get(0x14), get(0x16), get(0x17), get(0x18), get(0x19), n, stalls, now() - t0);
  return 0;
}

static void play(const char *path) {
  FILE *f = strcmp(path, "-") ? fopen(path, "rb") : stdin;
  uint32_t size = 1u << (get(0x11) >> 24), n;
  uint16_t len;
  char name[256];
  if (!f) { printf("no file\n"); return; }
  while (fread(&len, 2, 1, f) == 1 && len < sizeof name && fread(name, 1, len, f) == len && fread(&n, 4, 1, f) == 1) {
    uint8_t *p = malloc(9ull * n);
    name[len] = 0;
    if (!p || fread(p, 9, n, f) != n) { printf("%s short\n", name); free(p); break; }
    play_one(name, p, n, size);
    fflush(stdout);
    free(p);
  }
  if (f != stdin) fclose(f);
  printf("end\n");
}

int main(int argc, char **argv) {
  static char line[1 << 16];
  open_pins();
  walk("111110");
  ir(2);
  if (argc > 1) { play(argv[1]); close_pins(); return 0; }
  while (fgets(line, sizeof line, stdin)) {
    char *c = strtok(line, " \n"), *a = strtok(NULL, " \n");
    uint32_t n = a ? strtoul(a, NULL, 16) : 0;
    if (!c) continue;
    if (!strcmp(c, "id")) printf("%08x %08x", get(0x10), get(0x11));
    else if (!strcmp(c, "ctrl")) cmd(2, n);
    else if (!strcmp(c, "map")) cmd(3, n);
    else if (!strcmp(c, "level")) cmd(4, n);
    else if (!strcmp(c, "limit")) cmd(1, n);
    else if (!strcmp(c, "tie")) cmd(10, n);
    else if (!strcmp(c, "flash")) cmd(11, n);
    else if (!strcmp(c, "w")) {
      while ((a = strtok(NULL, " \n"))) {
        cmd(5, n);
        cmd(6, strtoul(a, NULL, 16));
        spi_wait();
        if (!fixed(n)) n++;
      }
    } else if (!strcmp(c, "r")) {
      a = strtok(NULL, " \n");
      for (int k = a ? strtoul(a, NULL, 16) : 1; k; k--) {
        cmd(5, n);
        cmd(9, 0);
        spi_wait();
        printf("%08x ", get(0x12));
        if (!fixed(n)) n++;
      }
    } else if (!strcmp(c, "q")) {
      a = strtok(NULL, " \n");
      for (int k = a ? strtoul(a, NULL, 16) : 1, first = 1; k >= 0; k--, first = 0) {
        uint64_t v = scan((uint64_t)5 << 32 | n, !first);
        if (!first) printf(v >> 32 == 0x12 ? "%08x " : "? ", (uint32_t)v);
        if (!k) break;
        cmd(9, 0);
        cmd(0x12, 0);
        settle();
        if (!fixed(n)) n++;
      }
    } else if (!strcmp(c, "g")) printf("%08x", get(n));
    else if (!strcmp(c, "pins")) printf("%08x", get(0x1a));
    else if (!strcmp(c, "ticks")) {
      uint32_t t = again(0x1b);
      printf("%u %.0f", t, now() * 1e9);
    } else if (!strcmp(c, "idle")) idle(n);
#ifdef SIM
    else if (!strcmp(c, "wires")) { a = strtok(NULL, " \n"); sim_wires(n, strtoul(a, NULL, 16)); }
#endif
    else if (!strcmp(c, "play")) play(a);
    else printf("? %s", c);
    printf("\n");
    fflush(stdout);
  }
  close_pins();
  return 0;
}
