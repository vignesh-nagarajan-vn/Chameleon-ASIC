/* Four coloured lamps of a front door, at a Zephyr LED driver (LP5012 at 0x14):
   0 and 1 the mood of the porch, 2 the battery, 3 the door itself. */
#ifndef LIGHTS_H
#define LIGHTS_H

#include <stdint.h>

enum lamp { PORCH = 0, BATTERY = 2, DOOR = 3, LAMPS = 4 };
enum colour { DARK, RED, GREEN, AMBER, DUSK, NIGHT, COLOURS };

/* From the EEPROM at 0x50 */
struct options {
	uint8_t porch_lamps;    /* how many lamps the porch has */
	uint8_t strength;       /* 0 to 255, for all colours */
	uint8_t fade;           /* ticks before a new colour is shown. 0: at once */
	uint8_t night_colours;  /* how many colours are bluer at night */
	uint8_t mood_every, battery_every, door_every, night_every;     /* ticks */
};

extern struct options options;

int options_load(void);

extern uint8_t palette[COLOURS][3];

/* A colour, weaker by `strength`. */
const uint8_t *colour(enum colour which);

/* Shows colours on `n` lamps from `first` on. 3 bytes for each. */
void lamps_show(enum lamp first, int n, const uint8_t *rgb);

/* Threads */
void mood(void);
void battery(void);
void door(void);
void night(void);

#endif
