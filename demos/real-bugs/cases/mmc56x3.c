#include <zephyr/drivers/sensor.h>
#include <zephyr/drivers/sensor/mmc56x3.h>
#include "board.h"

static int bandwidth_bit_0(int bit)
{
	struct sensor_value value = {.val1 = bit};

	return sensor_attr_set(&driver, SENSOR_CHAN_MAGN_XYZ,
			       (enum sensor_attribute)SENSOR_ATTR_BANDWIDTH_SELECTION_BITS_0, &value);
}

int prepare(void) { return bandwidth_bit_0(1); }

int call(void) { return bandwidth_bit_0(0); }
