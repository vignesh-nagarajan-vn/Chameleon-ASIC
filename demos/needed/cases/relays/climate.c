#include <stdbool.h>
#include "bus.h"
#include "climate.h"
#include "kernel.h"
#include "relay.h"
#include "settings.h"

#define THERMOMETER 0x48
#define FROST       4           /* degrees: heat, whatever is set */

uint8_t degrees;

static bool heating, mixing;

static void heater(bool on)
{
	if (on != heating) {
		heating = on;
		relay_set(HEATER, on);
	}
}

static void inner_fan(bool on)
{
	if (on != mixing) {
		mixing = on;
		relay_set(FAN, on);
	}
}

void climate(void)
{
	for (;;) {
		int now = bus_get(THERMOMETER, 0x00);

		if (now >= 0) {
			degrees = now;
			if (degrees >= settings.warm) {
				heater(false);
			} else if (degrees <= settings.cold || degrees <= FROST) {
				heater(true);
			}
			inner_fan(heating);
		}
		thread_sleep(20);
	}
}
