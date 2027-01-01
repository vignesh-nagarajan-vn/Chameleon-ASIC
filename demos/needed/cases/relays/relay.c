#include "bus.h"
#include "relay.h"

#define EXPANDER  0x20
#define OUTPUT    0x01
#define DIRECTION 0x03

static uint8_t state;

int relay_start(void)
{
	relay_write(0);
	return bus_put(EXPANDER, DIRECTION, 0x00);
}

uint8_t relay_all(void)
{
	return state;
}

void relay_write(uint8_t all)
{
	state = all;
	bus_put(EXPANDER, OUTPUT, all);
}

void relay_set(uint8_t which, bool on)
{
	relay_write(on ? state | which : state & ~which);
}
