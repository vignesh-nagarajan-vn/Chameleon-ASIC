/* Zephyr's side of bridge.h: the bus of the board, which Zephyr's I2C driver makes.
   The case calls the driver of the other project, so here the driver starts nothing. */
#include <zephyr/device.h>
#include <zephyr/drivers/i2c.h>
#include <zephyr/kernel.h>
#include "bridge.h"

static int nothing(const struct device *dev) { return 0; }
const struct device driver = {.name = CASE};
int (*const driver_init)(const struct device *) = nothing;

int bridge(uint8_t address, const struct part *parts, int count)
{
	struct i2c_msg msgs[2];

	if (count > 2) {
		return -EINVAL;
	}
	for (int i = 0; i < count; i++) {
		msgs[i].buf = parts[i].data;
		msgs[i].len = parts[i].length;
		msgs[i].flags = (parts[i].read ? I2C_MSG_READ : I2C_MSG_WRITE)
			| (i && parts[i].start ? I2C_MSG_RESTART : 0) | (parts[i].stop ? I2C_MSG_STOP : 0);
	}
	return i2c_transfer(&i2c0, msgs, count, address);
}

void bridge_sleep(uint32_t us) { shim_sleep(us); }
