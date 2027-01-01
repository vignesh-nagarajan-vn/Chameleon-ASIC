#include <string.h>
#include "bus.h"
#include "kernel.h"

#define MOST 16

int wire(uint8_t device, uint8_t *out, int n, uint8_t *in, int m);      /* the two pins */

static struct mutex bus;
static int depth;
static int holder;

void bus_take(void)
{
	if (depth && holder == thread_self()) {
		depth++;
		return;
	}
	mutex_lock(&bus);
	holder = thread_self();
	depth = 1;
}

void bus_give(void)
{
	if (--depth == 0) {
		mutex_unlock(&bus);
	}
}

int bus_write(uint8_t device, uint8_t reg, const uint8_t *data, int n)
{
	uint8_t message[1 + MOST];
	int err;

	if (n > MOST) {
		return -1;
	}
	message[0] = reg;
	memcpy(message + 1, data, n);
	bus_take();
	err = wire(device, message, n + 1, 0, 0);
	bus_give();
	return err;
}

int bus_read(uint8_t device, uint8_t reg, uint8_t *data, int n)
{
	int err;

	bus_take();
	err = wire(device, &reg, 1, data, n);
	bus_give();
	return err;
}

int bus_put(uint8_t device, uint8_t reg, uint8_t value)
{
	return bus_write(device, reg, &value, 1);
}

int bus_get(uint8_t device, uint8_t reg)
{
	uint8_t value;
	int err = bus_read(device, reg, &value, 1);

	return err ? err : value;
}
