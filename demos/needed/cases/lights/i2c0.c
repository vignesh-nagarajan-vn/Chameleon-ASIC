/* Zephyr's I2C device, for the LED driver. It shares the bus with bus.c. */
#include <zephyr/device.h>
#include <zephyr/drivers/i2c.h>
#include "bus.h"

int wire_transfer(struct i2c_msg *msgs, uint8_t num, uint16_t address);        /* the two pins */

static int transfer(const struct device *dev, struct i2c_msg *msgs, uint8_t num, uint16_t address)
{
	int err;

	bus_take();
	err = wire_transfer(msgs, num, address);
	bus_give();
	return err;
}

static const struct i2c_driver_api api = {.transfer = transfer};
const struct device i2c0 = {.name = "i2c0", .api = &api};
