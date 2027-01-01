#include "bus.h"
#include "kernel.h"
#include "station.h"

#define SENSOR 0x48
#define CLOCK  0x51             /* PCF8563 */

static uint8_t decimal(uint8_t bcd)
{
	return (bcd >> 4) * 10 + (bcd & 15);
}

int app(void)
{
	if (options_load()) {
		return -1;
	}
	corrections_load();
	for (int round = 0; round < 13; round++) {
		uint8_t clock[2] = {0, 0};              /* hour, day */
		int degrees = bus_get(SENSOR, 0x00);

		bus_read(CLOCK, 0x04, clock, 2);
		profile_hour(decimal(clock[0] & 0x3F));
		if (degrees >= 0) {
			degrees = corrected(degrees);
			average_add(degrees);
			peaks_add(degrees, decimal(clock[1] & 0x3F));
		}
		remote_poll();
		guard();
		thread_sleep(10);
	}
	return 0;
}
