/* A first guess from the light in the room. The sensor is at 0x29. */
#include "bus.h"
#include "panel.h"

#define LIGHT  0x29
#define ENABLE 0x00
#define STATUS 0x13             /* bit 0: there is a value */
#define VALUE  0x14

int light_start(void)
{
	static uint8_t enabled;
	int value;

	if (!enabled) {
		if (bus_put(LIGHT, ENABLE, 0x03)) {
			return -1;
		}
		enabled = 1;
	}
	if (!(bus_get(LIGHT, STATUS) & 1)) {
		return LATER;
	}
	value = bus_get(LIGHT, VALUE);
	panel.brightness = value < 10 ? 20 : value > 127 ? 255 : 2 * value;
	return 0;
}
