/* One of the programs of the long run: it writes a number into a register of the thermometer, reads it back, and
   reads 1 to 8 bytes of the EEPROM, whose content it knows. For SECONDS seconds. It stops at nothing and counts all. */
#include <errno.h>
#include <fcntl.h>
#include <linux/i2c-dev.h>
#include <linux/i2c.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

static int bus;
static long transfers, bytes, failed, wrong;

static int send(struct i2c_msg *m, int n)
{
	struct i2c_rdwr_ioctl_data all = { m, n };

	transfers++;
	for (int k = 0; k < n; k++)
		bytes += m[k].len;
	if (ioctl(bus, I2C_RDWR, &all) == n)
		return 1;
	failed++;
	fprintf(stderr, "%ld errno %d\n", (long)time(0), errno);
	return 0;
}

int main(int n, char **word)
{
	unsigned char reg = atoi(word[2]), from[8];
	time_t end = time(0) + atol(word[3]), tell = time(0);
	unsigned x = reg + 1;

	bus = open(word[1], O_RDWR);
	while (time(0) < end) {
		x = x * 1103515245u + 12345u;
		unsigned char to[3] = { reg, x >> 24, x >> 16 }, at = x >> 8, count = 1 + (x >> 20) % 8;
		struct i2c_msg put = { 0x48, 0, 3, to }, get[2] = {{ 0x48, 0, 1, &reg }, { 0x48, I2C_M_RD, 2, from }},
			       mem[2] = {{ 0x50, 0, 1, &at }, { 0x50, I2C_M_RD, count, from }};

		if (send(&put, 1) && send(get, 2) && (from[0] != to[1] || from[1] != to[2])) {
			wrong++;
			fprintf(stderr, "%ld register %d: %02x%02x, not %02x%02x\n", (long)time(0), reg, from[0], from[1], to[1], to[2]);
		}
		if (send(mem, 2))
			for (int k = 0; k < count; k++)
				if (from[k] != (unsigned char)(((at + k) & 255) * 167 + 13)) {
					wrong++;
					fprintf(stderr, "%ld EEPROM %02x: %02x\n", (long)time(0), (at + k) & 255, from[k]);
				}
		if (time(0) >= tell) {
			printf("{\"time\": %ld, \"register\": %d, \"transfers\": %ld, \"bytes\": %ld, \"failed\": %ld, \"wrong\": %ld}\n",
			       (long)time(0), reg, transfers, bytes, failed, wrong);
			fflush(stdout);
			tell += 60;
		}
	}
	printf("{\"time\": %ld, \"register\": %d, \"transfers\": %ld, \"bytes\": %ld, \"failed\": %ld, \"wrong\": %ld, \"end\": true}\n",
	       (long)time(0), reg, transfers, bytes, failed, wrong);
	return 0;
}
