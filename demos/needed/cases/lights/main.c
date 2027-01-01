#include <zephyr/device.h>
#include "kernel.h"
#include "lights.h"

extern const struct device driver;         /* drivers/led/lp50xx.c defines both */
extern int (*const driver_init)(const struct device *);

int app(void)
{
	if (options_load() || driver_init(&driver)) {
		return -1;
	}
	thread_start(mood);
	thread_start(battery);
	thread_start(door);
	thread_start(night);
	thread_sleep(120);              /* long enough to see it */
	return 0;
}
