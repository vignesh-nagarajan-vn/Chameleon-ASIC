#include <zephyr/drivers/sensor.h>
#include "board.h"

/* The decoder of the driver's streams is not in this build, and nothing asks for it */
int bmi270_get_decoder(const struct device *dev, const struct sensor_decoder_api **api) { return -ENOTSUP; }

static void on_motion(const struct device *dev, const struct sensor_trigger *trigger) { }

int prepare(void)
{
	struct sensor_value fifth_of_a_g = {.val1 = 0, .val2 = 200000};

	return sensor_attr_set(&driver, SENSOR_CHAN_ACCEL_XYZ, SENSOR_ATTR_SLOPE_TH, &fifth_of_a_g);
}

int call(void)
{
	static const struct sensor_trigger motion = {.type = SENSOR_TRIG_MOTION, .chan = SENSOR_CHAN_ACCEL_XYZ};

	return sensor_trigger_set(&driver, &motion, on_motion);
}
