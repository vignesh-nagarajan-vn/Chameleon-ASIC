/* The same calls on this computer. No chip, no debugger and no debug information:
   the C compiler itself says on which line each call stands (__builtin_LINE).
   One line of output for each data byte:

     w|r ADDRESS VALUE CALLS FUNCTION:FILE:LINE ...     outermost call first

   The two devices are written from their data sheets, once more. */
#ifndef HOST_H
#define HOST_H

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define __fallthrough __attribute__((fallthrough))

struct where { const char *file, *function; int line; };
#define HERE ((struct where){__FILE__, __func__, __builtin_LINE()})

extern struct where calls_to[64];
extern int deep;
extern unsigned int calls;
static inline void leave(int *unused) { deep--; }
#define ENTER(from) int left_ __attribute__((cleanup(leave))) = (calls_to[deep++] = (from), 0)

struct device { int unused; };
struct i2c_msg { uint8_t *buf; uint32_t len; uint8_t flags; };
enum { I2C_MSG_WRITE = 0, I2C_MSG_READ = 1, I2C_MSG_STOP = 2, I2C_MSG_RESTART = 4 };

int i2c_transfer(struct where, const struct device *, struct i2c_msg *, int, uint16_t);

static inline int i2c_write(struct where at, const struct device *d, const uint8_t *from, int n, uint16_t to)
{
	return i2c_transfer(at, d, &(struct i2c_msg){ (uint8_t *)from, n, I2C_MSG_WRITE | I2C_MSG_STOP }, 1, to);
}
static inline int i2c_read(struct where at, const struct device *d, uint8_t *into, int n, uint16_t from)
{
	return i2c_transfer(at, d, &(struct i2c_msg){ into, n, I2C_MSG_READ | I2C_MSG_STOP }, 1, from);
}
static inline int i2c_write_read(struct where at, const struct device *d, uint16_t to, const void *from, int n,
				 void *into, int m)
{
	struct i2c_msg both[] = {{ (uint8_t *)from, n, I2C_MSG_WRITE },
				 { into, m, I2C_MSG_READ | I2C_MSG_RESTART | I2C_MSG_STOP }};
	return i2c_transfer(at, d, both, 2, to);
}
static inline int i2c_burst_read(struct where at, const struct device *d, uint16_t from, uint8_t start,
				 uint8_t *into, int n)
{
	return i2c_write_read(at, d, from, &start, 1, into, n);
}
static inline int i2c_burst_write(struct where at, const struct device *d, uint16_t to, uint8_t start,
				  const uint8_t *from, int n)
{
	struct i2c_msg both[] = {{ &start, 1, I2C_MSG_WRITE }, { (uint8_t *)from, n, I2C_MSG_WRITE | I2C_MSG_STOP }};
	return i2c_transfer(at, d, both, 2, to);
}
static inline int i2c_reg_read_byte(struct where at, const struct device *d, uint16_t from, uint8_t reg, uint8_t *into)
{
	return i2c_burst_read(at, d, from, reg, into, 1);
}
static inline int i2c_reg_write_byte(struct where at, const struct device *d, uint16_t to, uint8_t reg, uint8_t value)
{
	return i2c_burst_write(at, d, to, reg, &value, 1);
}
static inline int i2c_reg_update_byte(struct where at, const struct device *d, uint8_t to, uint8_t reg,
				      uint8_t mask, uint8_t value)
{
	uint8_t old, new;

	i2c_reg_read_byte(at, d, to, reg, &old);
	new = (old & ~mask) | (value & mask);
	return new == old ? 0 : i2c_reg_write_byte(at, d, to, reg, new);
}

#endif
