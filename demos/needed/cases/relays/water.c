/* Waters the beds, in short pulses so that it can sink in. */
#include "bus.h"
#include "kernel.h"
#include "relay.h"
#include "settings.h"
#include "tasks.h"

#define SOIL     0x40
#define MOISTURE 0x01

static void pulse(void)
{
	uint8_t others = relay_all();

	relay_write(others | PUMP);
	thread_sleep(settings.water.length);
	relay_write(others);
}

void water(void)
{
	thread_sleep(settings.water.first * 4);
	while (settings.water.every) {
		int moisture = bus_get(SOIL, MOISTURE);

		if (moisture >= 0 && moisture < settings.dry) {
			pulse();
		}
		thread_sleep(settings.water.every * 4);
	}
	thread_sleep(NEVER);
}
