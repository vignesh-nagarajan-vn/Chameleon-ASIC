#include <zephyr/drivers/sensor.h>
#include "board.h"

int prepare(void) { return 0; }

int call(void)
{
	struct sensor_value eight_g;

	sensor_g_to_ms2(8, &eight_g);
	return sensor_attr_set(&driver, SENSOR_CHAN_ACCEL_XYZ, SENSOR_ATTR_FULL_SCALE, &eight_g);
}
