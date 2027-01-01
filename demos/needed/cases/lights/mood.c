/* The porch goes slowly from one colour to the other and back. */
#include <string.h>
#include "kernel.h"
#include "lights.h"

void mood(void)
{
	uint8_t rgb[3 * LAMPS];

	for (unsigned int step = 0;; step++) {
		for (int lamp = 0; lamp < options.porch_lamps; lamp++) {
			memcpy(rgb + 3 * lamp, colour((step + lamp) & 1 ? NIGHT : DUSK), 3);
		}
		lamps_show(PORCH, options.porch_lamps, rgb);
		thread_sleep(options.mood_every);
	}
}
