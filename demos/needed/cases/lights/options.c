#include "bus.h"
#include "lights.h"

struct options options;

int options_load(void)
{
	return bus_read(0x50, 0x60, (uint8_t *)&options, sizeof(options));
}
