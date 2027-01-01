/* The controller of the display, at 0x3C. */
#include "bus.h"
#include "panel.h"

#define DISPLAY    0x3C
#define ON         0x01
#define PAGE       0x08
#define BRIGHTNESS 0x10
#define STATUS     0x7F         /* bit 7: still busy with its own start */

#define AT_START   40           /* dim, until somebody knows better */

static struct panel shown;

int display_start(void)
{
	int status = bus_get(DISPLAY, STATUS);

	if (status < 0) {
		return status;
	}
	if (status & 0x80) {
		return LATER;
	}
	panel.brightness = AT_START;
	panel.page = 1;
	return bus_put(DISPLAY, ON, 1);
}

void show(void)
{
	if (panel.brightness != shown.brightness) {
		bus_put(DISPLAY, BRIGHTNESS, panel.brightness);
	}
	if (panel.page != shown.page) {
		bus_put(DISPLAY, PAGE, panel.page);
	}
	shown = panel;
}
