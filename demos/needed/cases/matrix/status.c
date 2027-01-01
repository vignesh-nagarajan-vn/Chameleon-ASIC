/* The temperature as dots, one for every 10 degrees. The sensor (at 0x49) measures
   on request, and wants a quiet bus while it does. */
#include "bus.h"
#include "kernel.h"
#include "matrix.h"
#include "plan.h"

#define SENSOR    0x49
#define ONCE      0x01
#define VALUE     0x00
#define MEASURING 4             /* ticks */

static int measure(void)
{
	int degrees;

	bus_take();
	bus_put(SENSOR, ONCE, 0x80);
	thread_sleep(MEASURING);
	degrees = bus_get(SENSOR, VALUE);
	bus_give();
	return degrees;
}

void status(void)
{
	uint8_t dots[4];
	int degrees = 0;

	thread_sleep(plan.status.first);
	for (;;) {
		for (int i = 0; i < 4; i++) {
			dots[i] = degrees >= 10 * (i + 1) ? 0x40 : 0;
		}
		matrix_bank(STATUS_BANK);
		matrix_row(6, dots, 4);
		degrees = measure();                    /* for the next time */
		thread_sleep(plan.status.every);
	}
}
