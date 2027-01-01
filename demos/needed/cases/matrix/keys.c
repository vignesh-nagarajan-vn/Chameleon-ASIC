/* The lamp in a key is on while the key is down. The keys are at 0x21. */
#include "bus.h"
#include "kernel.h"
#include "matrix.h"
#include "plan.h"

#define KEYS 0x21

void keys(void)
{
	uint8_t lamps[3];

	thread_sleep(plan.keys.first);
	for (;;) {
		int down = ~bus_get(KEYS, 0x00);

		for (int i = 0; i < 3; i++) {
			lamps[i] = down >> i & 1 ? 0xFF : 0x08;
		}
		matrix_bank(KEYS_BANK);
		matrix_row(4, lamps, 3);
		thread_sleep(plan.keys.every);
	}
}
