/* RIOT's I2C calls on the bus of the board, which Zephyr's I2C driver makes. */
#ifdef ZEPHYR_SIDE
#include <zephyr/device.h>
#include <zephyr/drivers/i2c.h>

extern const struct device i2c0;

static int nothing(const struct device *dev) { return 0; }
const struct device driver = {.name = CASE};
int (*const driver_init)(const struct device *) = nothing;     /* the case calls RIOT's */

int shim_write(uint8_t address, const void *data, size_t n) { return i2c_write(&i2c0, data, n, address); }
int shim_read(uint8_t address, uint8_t reg, void *data, size_t n)
{
	return i2c_write_read(&i2c0, address, &reg, 1, data, n);
}

#else
#include "periph/i2c.h"

#ifdef RIOT_BEFORE_2018
int i2c_read_regs(i2c_t dev, uint8_t address, uint8_t reg, char *data, int length)
{
	return shim_read(address, reg, data, length) ? -1 : length;
}

int i2c_read_reg(i2c_t dev, uint8_t address, uint8_t reg, char *data)
{
	return i2c_read_regs(dev, address, reg, data, 1);
}

int i2c_write_reg(i2c_t dev, uint8_t address, uint8_t reg, char data)
{
	uint8_t bytes[] = {reg, data};

	return shim_write(address, bytes, 2) ? -1 : 1;
}

#else
int i2c_read_regs(i2c_t dev, uint16_t address, uint16_t reg, void *data, size_t length, uint8_t flags)
{
	return shim_read(address, reg, data, length);
}

int i2c_read_reg(i2c_t dev, uint16_t address, uint16_t reg, void *data, uint8_t flags)
{
	return shim_read(address, reg, data, 1);
}

int i2c_write_reg(i2c_t dev, uint16_t address, uint16_t reg, uint8_t data, uint8_t flags)
{
	uint8_t bytes[] = {reg, data};

	return shim_write(address, bytes, 2);
}
#endif
#endif
