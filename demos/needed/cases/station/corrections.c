/* The table that the factory has measured. The EEPROM has its length in front. */
#include "bus.h"
#include "station.h"

#define EEPROM 0x50
#define TABLE  0x20

void corrections_load(void)
{
	int n = bus_get(EEPROM, TABLE);

	if (n > 0 && n != 0xFF) {
		bus_read(EEPROM, TABLE + 1, (uint8_t *)station.corrections, n);
	}
}

uint8_t corrected(uint8_t degrees)
{
	unsigned int part = degrees / 20;

	if (part >= CORRECTIONS) {
		part = CORRECTIONS - 1;
	}
	return degrees + station.corrections[part];
}
