#include <zephyr/drivers/sensor.h>
#include "board.h"

int prepare(void) { return 0; }

int call(void)
{
	struct sensor_value rate = {.val1 = 760};

	return sensor_attr_set(&driver, SENSOR_CHAN_GYRO_XYZ, SENSOR_ATTR_SAMPLING_FREQUENCY, &rate);
}
