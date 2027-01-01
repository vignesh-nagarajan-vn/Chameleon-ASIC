#include "bus.h"
#include "plan.h"

struct plan plan;

int plan_load(void)
{
	return bus_read(0x50, 0x30, (uint8_t *)&plan, sizeof(plan));
}
