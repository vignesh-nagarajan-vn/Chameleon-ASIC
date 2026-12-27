#include <zephyr/drivers/sensor.h>
#include <zephyr/drivers/sensor/tsl2540.h>
#include "board.h"

int prepare(void) { return 0; }

int call(void)
{
	struct sensor_value gain = {.val1 = TSL2540_SENSOR_GAIN_128};

	return sensor_attr_set(&driver, SENSOR_CHAN_LIGHT, SENSOR_ATTR_GAIN, &gain);
}
