#include <string.h>
#include "bus.h"
#include "settings.h"

#define EEPROM 0x50
#define PLACE  0x10             /* 16 bytes, then their sum */

struct settings settings;

int settings_load(void)
{
	uint8_t raw[16], sum = 0x5A;

	if (bus_read(EEPROM, PLACE, raw, sizeof(raw))) {
		return -1;
	}
	for (unsigned int i = 0; i < sizeof(raw); i++) {
		sum += raw[i];
	}
	if (bus_get(EEPROM, PLACE + sizeof(raw)) != sum) {
		return -1;
	}
	memcpy(&settings, raw, sizeof(settings));
	return 0;
}
