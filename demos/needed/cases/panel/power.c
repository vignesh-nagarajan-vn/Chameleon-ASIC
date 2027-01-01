/* On a weak battery the display must not be bright. The gauge is at 0x36. */
#include "bus.h"
#include "panel.h"

#define GAUGE   0x36
#define PERCENT 0x06
#define READY   0x3D            /* 0: the first measurement is there */

#define WEAK    20              /* percent */
#define DIM     30

int power_start(void)
{
	int busy = bus_get(GAUGE, READY);

	if (busy) {
		return busy < 0 ? busy : LATER;
	}
	if (bus_get(GAUGE, PERCENT) < WEAK) {
		panel.brightness = DIM;
	}
	return 0;
}
