/* /dev/i2c-3 for programs that run against the simulated board: gcc -shared, LD_PRELOAD. Only the calls
 * that the kit uses: open, I2C_RDWR and I2C_TIMEOUT. They go to the model of the controller (sim.cpp).
 *
 * In Linux a process inside a transfer cannot be stopped or killed until the transfer ends. A process that
 * waits for the child of a vfork cannot be stopped either, so a child talks to the model. (It can be killed.)
 * DIE=NAME:N kills the program NAME in its Nth transfer. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/i2c-dev.h>
#include <linux/i2c.h>
#include <sched.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <unistd.h>

static const char *elsewhere(const char *path, char *room) {
  const char *tree = getenv("CHAMELEON_TREE");
  if (!tree || strncmp(path, "/dev/i2c-", 9)) return path;
  snprintf(room, 512, "%s%s", tree, path);
  return room;
}
#define OPEN(name) \
  int name(const char *path, int flags, ...) { \
    char room[512]; va_list more; va_start(more, flags); int mode = flags & (O_CREAT | O_TMPFILE) ? va_arg(more, int) : 0; va_end(more); \
    return ((int (*)(const char *, int, ...))dlsym(RTLD_NEXT, #name))(elsewhere(path, room), flags, mode); }
OPEN(open)
OPEN(open64)

struct work { char *out, *in; size_t size; int parent, die; };
static int child(void *arg) {
  struct work *w = arg;
  struct sockaddr_un a = { AF_UNIX, "" };
  size_t n = 0;
  ssize_t k;
  int s = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
  snprintf(a.sun_path, sizeof a.sun_path, "%s/controller", getenv("CHAMELEON_TREE"));
  if (connect(s, (struct sockaddr *)&a, sizeof a) || write(s, w->out, strlen(w->out)) < 0) _exit(1);
  if (w->die) { usleep(20000); kill(w->parent, SIGKILL); }
  while (n < w->size - 1 && (k = read(s, w->in + n, w->size - 1 - n)) > 0) n += k;
  w->in[n] = 0;
  _exit(0);
}
static int ask(char *out, char *in, size_t size, int die) {
  struct work w = { out, in, size, getpid(), die };
  char *room = malloc(65536);
  int pid = clone(child, room + 65536, CLONE_VM | CLONE_VFORK, &w), status = 1;
  waitpid(pid, &status, __WALL);
  free(room);
  return status;
}

int ioctl(int fd, unsigned long request, ...) {
  static int count;
  va_list more;
  va_start(more, request);
  void *arg = va_arg(more, void *);
  va_end(more);
  char in[8192] = "", *out, *o;
  if (request == I2C_TIMEOUT && getenv("CHAMELEON_TREE")) {
    char text[64];
    snprintf(text, sizeof text, "t %ld\n", (long)arg * 10);
    return ask(text, in, sizeof in, 0) ? (errno = EIO, -1) : 0;
  }
  if (request != I2C_RDWR || !getenv("CHAMELEON_TREE"))
    return ((int (*)(int, unsigned long, ...))dlsym(RTLD_NEXT, "ioctl"))(fd, request, arg);
  struct i2c_rdwr_ioctl_data *all = arg;
  const char *die = getenv("DIE"), *at = die ? strchr(die, ':') : NULL;
  int result;
  out = o = malloc(65536);
  o += sprintf(o, "x %d", getpid());
  for (unsigned m = 0; m < all->nmsgs; m++) {
    o += sprintf(o, " %d %d x", all->msgs[m].addr, all->msgs[m].flags & I2C_M_RD);
    for (int k = 0; k < all->msgs[m].len; k++) o += sprintf(o, "%02x", all->msgs[m].flags & I2C_M_RD ? 0 : all->msgs[m].buf[k]);
  }
  strcpy(o, "\n");
  count++;
  ask(out, in, sizeof in, at && !strncmp(program_invocation_short_name, die, at - die) && atoi(at + 1) == count);
  free(out);
  result = *in ? atoi(in) : -EIO;
  if (result < 0) { errno = -result; return -1; }
  o = strchr(in, 'x') + 1;
  for (unsigned m = 0; m < all->nmsgs; m++)
    if (all->msgs[m].flags & I2C_M_RD)
      for (int k = 0; k < all->msgs[m].len; k++, o += 2) sscanf(o, "%2hhx", &all->msgs[m].buf[k]);
  return all->nmsgs;
}
