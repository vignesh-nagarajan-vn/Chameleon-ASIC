#include "station.h"

static uint8_t today = 0xFF, slot;

void peaks_add(uint8_t degrees, uint8_t day)
{
	if (day != today) {                     /* a new day takes the oldest place */
		if (today != 0xFF) {
			slot = (slot + 1) % options.days;
		}
		today = day;
		station.peaks[slot] = degrees;
	}
	if (degrees > station.peaks[slot]) {
		station.peaks[slot] = degrees;
	}
}
