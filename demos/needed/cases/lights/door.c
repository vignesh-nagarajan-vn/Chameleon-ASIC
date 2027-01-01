/* Red while the door is open, dark while it is closed. The contact is at 0x21, bit 0. */
#include <stdbool.h>
#include "bus.h"
#include "kernel.h"
#include "lights.h"

void door(void)
{
	int shown = -1;

	for (;;) {
		bool open = !(bus_get(0x21, 0x00) & 1);

		if (open != shown) {
			const uint8_t *rgb = colour(open ? RED : DARK);

			if (options.fade) {
				thread_sleep(options.fade);
			}
			lamps_show(DOOR, 1, rgb);
			shown = open;
		}
		thread_sleep(options.door_every);
	}
}
