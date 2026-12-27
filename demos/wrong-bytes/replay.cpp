// The same drivers on this computer, without the chip: a second opinion, and the
// way to try every value. The I2C calls go straight to the models, and each byte
// that the device sends passes `on_the_way`.
//
//   replay            every value at every byte, one JSON line for each run
//   replay K VALUE MODE   one run (MODE: once or always)
//
// Built with the address and undefined behavior sanitizers of the compiler. Each
// run is a process of its own, so what one leaves behind cannot reach the next.
#include <sys/wait.h>
#include <unistd.h>

#include <cstdio>
#include <cstdlib>
#include <map>
#include <string>
#include <vector>

#include "models.h"

extern "C" {
#include "bus.h"
#include "app.h"
}

static const int LIMIT = 20000;         // bytes. No run without a change needs 300
static Model *device;
static int target = -1, value, always, sent, total;
static int pointer = -1, victim = -1;
static int stage = -1;                  // where the program was at the change
static std::vector<int> original;

static uint8_t on_the_way(uint8_t b, int index) {
  int place = pointer << 8 | index;
  if (sent == target) victim = place, stage = result.stage;
  if (target < 0) original.push_back(b);
  bool change = sent == target || (always && place == victim);
  sent++;
  return change ? value : b;
}

static void say(const char *end);
static void count() {
  if (++total <= LIMIT) return;
  say("hangs");
  _exit(0);
}

int replay_transfer(uint16_t address, int read, int restart, uint8_t *buf, uint32_t len) {
  static int n;
  if (address != device->address) return -5;    // -EIO, a NACK
  if (restart) { device->begin(read); n = 0; count(); }
  for (uint32_t i = 0; i < len; i++, n++) {
    count();
    if (read) buf[i] = on_the_way(device->read(n), n);
    else { if (n == 0) pointer = buf[i]; device->write(n, buf[i]); }
  }
  return 0;
}

static void say(const char *end) {
  printf("{\"k\": %d, \"value\": %d, \"always\": %d, \"end\": \"%s\", \"sent\": %d, \"stage\": %d, "
         "\"settings\": \"%s\", \"result\": [", target, value, always, end, sent, stage,
         device ? device->settings().c_str() : "");
  const int32_t *w = (const int32_t *)&result;
  for (size_t i = 0; i < sizeof(result) / 4; i++) printf("%s%d", i ? "," : "", w[i]);
  printf("]}\n");
  fflush(stdout);
}

static bool quiet = true;                // a single run shows what the sanitizers say
static void one(int k, int v, int mode) {
  fflush(stdout);
  pid_t child = fork();
  if (!child) {
    target = k, value = v, always = mode;
    device = make_device(DEVICE);
    if (quiet && !freopen("/dev/null", "w", stderr)) _exit(1);
    app();
    say("done");
    _exit(0);
  }
  int status;
  waitpid(child, &status, 0);
  if (WIFEXITED(status) && WEXITSTATUS(status) == 0) return;
  target = k, value = v, always = mode;
  say("outside");
}

int main(int argc, char **argv) {
  if (argc == 4) {
    quiet = false;
    one(atoi(argv[1]), strtol(argv[2], nullptr, 0), argv[3][0] == 'a');
    return 0;
  }
  one(-1, 0, 0);
  int pipes[2];                         // how many bytes, and which
  if (pipe(pipes)) return 1;
  if (!fork()) {
    device = make_device(DEVICE);
    app();
    std::string text;
    for (int b : original) text += char(b);
    if (write(pipes[1], text.data(), text.size()) < 0) _exit(1);
    _exit(0);
  }
  close(pipes[1]);
  uint8_t bytes[4096];
  int n = 0;
  for (ssize_t got; (got = read(pipes[0], bytes + n, sizeof bytes - n)) > 0;) n += got;
  wait(nullptr);
  for (int mode = 0; mode < 2; mode++)
    for (int k = 0; k < n; k++)
      for (int v = 0; v < 256; v++)
        if (v != bytes[k]) one(k, v, mode);
}
