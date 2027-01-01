/* A chirp when it is too hot, or when the soil sensor does not answer. */
#include <stdbool.h>
#include "bus.h"
#include "climate.h"
#include "kernel.h"
#include "relay.h"
#include "settings.h"
#include "tasks.h"

static bool trouble(void)
{
	return degrees >= settings.hot || bus_get(0x40, 0x00) != 0x1E;  /* who are you? */
}

void horn(void)
{
	thread_sleep(settings.horn.first * 4);
	while (settings.horn.every) {
		if (trouble()) {
			uint8_t quiet = relay_all();

			relay_write(quiet ^ HORN);
			thread_sleep(settings.horn.length);
			relay_write(quiet);
		}
		thread_sleep(settings.horn.every * 4);
	}
	thread_sleep(NEVER);
}
