/* Four keys behind a port expander at 0x21. A key gives 0 while it is down. */
#include "bus.h"
#include "panel.h"

#define KEYS 0x21

void buttons(void)
{
	static uint8_t before = 0xFF;
	int now = bus_get(KEYS, 0x00);
	uint8_t pressed;

	if (now < 0) {
		return;
	}
	pressed = before & ~now;
	before = now;
	if (pressed & 1 && panel.page < 9) {
		panel.page++;
	}
	if (pressed & 2 && panel.page > 1) {
		panel.page--;
	}
	if (pressed & 4 && panel.brightness < 240) {
		panel.brightness += 16;
	}
	if (pressed & 8 && panel.brightness > 16) {
		panel.brightness -= 16;
	}
}
