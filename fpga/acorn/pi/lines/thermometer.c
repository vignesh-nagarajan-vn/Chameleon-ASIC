/* Another program on the same bus: it reads the thermometer, again and again. */
#include "i2c.h"
#include <unistd.h>

extern const struct device i2c0;

int main(void)
{
	uint8_t degrees[2];

	for (;;) {
		i2c_burst_read(&i2c0, 0x48, 0, degrees, 2);
		usleep(1000 + rand() % 4000);
	}
}
