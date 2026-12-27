#include <zephyr/drivers/sensor.h>
#include "board.h"

/* The driver's requests through RTIO are not in this build, and nothing asks for them */
void bma4xx_submit(const struct device *dev, struct rtio_iodev_sqe *request) { __builtin_trap(); }
int bma4xx_get_decoder(const struct device *dev, const struct sensor_decoder_api **api) { return -ENOTSUP; }

int prepare(void) { return 0; }

int call(void)
{
	struct sensor_value cic_avg8 = {.val1 = 3};       /* BMA4XX_BWP_CIC_AVG8 */

	return sensor_attr_set(&driver, SENSOR_CHAN_ACCEL_XYZ, SENSOR_ATTR_CONFIGURATION, &cic_avg8);
}
