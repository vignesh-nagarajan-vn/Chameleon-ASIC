/* The lamp at the door blinks, to show that the controller is alive. */
#include "kernel.h"
#include "relay.h"
#include "settings.h"
#include "tasks.h"

void lamp(void)
{
	thread_sleep(settings.lamp.first * 4);
	for (;;) {
		if (!settings.lamp.every) {
			thread_sleep(NEVER);
		}
		uint8_t dark = relay_all() & ~LAMP;

		relay_write(dark | LAMP);
		thread_sleep(settings.lamp.length);
		relay_write(dark);
		thread_sleep(settings.lamp.every * 4);
	}
}
