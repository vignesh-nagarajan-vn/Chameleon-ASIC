#include <nuttx/config.h>
#include <nuttx/sensors/lis2mdl.h>
#include <nuttx/sensors/sensor.h>
#include "board.h"

static struct sensor_lowerhalf_s *sensor;

/* What NuttX's sensor framework does with a driver: it keeps it */
int sensor_register(struct sensor_lowerhalf_s *lower, int devno) { sensor = lower; return 0; }
int sensor_unregister(struct sensor_lowerhalf_s *lower, int devno) { return 0; }

static int attach(xcpt_t handler, void *arg) { return 0; }

int prepare(void) { return lis2mdl_register(nuttx_bus(), 0, 0x1E, attach); }

/* The device of this demo measures nothing, so the test ends with "not within the
   limits", after all of its messages */
int call(void) { return sensor->ops->selftest(sensor, NULL, 0) == -EAGAIN ? 0 : -1; }
