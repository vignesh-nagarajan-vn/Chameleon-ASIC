/* What the user has chosen in the menu, from the EEPROM at 0x50. */
#include "bus.h"
#include "panel.h"

#define EEPROM 0x50
#define PLACE  0x40             /* brightness, language, volume, and their check */

struct panel panel;

int settings_start(void)
{
	uint8_t set[4];

	if (bus_read(EEPROM, PLACE, set, sizeof(set))) {
		return -1;
	}
	if (set[0] == 0 && set[1] == 0) {       /* it is still storing, and answers 0 */
		return LATER;
	}
	if ((set[0] ^ set[1] ^ set[2]) != set[3]) {
		return -1;
	}
	panel.brightness = set[0];
	panel.language = set[1];
	panel.volume = set[2];
	return 0;
}
