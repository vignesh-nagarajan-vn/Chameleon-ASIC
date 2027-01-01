// The simulated board of ../../sim with an I2C controller on its wires: GPIO 14 is SDA, GPIO 15 is SCL.
//
// The controller is a model. It is written from the I2C specification and from what the Linux driver
// i2c-designware does with an answer. It is not the controller of the RP1:
//   - it waits for a clock that somebody else holds, and counts its high time from there
//   - after the timeout of the adapter it lets go of both lines and answers ETIMEDOUT
//   - a byte that nobody acknowledges gives EREMOTEIO, a lost arbitration EAGAIN
// With IGNORE=1 it does not look at the clock line. With GIVE_UP=MS it never waits longer than that.
//
// Programs reach it through the socket TREE/controller (i2cdev.c). Requests wait in a queue, as they wait
// for the lock of the bus in Linux. TREE/proc/PID/stack says of each process where the kernel would be.
//
// Time: the timeout of Linux runs on the clock of the Pi. A simulated second takes minutes, so one clock
// counts as 1/60 us, and only while the chip stops the bus the clock on the wall counts.
// A line needs RISE clocks (24, 0.4 us) to get high after the last one let go of it.
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <mutex>
#include <sstream>
#include <string>
#include <thread>
#include <vector>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>
#include "Vboard.h"
#include "Vboard___024root.h"
#include "verilated.h"

enum { SDA = 1, SCL = 2 };
enum Kind { START, AGAIN, WRITE, READ, ACK, ANSWER, STOP };
struct Bit { Kind kind; int value; };
struct Request { int fd; std::string pid; std::vector<Bit> bits; };

static Vboard *top;
static std::string tree;
static std::mutex lock;
static std::deque<Request> queue;
static std::atomic<int> timeout_ms{1000}, levels{3};
static int rise = 24, half = 300, give_up, ignore;
static int pull;                         // what the controller pulls low
static int number(const char *name, int other) { const char *v = getenv(name); return v ? atoi(v) : other; }
static double wall() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }

// Where the kernel would be: names from drivers/i2c, rpi-6.12.y. Only the names are used
static void stack(const std::string &pid, const char *text) {
  std::string folder = tree + "/proc/" + pid;
  mkdir(folder.c_str(), 0755);
  if (getenv("NOSTACK")) folder += "/wchan", text = *text == 'd' ? "i2c_dw_wait_transfer" : *text ? "i2c_adapter_lock_bus" : "0";
  else folder += "/stack", text = *text == 'd' ? "[<0>] i2c_dw_wait_transfer+0x40/0x120 [i2c_designware_core]\n[<0>] i2c_dw_xfer+0x1a4/0x2f0 "
      "[i2c_designware_core]\n[<0>] __i2c_transfer+0x19c/0x6a0\n[<0>] i2c_transfer+0x8c/0x130\n[<0>] i2cdev_ioctl_rdwr+0x150/0x1e0 [i2c_dev]\n"
      : *text ? "[<0>] rt_mutex_slowlock.constprop.0+0x58/0x90\n[<0>] i2c_adapter_lock_bus+0x28/0x40\n[<0>] i2c_transfer+0xb4/0x130\n" : "";
  if (FILE *f = fopen((folder + ".new").c_str(), "w")) { fputs(text, f); fclose(f); rename((folder + ".new").c_str(), folder.c_str()); }
}

// "x PID ADDRESS FLAGS HEX..." a transfer, "t MS" the timeout, "l" the levels
static void serve(int fd) {
  std::string line;
  char c;
  while (read(fd, &c, 1) == 1 && c != '\n') line += c;
  std::istringstream in(line);
  std::string word, hex;
  in >> word;
  if (word == "x") {
    Request r{fd, "", {}};
    int address, flags;
    in >> r.pid;
    for (Kind k = START; in >> address >> flags >> hex; k = AGAIN) {
      auto byte = [&](int v) { for (int b = 7; b >= 0; b--) r.bits.push_back({WRITE, v >> b & 1}); r.bits.push_back({ACK, 0}); };
      r.bits.push_back({k, 0});
      byte(address << 1 | (flags & 1));
      for (size_t n = 1; n + 1 < hex.size(); n += 2) {          // the first letter is a mark
        if (!(flags & 1)) { byte(std::stoi(hex.substr(n, 2), nullptr, 16)); continue; }
        for (int b = 0; b < 8; b++) r.bits.push_back({READ, 1});
        r.bits.push_back({ANSWER, n + 3 > hex.size()});         // no ACK after the last one
      }
    }
    r.bits.push_back({STOP, 0});
    std::lock_guard<std::mutex> g(lock);
    stack(r.pid, "waits");
    queue.push_back(r);
    return;
  }
  if (word == "t") { int ms; in >> ms; timeout_ms = ms; }
  std::string answer = std::to_string((int)levels) + "\n";
  if (write(fd, answer.data(), answer.size()) < 0) perror("controller");
  close(fd);
}
static void listen_() {
  sockaddr_un a{AF_UNIX, {}};
  snprintf(a.sun_path, sizeof a.sun_path, "%s/controller", tree.c_str());
  unlink(a.sun_path);
  int s = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
  if (bind(s, (sockaddr *)&a, sizeof a) || listen(s, 64)) { perror(a.sun_path); exit(1); }
  for (;;) { int fd = accept4(s, nullptr, nullptr, SOCK_CLOEXEC); if (fd >= 0) std::thread(serve, fd).detach(); }
}

// The controller, once a clock. The switch lets it go on where it waited
static int at, left, tries;
static size_t k;
static Request now;
static std::string got;
static int value, count;
static double spent, held;
static void done(int result) {
  char hex[3];
  std::string text = std::to_string(result) + " x";
  for (unsigned char c : got) { snprintf(hex, 3, "%02x", c); text += hex; }
  text += "\n";
  { std::lock_guard<std::mutex> g(lock); stack(now.pid, ""); }
  if (send(now.fd, text.data(), text.size(), MSG_NOSIGNAL) < 0) {}   // the program may be dead
  close(now.fd);
  pull = at = 0;
}
#define UNTIL_(n, condition) do { at = n; [[fallthrough]]; case n: if (!(condition)) return; } while (0)
#define UNTIL(condition) UNTIL_(__COUNTER__ + 1, condition)
#define PAUSE(clocks) do { left = (clocks); UNTIL(--left < 0); } while (0)
#define HIGH do { pull &= ~SCL; if (ignore) PAUSE(rise + 2); else UNTIL(levels & SCL); } while (0)
static void controller() {
  if (at) {
    // uo[6] is the interrupt of the chip: it stands at a breakpoint
    bool stopped = !(pull & SCL) && !(levels & SCL) && top->rootp->board__DOT__dut__DOT__uo >> 6 & 1;
    if (stopped && !held) held = wall();
    double stop = held ? wall() - held : 0, most = timeout_ms / 1e3;
    if (!stopped) spent += held ? stop : 1 / 60e6, held = stop = 0;
    if (give_up && give_up / 1e3 < most) most = give_up / 1e3;
    if (spent + stop > most) {
      if (FILE *f = fopen((tree + "/dmesg").c_str(), "a")) { fputs("i2c_designware 1f0007c000.i2c: controller timed out\n", f); fclose(f); }
      return done(-110);
    }
  }
  Bit b;
  switch (at) {
  case 0: {
    static int rest;
    if (rest++ % 64) return;
    std::lock_guard<std::mutex> g(lock);
    if (queue.empty()) return;
    now = queue.front();
    queue.pop_front();
    stack(now.pid, "dw");
    spent = held = 0;
    tries = 0;
  }
  again:
    got.clear();
    count = value = 0;
    if (!ignore) UNTIL(levels == 3);
    PAUSE(half);
    for (k = 0; k < now.bits.size(); k++) {
      if (now.bits[k].kind == START || now.bits[k].kind == AGAIN) {
        if (now.bits[k].kind == AGAIN) { PAUSE(half / 4); pull &= ~SDA; PAUSE(half * 3 / 4); HIGH; PAUSE(half); }
        pull |= SDA;
        PAUSE(half);
        pull |= SCL;
        continue;
      }
      if (now.bits[k].kind == STOP) {
        PAUSE(half / 4); pull |= SDA; PAUSE(half * 3 / 4); HIGH; PAUSE(half); pull &= ~SDA; PAUSE(half);
        return done(tries < 0 ? -121 : 0);
      }
      PAUSE(half / 4);                   // SDA changes after SCL is low
      pull = (pull & ~SDA) | ((now.bits[k].kind == WRITE || now.bits[k].kind == ANSWER) && !now.bits[k].value ? SDA : 0);
      PAUSE(half * 3 / 4);
      HIGH;
      PAUSE(half);
      b = now.bits[k];
      if (b.kind == WRITE && b.value && !(levels & SDA)) {          // somebody else drives SDA
        pull = 0;
        if (++tries > 3) return done(-11);
        goto again;
      }
      if (b.kind == READ) { value = value << 1 | (levels & SDA); if (++count == 8) got += (char)value, count = value = 0; }
      pull |= SCL;
      if (b.kind == ACK && levels & SDA) { tries = -1; k = now.bits.size() - 2; }   // nobody there: STOP is next
    }
  }
}

// The two lines. What lets go of one is seen RISE clocks later
static void lines() {
  static int slow[2], was = 3, drive = 0;
  int want = pull;
  for (int n = 0; n < 2; n++) if (slow[n] && --slow[n]) want |= 1 << n; else if (drive >> n & 1 && !(pull >> n & 1)) was |= 1 << n;
  if (want != drive) { top->drive = drive = want; top->value = 0; top->eval(); }
  int high = top->w & 3, rose = high & ~was;
  for (int n = 0; n < 2; n++) if (rose >> n & 1) slow[n] = rise;
  if (rose && rise) { top->drive = drive = want | rose; top->eval(); }
  levels = was = top->w & 3;
}
static void clocks(int n) {
  while (n--) {
    top->clk = 1; top->eval(); top->clk = 0; top->eval();
    if (!tree.empty()) { controller(); lines(); }
  }
}
extern "C" {
void sim_open(void) {
  top = new Vboard;
  top->tck = 0; top->tms = 1;
  if (getenv("CHAMELEON_TREE")) {
    tree = getenv("CHAMELEON_TREE");
    rise = number("RISE", rise); half = number("HALF", half); give_up = number("GIVE_UP", 0); ignore = number("IGNORE", 0);
    std::thread(listen_).detach();
  }
  clocks(20);
}
void sim_pins(int tck, int tms, int tdi) { top->tms = tms; top->tdi = tdi; top->tck = tck; top->eval(); clocks(2); }
int sim_tdo(void) { return top->tdo; }
void sim_idle(int n) { clocks(n); }
void sim_wires(unsigned, unsigned) {}
}
