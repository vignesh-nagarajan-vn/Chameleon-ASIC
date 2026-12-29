/* i2c_transfer() for i2c.h: one ioctl of /dev/i2c-22. Linux puts a repeated START before each of its
   messages, so writes that belong together become one message here. */
#include "i2c.h"
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>

#define I2C_RDWR 0x0707         /* linux/i2c-dev.h, which has a struct i2c_msg of its own */
#define I2C_M_RD 1

const struct device i2c0;
static int bus = -1;

__attribute__((constructor)) static void open_bus(void)
{
	bus = open("/dev/i2c-22", O_RDWR);
	if (bus < 0) {
		perror("/dev/i2c-22");
		exit(2);
	}
}

int i2c_transfer(const struct device *unused, struct i2c_msg *m, int count, uint16_t device)
{
	/* The kernel's struct i2c_msg and struct i2c_rdwr_ioctl_data */
	struct { uint16_t addr, flags, len; uint8_t *buf; } to[4];
	struct { void *msgs; uint32_t nmsgs; } all = { to, 0 };
	uint8_t text[64];
	int n = 0, k = 0;

	for (; k < count; k++) {
		if (k && !(m[k].flags & (I2C_MSG_READ | I2C_MSG_RESTART))) {
			memcpy(text + to[n - 1].len, m[k].buf, m[k].len);
			to[n - 1].len += m[k].len;
			continue;
		}
		to[n].addr = device;
		to[n].flags = m[k].flags & I2C_MSG_READ ? I2C_M_RD : 0;
		to[n].len = m[k].len;
		to[n].buf = m[k].buf;
		if (!to[n].flags) {
			to[n].buf = memcpy(text, m[k].buf, m[k].len);
		}
		n++;
	}
	all.nmsgs = n;
	/* An EEPROM does not answer while it writes. The data sheet says to ask again */
	for (k = 0; ioctl(bus, I2C_RDWR, &all) < 0; k++) {
		if (errno != ENXIO || k == 100) {
			fprintf(stderr, "I2C_RDWR to 0x%02x: %s, asked %d times\n", device, strerror(errno), k + 1);
			exit(3);
		}
	}
	return 0;
}

void finished(void)
{
	exit(0);
}
