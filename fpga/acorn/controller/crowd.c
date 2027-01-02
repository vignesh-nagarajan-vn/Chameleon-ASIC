#include "crowd.h"

static int bus = -1, out = -1;
static __thread unsigned source, number, state;

__attribute__((constructor)) static void begin(void)
{
	bus = open(getenv("BUS"), O_RDWR);
	out = open(getenv("LOG"), O_WRONLY | O_APPEND | O_CREAT, 0644);
	if (bus < 0 || out < 0) {
		perror("crowd");
		exit(2);
	}
}

int rnd(int below)
{
	state = state * 1103515245u + 12345u;
	return (int)((state >> 16) % (unsigned)below);
}

int transfer(int line, const struct part *parts, int count)
{
	unsigned char to[8][4], from[8][4];
	struct i2c_msg m[16];
	struct i2c_rdwr_ioctl_data all = { m, 0 };
	char text[512];
	int k, n = 0, asked = 0;

	for (k = 0; k < count; k++) {
		unsigned value = source << 11 | (number++ & 0x7ff);
		int device = parts[k].kind == 'e' ? 0x50 : 0x48;

		to[k][0] = parts[k].reg;
		to[k][1] = value >> 8;
		to[k][2] = value & 0xff;
		m[n++] = (struct i2c_msg){ device, 0, parts[k].kind == 'w' ? 3 : 1, to[k] };
		if (parts[k].kind != 'w')
			m[n++] = (struct i2c_msg){ device, I2C_M_RD, 2, from[k] };
	}
	all.nmsgs = n;
	while (ioctl(bus, I2C_RDWR, &all) < 0) {
		n = snprintf(text, sizeof text, "error %d %d %d\n", getpid(), line, errno);
		if (write(out, text, n) < 0 || ++asked == 5)
			exit(3);
	}
	for (k = n = 0; k < count; k++) {
		const unsigned char *v = parts[k].kind == 'w' ? to[k] + 1 : from[k];

		n += snprintf(text + n, sizeof text - n, "%d %d %d %c %d %d %d\n", getpid(), (int)syscall(SYS_gettid), line,
			      parts[k].kind, parts[k].reg, v[0] << 8 | v[1], k);
	}
	if (write(out, text, n) < 0)            /* one call, so the lines of two threads do not mix */
		exit(4);
	return from[0][0] & 1;
}

int start(unsigned who, int (*work)(int))
{
	int sum = 0;

	source = who;
	state = who * 7919u + (unsigned)atoi(getenv("SEED"));
	for (;;) {
		sum += work(rnd(8));
		usleep(200 + rnd(3000));
	}
	return sum;
}
