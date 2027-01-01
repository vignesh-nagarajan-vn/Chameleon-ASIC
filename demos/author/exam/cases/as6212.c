#include <zephyr/drivers/sensor.h>
#include "board.h"

int prepare(void) { return 0; }

int call(void)
{
	const struct sensor_value hertz = {.val1 = 8};

	return sensor_attr_set(&driver, SENSOR_CHAN_AMBIENT_TEMP, SENSOR_ATTR_SAMPLING_FREQUENCY, &hertz);
}
