/* What the programs of crowd.py share: one call of I2C_RDWR from one or more parts, and a log.
   The line in the log is __LINE__ of the C compiler. It is the truth that the debugger is compared with. */
#ifndef CROWD_H
#define CROWD_H
#include <errno.h>
#include <fcntl.h>
#include <linux/i2c-dev.h>
#include <linux/i2c.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/syscall.h>
#include <unistd.h>

struct part { char kind; unsigned char reg; };
#define R(reg) { 'r', reg }             /* two bytes from a register of the thermometer: two messages */
#define W(reg) { 'w', reg }             /* two bytes into one: one message */
#define E(reg) { 'e', reg }             /* two bytes from the EEPROM: two messages */
#define XFER(...) transfer(__LINE__, (struct part[]){ __VA_ARGS__ }, sizeof((struct part[]){ __VA_ARGS__ }) / sizeof(struct part))

int transfer(int line, const struct part *parts, int count);
int rnd(int below);
int start(unsigned source, int (*work)(int));   /* for ever */
#endif
