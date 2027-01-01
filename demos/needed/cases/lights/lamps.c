/* The way to Zephyr's LED driver. */
#include <zephyr/device.h>
#include <zephyr/drivers/led.h>
#include "lights.h"

#define COLOUR(lamp) (4 + LAMPS + 3 * (lamp))   /* the channel of its red part */

extern const struct device driver;         /* drivers/led/lp50xx.c defines it */

void lamps_show(enum lamp first, int n, const uint8_t *rgb)
{
	led_write_channels(&driver, COLOUR(first), 3 * n, rgb);
}
