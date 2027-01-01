/* Commands from the radio module (0x2A). It keeps them until they are read:
   register 0 has how many are waiting, register 1 gives the next one, 2 bytes. */
#include "bus.h"
#include "station.h"

#define RADIO 0x2A

static uint8_t answer[DAYS];

void remote_poll(void)
{
	int waiting = bus_get(RADIO, 0x00);
	uint8_t command[2];

	while (waiting-- > 0) {
		if (bus_read(RADIO, 0x01, command, sizeof(command))) {
			return;
		}
		switch (command[0]) {
		case 'A':                       /* another alarm */
			station.alarm = command[1];
			break;
		case 'C':                       /* the table was measured again */
			corrections_load();
			break;
		case 'P':                       /* which peaks were there? */
			for (int i = 0; i < DAYS; i++) {
				answer[i] = station.peaks[i];
			}
			bus_write(RADIO, 0x10, answer, DAYS);
			break;
		case 'T':                       /* how warm is it? */
			bus_put(RADIO, 0x18, station.shown);
			break;
		}
	}
}
