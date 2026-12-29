/* The I2C calls of the random programs (demos/wire-to-code/lines/randomc.py) on Linux. They have the
   names and arguments of Zephyr's, and go to the kernel's I2C driver through /dev/i2c-22. */
#ifndef LINES_I2C_H
#define LINES_I2C_H

#include <stdint.h>
#include <stdlib.h>

#define __fallthrough __attribute__((fallthrough))

struct device { int unused; };
struct i2c_msg { uint8_t *buf; uint32_t len; uint8_t flags; };
enum { I2C_MSG_WRITE = 0, I2C_MSG_READ = 1, I2C_MSG_STOP = 2, I2C_MSG_RESTART = 4 };

int i2c_transfer(const struct device *, struct i2c_msg *, int, uint16_t);

static inline int i2c_write(const struct device *d, const uint8_t *from, int n, uint16_t to)
{
	return i2c_transfer(d, &(struct i2c_msg){ (uint8_t *)from, n, I2C_MSG_WRITE | I2C_MSG_STOP }, 1, to);
}
static inline int i2c_read(const struct device *d, uint8_t *into, int n, uint16_t from)
{
	return i2c_transfer(d, &(struct i2c_msg){ into, n, I2C_MSG_READ | I2C_MSG_STOP }, 1, from);
}
static inline int i2c_write_read(const struct device *d, uint16_t to, const void *from, int n, void *into, int m)
{
	struct i2c_msg both[] = {{ (uint8_t *)from, n, I2C_MSG_WRITE },
				 { into, m, I2C_MSG_READ | I2C_MSG_RESTART | I2C_MSG_STOP }};
	return i2c_transfer(d, both, 2, to);
}
static inline int i2c_burst_read(const struct device *d, uint16_t from, uint8_t start, uint8_t *into, int n)
{
	return i2c_write_read(d, from, &start, 1, into, n);
}
static inline int i2c_burst_write(const struct device *d, uint16_t to, uint8_t start, const uint8_t *from, int n)
{
	struct i2c_msg both[] = {{ &start, 1, I2C_MSG_WRITE }, { (uint8_t *)from, n, I2C_MSG_WRITE | I2C_MSG_STOP }};
	return i2c_transfer(d, both, 2, to);
}
static inline int i2c_reg_read_byte(const struct device *d, uint16_t from, uint8_t reg, uint8_t *into)
{
	return i2c_burst_read(d, from, reg, into, 1);
}
static inline int i2c_reg_write_byte(const struct device *d, uint16_t to, uint8_t reg, uint8_t value)
{
	return i2c_burst_write(d, to, reg, &value, 1);
}
static inline int i2c_reg_update_byte(const struct device *d, uint8_t to, uint8_t reg, uint8_t mask, uint8_t value)
{
	uint8_t old, new;

	i2c_reg_read_byte(d, to, reg, &old);
	new = (old & ~mask) | (value & mask);
	return new == old ? 0 : i2c_reg_write_byte(d, to, reg, new);
}

#endif
