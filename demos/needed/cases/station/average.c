#include "station.h"

static uint8_t next, filled;

void average_add(uint8_t degrees)
{
	unsigned int sum = 0;

	station.samples[next] = degrees;
	next = (next + 1) % options.window;
	if (filled < options.window) {
		filled++;
	}
	for (int i = 0; i < filled; i++) {
		sum += station.samples[i];
	}
	station.shown = (sum + filled / 2) / filled;
}
