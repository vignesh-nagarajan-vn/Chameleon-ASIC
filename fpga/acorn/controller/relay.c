/* Two programs for limits.py. `relay serve` owns the bus and writes what others ask for. `relay ask VALUE` asks.
   `relay same 0` and `relay same 1` write from two equal calls in two branches, which the compiler makes into one. */
#include <fcntl.h>
#include <linux/i2c-dev.h>
#include <linux/i2c.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

static int bus;
volatile int lamp;

__attribute__((noinline)) int save(int value)
{
	unsigned char to[2] = { 0x42, value };
	struct i2c_msg m = { 0x50, 0, 2, to };
	struct i2c_rdwr_ioctl_data all = { &m, 1 };

	return ioctl(bus, I2C_RDWR, &all);
}

__attribute__((noinline)) int same(int way)
{
	int sum = 0;

	if (way) {
		lamp = 7;
		sum += save(0x77);
	} else {
		lamp = 3;
		sum += save(0x77);
	}
	return sum * 3 + way;
}

int main(int count, char **word)
{
	struct sockaddr_un at = { AF_UNIX };
	int s = socket(AF_UNIX, SOCK_STREAM, 0), one;
	unsigned char value;

	bus = open(getenv("BUS"), O_RDWR);
	strcpy(at.sun_path, getenv("AT"));
	if (!strcmp(word[1], "same"))
		return same(atoi(word[2])) < 3;
	if (!strcmp(word[1], "ask")) {
		value = atoi(word[2]);
		if (connect(s, (void *)&at, sizeof at) || write(s, &value, 1) != 1)
			return 1;
		return read(s, &value, 1) != 1;
	}
	unlink(at.sun_path);
	if (bind(s, (void *)&at, sizeof at) || listen(s, 1))
		return 1;
	while ((one = accept(s, 0, 0)) >= 0) {
		if (read(one, &value, 1) == 1) {
			save(value);
			if (write(one, &value, 1) != 1)
				return 1;
		}
		close(one);
	}
	return 0;
}
