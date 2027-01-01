/* The level meter: a bar of six lamps. The microphone is at 0x1B. */
#include "bus.h"
#include "kernel.h"
#include "matrix.h"
#include "plan.h"

#define MICROPHONE 0x1B
#define LEVEL      0x05

void meter(void)
{
	uint8_t bar[6];

	thread_sleep(plan.meter.first);
	for (;;) {
		int level = bus_get(MICROPHONE, LEVEL);

		for (int i = 0; i < 6; i++) {
			bar[i] = level > 40 * i ? 0x80 : 0x00;
		}
		matrix_bank(METER_BANK);
		matrix_row(2, bar, 6);
		thread_sleep(plan.meter.every);
	}
}
