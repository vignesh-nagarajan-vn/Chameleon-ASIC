#include <zephyr/drivers/sensor.h>
#include <zephyr/drivers/sensor/max30210.h>
#include "board.h"

int prepare(void) { return 0; }

int call(void)
{
	struct sensor_value half_a_degree = {.val1 = 0, .val2 = 500000};

	return sensor_attr_set(&driver, SENSOR_CHAN_AMBIENT_TEMP,
			       (enum sensor_attribute)SENSOR_ATTR_MAX30210_TEMP_INC_FAST_THRESH, &half_a_degree);
}
