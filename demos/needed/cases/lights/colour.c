#include "lights.h"

uint8_t palette[COLOURS][3] = {
	[DARK] = {0, 0, 0},
	[RED] = {250, 0, 0},
	[GREEN] = {0, 200, 0},
	[AMBER] = {220, 120, 0},
	[DUSK] = {60, 20, 160},
	[NIGHT] = {10, 30, 220},
};

const uint8_t *colour(enum colour which)
{
	static uint8_t weaker[3];

	for (int i = 0; i < 3; i++) {
		weaker[i] = palette[which][i] * options.strength / 255;
	}
	return weaker;
}
