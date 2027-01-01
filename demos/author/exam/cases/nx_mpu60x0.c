#include <nuttx/config.h>
#include <nuttx/i2c/i2c_master.h>
#include <nuttx/sensors/mpu60x0.h>
#include "board.h"

int prepare(void)       /* the driver's start has the bug */
{
	struct mpu_config_s config = {.i2c = nuttx_bus(), .addr = 0x68};

	return mpu60x0_register("/dev/imu0", &config);
}

int call(void) { return 0; }
