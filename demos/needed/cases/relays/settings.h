/* What the owner has set, from the EEPROM (24C02 at 0x50). */
#ifndef SETTINGS_H
#define SETTINGS_H

#include <stdint.h>

struct pulse {
	uint8_t every;          /* ticks / 4 from one to the next. 0: never */
	uint8_t length;         /* ticks */
	uint8_t first;          /* ticks / 4 until the first one */
};

struct settings {
	uint8_t warm;           /* degrees: the heater goes off */
	uint8_t cold;           /* degrees: the heater goes on */
	uint8_t dry;            /* percent of soil moisture: the pump may run */
	uint8_t hot;            /* degrees: the horn sounds */
	struct pulse water, air, lamp, horn;
};

extern struct settings settings;

int settings_load(void);

#endif
