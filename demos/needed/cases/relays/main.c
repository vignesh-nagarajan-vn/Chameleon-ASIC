/* The controller of a small greenhouse. */
#include "climate.h"
#include "kernel.h"
#include "relay.h"
#include "settings.h"
#include "tasks.h"

int app(void)
{
	if (relay_start() || settings_load()) {
		return -1;
	}
	thread_start(climate);
	thread_start(water);
	thread_start(air);
	thread_start(lamp);
	thread_start(horn);
	thread_sleep(160);              /* long enough to see it */
	return 0;
}
