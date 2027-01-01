/* Changes the air now and then, so that no mould grows. */
#include "kernel.h"
#include "relay.h"
#include "settings.h"
#include "tasks.h"

void air(void)
{
	uint8_t before;

	thread_sleep(settings.air.first * 4);
	while (settings.air.every) {
		before = relay_all();
		relay_write(before | VENT);
		thread_sleep(settings.air.length);
		relay_write(before);
		thread_sleep(settings.air.every * 4);
	}
	thread_sleep(NEVER);
}
