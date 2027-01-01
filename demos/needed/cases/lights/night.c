/* In the evening the first colours of the palette become bluer. The light sensor is at 0x29. */
#include "bus.h"
#include "kernel.h"
#include "lights.h"

void night(void)
{
	static uint8_t done;

	for (;;) {
		thread_sleep(options.night_every);
		if (!done && bus_get(0x29, 0x14) < 10) {
			for (int i = 0; i < options.night_colours; i++) {
				palette[i][2] += 30;
			}
			done = 1;
		}
		lamps_show(BATTERY, 1, colour(GREEN));  /* the evening greeting */
	}
}
