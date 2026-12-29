/* A sender and a receiver on two pins of the Raspberry Pi 5, with a clock of their own:
 *
 *     wave SEND HEAR IDLE DIV SAMPLES < edges > what the two pins did
 *
 * SEND and HEAR are GPIO numbers. stdin holds the edges that SEND makes, as text: how many, then
 * TIME LEVEL of each, in ticks of 5 ns. When SEND has its level and the buffers are full, it
 * prints "ready" and waits for one more line. The programmable part of the Pi's I/O chip (PIO) plays them and
 * looks at both pins every DIV ticks, SAMPLES times. Linux only fills and empties the buffers, so
 * its scheduling does not move an edge. If a buffer ran empty the edges would come late, and that
 * shows, because SEND is recorded too. Each pin has a recorder of its own: one for both would have
 * half the time to pass a word on, and then it loses samples at 40 MHz.
 *
 * It prints "go" when the wire starts. At the end comes one line for each pin: the level at the start and
 * the time of every change, in ticks. The interface is the kernel's own, misc/rp1_pio_if.h. */
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>
#include <misc/rp1_pio_if.h>      /* wants stdint.h before it */

enum { PLAY, LOOK, ALL = 7 };          /* LOOK + 1 looks at the second pin */
enum { OLD = 8 };                      /* the first words that a recorder hands over are left from before */
static int fd;

static int ask(unsigned long request, void *args, const char *what) {
  int r = ioctl(fd, request, args);
  if (r < 0) { perror(what); exit(1); }
  return r;
}

static void *move(void *args) {
  ask(PIO_IOC_SM_XFER_DATA32, args, "transfer");
  return NULL;
}

static void machine(int sm, int first, int last, uint32_t shift, uint32_t pins, uint32_t div, int dir, uint32_t bytes) {
  struct rp1_pio_sm_init_args init = {sm, first, {div << 16, last << 12 | first << 7, shift, pins}};
  struct rp1_pio_sm_config_xfer32_args xfer = {sm, dir, bytes, 4};
  struct rp1_pio_sm_clear_fifos_args clear = {sm};
  ask(PIO_IOC_SM_INIT, &init, "init");
  ask(PIO_IOC_SM_CLEAR_FIFOS, &clear, "clear");
  ask(PIO_IOC_SM_CONFIG_XFER32, &xfer, "config");
}

int main(int argc, char **argv) {
  if (argc != 6) { fprintf(stderr, "usage: wave SEND HEAR IDLE DIV SAMPLES\n"); return 2; }
  uint32_t send = atoi(argv[1]), hear = atoi(argv[2]), idle = atoi(argv[3]), div = atoi(argv[4]);
  uint32_t pin[2] = {send, hear}, words = strtoul(argv[5], NULL, 10) / 32 + 1 + OLD;
  uint32_t room = 1 << 14, n = 0, *play = malloc(4 * room), *seen[2] = {malloc(4 * words), malloc(4 * words)};
  if (!div || !play || !seen[0] || !seen[1]) return 2;

  /* Words for each stretch of a level: the level, and the length less 3 ticks. No word is longer
   * than 0.12 ms, because the driver gives up on a buffer that takes a second. Where one buffer
   * ends and the next begins, the sender can be 7 us late. So a buffer ends in a pause, which is cut
   * into more words if need be. A slow line does not need that: the 8 words of store are longer. */
  enum { PART = 2048, LONG = 24000, PAUSE = 200000 };          /* words, ticks, ticks */
  long long time, last = 0, *when;
  int level, now = idle, edges, *what;
  if (scanf("%d", &edges) != 1 || !(when = malloc(8 * edges + 8)) || !(what = malloc(4 * edges + 4))) return 2;
  for (int k = 0; k < edges; k++)
    if (scanf("%lld %d", &when[k], &what[k]) != 2) return 2;
  for (int k = 0; k < edges; k++, last = time, now = level) {
    time = when[k], level = what[k];
    if (time - last < 3) { fprintf(stderr, "a level of %lld ticks is too short\n", time - last); return 2; }
    uint32_t next = 1, pieces = (time - last) / LONG + 1;
    if (time - last >= PAUSE) {
      while (k + next < edges && when[k + next] - when[k + next - 1] < PAUSE) next++;
      if (next < PART && (n + pieces) % PART + next > PART) pieces += PART - (n + pieces) % PART;
    }
    if (n + pieces + 1 > room && !(play = realloc(play, 4 * (room = 2 * room + pieces)))) return 2;
    for (long long left = time - last; pieces; pieces--) {
      long long piece = left / pieces;
      play[n++] = (uint32_t)(piece - 3) << 1 | now;
      left -= piece;
    }
  }
  play[n++] = 0 << 1 | now;

  if ((fd = open("/dev/pio0", O_RDWR)) < 0) { perror("/dev/pio0"); return 1; }
  /* The recorders lose up to 10 us there. From 100 ns a sample on their store is longer than that and
   * nothing is lost. Below, a buffer is 1 MB, which is 250 ms at DIV 6. A buffer has to fill in a
   * second, or the driver gives up. */
  uint32_t full = div < 20 ? 1 << 20 : 4096;
  while (div >= 20 && full < 1 << 16 && full * 8.0 * div < 20000000) full *= 2;
  struct rp1_pio_sm_claim_args claim = {ALL};
  ask(PIO_IOC_SM_CLAIM, &claim, "claim");
  struct rp1_pio_add_program_args code = {4, 0, {
    0x6001,                      /* 0: out pins, 1 */
    0x603f,                      /* 1: out x, 31   */
    0x0042,                      /* 2: jmp x--, 2  */
    0x4001,                      /* 3: in pins, 1  */
  }};
  ask(PIO_IOC_ADD_PROGRAM, &code, "program");
  machine(PLAY, 0, 2, 1u << 30 | 1 << 19 | 1 << 17, 1 << 20 | send, 1, RP1_PIO_DIR_TO_SM, 4 * PART);
  for (int k = 0; k < 2; k++)
    machine(LOOK + k, 3, 3, 1u << 31 | 1 << 18 | 1 << 16, pin[k] << 15, div, RP1_PIO_DIR_FROM_SM, full);
  struct rp1_pio_sm_set_pins_args value = {PLAY, 0, idle << send, 1u << send};
  struct rp1_pio_sm_set_pindirs_args dirs = {PLAY, 0, 1u << send, 1u << send | 1u << hear};
  ask(PIO_IOC_SM_SET_PINS, &value, "level");
  ask(PIO_IOC_SM_SET_PINDIRS, &dirs, "directions");
  for (int k = 0; k < 2; k++) {
    struct rp1_gpio_set_function_args to = {pin[k], RP1_GPIO_FUNC_PIO};
    struct rp1_gpio_set_args on = {pin[k], 1};
    ask(PIO_IOC_GPIO_SET_INPUT_ENABLED, &on, "input");
    ask(PIO_IOC_GPIO_SET_FUNCTION, &to, "pin");
  }

  pthread_t player, looker[2];
  struct rp1_pio_sm_xfer_data32_args out = {PLAY, RP1_PIO_DIR_TO_SM, 4 * n, play};
  struct rp1_pio_sm_xfer_data32_args in[2];
  for (int k = 0; k < 2; k++) {
    in[k] = (struct rp1_pio_sm_xfer_data32_args){LOOK + k, RP1_PIO_DIR_FROM_SM, 4 * words, seen[k]};
    pthread_create(&looker[k], NULL, move, &in[k]);
  }
  pthread_create(&player, NULL, move, &out);
  usleep(20000);                 /* the buffers fill before the clock starts */
  printf("ready\n");
  fflush(stdout);
  while (getchar() != '\n') ;       /* the end of the last edge */
  if (getchar() == EOF) return 1;
  struct rp1_pio_sm_set_enabled_args start = {ALL, 1}, stop = {ALL, 0};
  ask(PIO_IOC_SM_SET_ENABLED, &start, "start");
  printf("go\n");
  fflush(stdout);
  for (int k = 0; k < 2; k++) pthread_join(looker[k], NULL);
  pthread_join(player, NULL);
  ask(PIO_IOC_SM_SET_ENABLED, &stop, "stop");

  for (int k = 0; k < 2; k++) {
    uint32_t was = seen[k][OLD] & 1;
    printf("%u", was);
    for (uint32_t w = OLD; w < words; w++) {
      if (seen[k][w] == (was ? ~0u : 0)) continue;
      for (int b = 0; b < 32; b++)
        if ((seen[k][w] >> b & 1) != was) {
          printf(" %llu", (32ull * (w - OLD) + b) * div);
          was = !was;
        }
    }
    printf("\n");
  }
  return 0;
}
