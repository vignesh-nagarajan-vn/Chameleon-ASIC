/* Between another project's driver and the bus of the board. Only this file is
   included on both sides, because the names of two systems do not meet in one file. */
#ifndef BRIDGE_H
#define BRIDGE_H

#include <stdint.h>

struct part {                   /* one message on the bus */
	uint8_t *data;
	uint32_t length;
	int read, start, stop;  /* start: it begins with a (repeated) start */
};

int bridge(uint8_t address, const struct part *parts, int count);
void bridge_sleep(uint32_t us);

#endif
