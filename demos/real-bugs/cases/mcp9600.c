#include <zephyr/drivers/sensor.h>
#include <zephyr/drivers/sensor/mcp9600.h>
#include "board.h"

int prepare(void) { return 0; }

int call(void)
{
	struct sensor_value type_j = {.val1 = 1};

	return sensor_attr_set(&driver, SENSOR_CHAN_ALL,
			       (enum sensor_attribute)SENSOR_ATTR_MCP9600_THERMOCOUPLE_TYPE, &type_j);
}
