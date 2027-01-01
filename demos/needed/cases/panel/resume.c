/* After a short loss of power the panel goes on where it was. The clock at 0x52 has
   a few bytes of memory and a battery: a mark, the page, the brightness. */
#include "bus.h"
#include "panel.h"

#define CLOCK  0x52
#define FLAGS  0x0E             /* bit 1: its own start is not over */
#define MEMORY 0x20
#define MARK   0xA7

int resume_start(void)
{
	uint8_t kept[3];
	int flags = bus_get(CLOCK, FLAGS);

	if (flags < 0) {
		return flags;
	}
	if (flags & 2) {
		return LATER;
	}
	if (bus_read(CLOCK, MEMORY, kept, sizeof(kept))) {
		return -1;
	}
	if (kept[0] == MARK) {
		panel.page = kept[1];
		panel.brightness = kept[2];
	}
	return 0;
}
