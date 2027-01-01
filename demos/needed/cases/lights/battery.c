/* Green, amber or red. The gauge (at 0x36) measures on request, and the bus has to
   be quiet while it does. */
#include "bus.h"
#include "kernel.h"
#include "lights.h"

#define GAUGE   0x36
#define REQUEST 0x60
#define PERCENT 0x06

static uint8_t percent = 100;

static void measure(void)
{
	int value;

	bus_take();
	bus_put(GAUGE, REQUEST, 1);
	thread_sleep(3);
	value = bus_get(GAUGE, PERCENT);
	bus_give();
	if (value >= 0) {
		percent = value;
	}
}

void battery(void)
{
	for (;;) {
		thread_sleep(options.battery_every);
		measure();
		lamps_show(BATTERY, 1, colour(percent > 50 ? GREEN : percent > 15 ? AMBER : RED));
	}
}
