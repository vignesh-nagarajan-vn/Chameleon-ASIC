#include <zephyr/drivers/sensor.h>
#include "board.h"

int prepare(void) { return 0; }

int call(void) { return sensor_sample_fetch(&driver); }
