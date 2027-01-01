#include <string.h>
#include "bus.h"
#include "station.h"

#define EEPROM 0x50
#define PLACE  0x08

struct station station;
struct options options;

int options_load(void)
{
	return bus_read(EEPROM, PLACE, (uint8_t *)&options, sizeof(options));
}
