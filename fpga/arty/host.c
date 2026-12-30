/* The host of the Arty build, on the Raspberry Pi whose USB port the board is on. It moves the JTAG
 * pins through the board's FT2232H (its first half, the one that openFPGALoader uses too), with
 * nothing but the kernel's usbdevfs, and so reaches the registers of top.v.
 * It reads commands from stdin, one a line, and answers each with one line:
 *
 *   id                    what is there: magic, status
 *   ctrl N                1: hold the chip in reset, 0: let it run
 *   phy N                 0: hold the PHY in reset, 1: let it run
 *   w ADDR WORD...        the chip's SPI port: write words (hex)
 *   r ADDR COUNT          read words
 *   g N                   read register N of top.v
 *   watch N               arm the recording of the watcher: 1 starts at RX_DV, 2 at TX_EN, 4 at MDC, +8 every 4th clock
 *   look AT COUNT         samples of it
 *
 * With -DSIM the same program drives the Verilator model of the board, and has more commands:
 *   frame PRE GAP HEX     a frame from the cable: nibbles of preamble before the SFD, nibbles of silence after it
 *   got                   the frames that the PHY got from the chip, each with its time in ns and its preamble
 *   run US                let the board run
 *   state                 time, link, broken times
 *
 * The JTAG part follows fpga/acorn/host.c. */
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#ifdef SIM
void sim_pins(int tck, int tms, int tdi);
int sim_tdo(void);
void sim_idle(int us);
void sim_open(void);
void sim_frame(int pre, const char *hex, int gap);
int sim_busy(void);
void sim_got(void);
void sim_state(void);
static uint64_t back;
static int nback;
static void open_pins(void) { sim_open(); }
static void close_pins(void) {}
static void flush(void) {}
static void bit(int tms, int tdi, int want) {
  sim_pins(0, tms, tdi);
  if (want) back |= (uint64_t)sim_tdo() << nback++;
  sim_pins(1, tms, tdi);
}
static uint64_t bits_back(void) { uint64_t v = back; back = 0; nback = 0; return v; }
#else
#include <dirent.h>
#include <errno.h>
#include <linux/usbdevice_fs.h>
#include <sys/file.h>
#include <sys/ioctl.h>
static int usb = -1, len = 0, wanted = 0;
static uint8_t out[4096];
static void die(const char *what) { perror(what); exit(1); }
static void control(int request, int value) {
  struct usbdevfs_ctrltransfer c = {0x40, request, value, 1, 0, 1000, NULL}; /* index 1: the first half */
  if (ioctl(usb, USBDEVFS_CONTROL, &c) < 0) die("FT2232H control");
}
static void flush(void) {
  struct usbdevfs_bulktransfer b = {0x02, len, 1000, out};
  if (len && ioctl(usb, USBDEVFS_BULK, &b) != len) die("FT2232H write");
  len = 0;
}
static int read_some(uint8_t *to, int n) { /* each packet starts with two bytes of modem status */
  uint8_t p[512];
  struct usbdevfs_bulktransfer b = {0x81, sizeof p, 1000, p};
  int k = ioctl(usb, USBDEVFS_BULK, &b);
  if (k < 0) die("FT2232H read");
  k = k > 2 ? k - 2 : 0;
  if (k > n) { fprintf(stderr, "FT2232H: %d bytes too many\n", k - n); exit(1); }
  memcpy(to, p + 2, k);
  return k;
}
static int number(const char *dir, const char *name, int base) {
  char path[600], text[32] = "";
  snprintf(path, sizeof path, "/sys/bus/usb/devices/%s/%s", dir, name);
  FILE *f = fopen(path, "r");
  if (!f) return -1;
  if (!fgets(text, sizeof text, f)) text[0] = 0;
  fclose(f);
  return strtol(text, NULL, base);
}
static void driver(int request) { /* ttyUSB0 goes away while we are here, and comes back at the end */
  struct usbdevfs_ioctl c = {0, request, NULL};
  if (ioctl(usb, USBDEVFS_IOCTL, &c) < 0 && errno != ENODATA && errno != EBUSY) perror("kernel driver");
}
static void open_pins(void) {
  static const uint8_t setup[] = {0x8a, 0x97, 0x8d, 0x85, 0x86, 2, 0, /* 60 MHz / 6 = 10 MHz, no loopback */
                                  0x80, 0xe8, 0xeb, 0x82, 0x00, 0x60}; /* levels and directions: openFPGALoader's "digilent" */
  DIR *d = opendir("/sys/bus/usb/devices");
  struct dirent *e;
  char path[64] = "";
  int one = 0, found = 0;
  if (!d) die("/sys/bus/usb/devices");
  while ((e = readdir(d)))
    if (number(e->d_name, "idVendor", 16) == 0x0403 && number(e->d_name, "idProduct", 16) == 0x6010) {
      snprintf(path, sizeof path, "/dev/bus/usb/%03d/%03d", number(e->d_name, "busnum", 10), number(e->d_name, "devnum", 10));
      found++;
    }
  closedir(d);
  if (found != 1) { fprintf(stderr, "%d boards with an FT2232H here, not one\n", found); exit(1); }
  if ((usb = open(path, O_RDWR)) < 0) die(path);
  if (flock(usb, LOCK_EX | LOCK_NB)) { fprintf(stderr, "another artyhost runs\n"); exit(1); }
  driver(USBDEVFS_DISCONNECT);
  if (ioctl(usb, USBDEVFS_CLAIMINTERFACE, &one) < 0) die("the JTAG port is in use");
  control(0, 0);      /* reset */
  control(0x0b, 0);   /* bit mode off */
  control(0, 1);      /* empty the buffers */
  control(0, 2);
  control(9, 1);      /* 1 ms at most before a short packet is sent */
  control(0x0b, 0x020b); /* MPSSE */
  usleep(10000);
  memcpy(out, setup, len = sizeof setup);
  flush();
  usleep(10000);
}
static void close_pins(void) {
  int one = 0;
  flush();
  control(0x0b, 0);
  ioctl(usb, USBDEVFS_RELEASEINTERFACE, &one);
  driver(USBDEVFS_CONNECT);
}
static void bit(int tms, int tdi, int want) { /* one TCK: TMS and TDI move at its fall, TDO is read at its rise */
  if (len > (int)sizeof out - 8) flush();
  out[len++] = want ? 0x6b : 0x4b;
  out[len++] = 0;
  out[len++] = tms | tdi << 7;
  wanted += want;
}
static uint64_t bits_back(void) {
  uint8_t in[64];
  uint64_t v = 0;
  int n = 0;
  out[len++] = 0x87; /* send what there is */
  flush();
  for (int tries = 0; n < wanted; tries++) {
    n += read_some(in + n, wanted - n);
    if (tries > 1000) { fprintf(stderr, "FT2232H: no answer\n"); exit(1); }
  }
  for (int k = 0; k < wanted; k++) v |= (uint64_t)(in[k] >> 7) << k;
  wanted = 0;
  return v;
}
#endif

static void walk(const char *tms) { for (; *tms; tms++) bit(*tms - '0', 0, 0); }
static void ir(unsigned code) {
  walk("1100");
  for (int k = 0; k < 6; k++) bit(k == 5, code >> k & 1, 0);
  walk("10");
}
/* one scan of USER1; returns what came back */
static uint64_t scan(uint64_t v, int want) {
  walk("100");
  for (int k = 0; k < 40; k++) bit(k == 39, v >> k & 1, want);
  walk("10000000");
  return want ? bits_back() : 0;
}
static void cmd(unsigned a, uint32_t d) { scan((uint64_t)a << 32 | d, 0); }
static uint32_t get(unsigned a) {
  uint64_t v;
  cmd(a, 0);
  v = scan((uint64_t)a << 32, 1);
  if (v >> 32 != a) fprintf(stderr, "JTAG: asked for %02x, got %010llx\n", a, (unsigned long long)v);
  return (uint32_t)v;
}
static void spi_wait(void) { while (get(0x11) & 64) ; }
static int fixed(uint32_t a) { return (a & 0xff00) == 0x1000 && (a & 0x3e) == 0x20; } /* a FIFO port */

int main(void) {
  static char line[1 << 16];
  open_pins();
  walk("111110");
  ir(2);
  while (fgets(line, sizeof line, stdin)) {
    char *c = strtok(line, " \n"), *a = strtok(NULL, " \n");
    uint32_t n = a ? strtoul(a, NULL, 16) : 0;
    if (!c) continue;
    if (!strcmp(c, "id")) printf("%08x %08x", get(0x10), get(0x11));
    else if (!strcmp(c, "ctrl")) cmd(2, n);
    else if (!strcmp(c, "phy")) cmd(0x0c, n);
    else if (!strcmp(c, "watch")) cmd(0x0d, n);
    else if (!strcmp(c, "look")) {
      a = strtok(NULL, " \n");
      for (int k = a ? strtoul(a, NULL, 16) : 1; k; k--, n++) {
        cmd(0x0e, n);
        printf("%04x ", (uint32_t)scan((uint64_t)0x0e << 32 | n, 1) & 0xffff);
      }
    } else if (!strcmp(c, "w")) {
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
    } else if (!strcmp(c, "g")) printf("%08x", get(n));
#ifdef SIM
    else if (!strcmp(c, "frame")) {
      char *gap = strtok(NULL, " \n"), *hex = strtok(NULL, " \n");
      sim_frame(n, hex, strtoul(gap, NULL, 16));
    } else if (!strcmp(c, "got")) sim_got();
    else if (!strcmp(c, "run")) sim_idle(n);
    else if (!strcmp(c, "state")) sim_state();
#endif
    else printf("? %s", c);
    printf("\n");
    flush();
    fflush(stdout);
  }
  close_pins();
  return 0;
}
