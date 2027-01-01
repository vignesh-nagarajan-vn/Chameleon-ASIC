#include "kernel.h"
#include "matrix.h"
#include "plan.h"

int app(void)
{
	if (plan_load() || matrix_start()) {
		return -1;
	}
	thread_start(text);
	thread_start(meter);
	thread_start(keys);
	thread_start(status);
	thread_start(dimmer);
	thread_sleep(120);              /* long enough to see it */
	return 0;
}
