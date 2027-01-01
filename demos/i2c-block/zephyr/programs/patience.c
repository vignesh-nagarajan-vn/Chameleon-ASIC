/* For ../../patience: a write, and then how many writes have failed so far. */
#include <zephyr/kernel.h>
#include <zephyr/drivers/i2c.h>

static const struct device *const bus = DEVICE_DT_GET(DT_NODELABEL(i2c0));

int main(void)
{
	uint8_t errors = 0;

	for (uint8_t round = 0;; round++) {
		if (i2c_reg_write_byte(bus, 0x50, 0x20, round) != 0) {
			errors++;
		}
		(void)i2c_reg_write_byte(bus, 0x50, 0x21, errors);
	}
}
