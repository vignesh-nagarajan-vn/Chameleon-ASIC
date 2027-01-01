#include <zephyr/drivers/sensor.h>
#include "board.h"

int prepare(void) { return 0; }         /* the driver starts with 125 degrees per second */

int call(void)
{
	struct sensor_value range;

	sensor_degrees_to_rad(500, &range);
	return sensor_attr_set(&driver, SENSOR_CHAN_GYRO_XYZ, SENSOR_ATTR_FULL_SCALE, &range);
}
