/* The whole panel gets darker in a dark room. The light sensor is at 0x29. */
#include "bus.h"
#include "kernel.h"
#include "matrix.h"
#include "plan.h"

#define LIGHT   0x29
#define VALUE   0x14
#define CURRENT 0x34            /* function bank: brightness of all lamps */

void dimmer(void)
{
	int light;

	thread_sleep(plan.dimmer.first);
	for (;;) {
		light = bus_get(LIGHT, VALUE);
		matrix_bank(FUNCTION_BANK);
		matrix_put(CURRENT, light < 32 ? 32 : light);
		thread_sleep(plan.dimmer.every);
	}
}
