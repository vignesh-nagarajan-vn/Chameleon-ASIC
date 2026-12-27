/* What Zephyr's kernel and I2C driver do, for the replay on this computer. */
#include <zephyr/drivers/i2c.h>
#include "bus.h"

uint32_t k_cycle_get_32(void) { return 0; }
void shim_sleep(uint32_t us) { (void)us; }

static int transfer(const struct device *dev, struct i2c_msg *msgs, uint8_t num, uint16_t address)
{
	for (int i = 0; i < num; i++) {
		int read = (msgs[i].flags & I2C_MSG_READ) != 0;
		int restart = i == 0 || (msgs[i].flags & I2C_MSG_RESTART) ||
			      ((msgs[i - 1].flags & I2C_MSG_READ) != 0) != read;
		int rc = replay_transfer(address, read, restart, msgs[i].buf, msgs[i].len);

		if (rc) {
			return rc;
		}
	}
	return 0;
}

static const struct i2c_driver_api api = {.transfer = transfer};
const struct device i2c0 = {.name = "i2c0", .api = &api};
