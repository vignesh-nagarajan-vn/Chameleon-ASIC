#include <zephyr/kernel.h>
#include <zephyr/drivers/i2c.h>
static const struct device *const bus = DEVICE_DT_GET(DT_NODELABEL(i2c0));
volatile unsigned int rounds[3]; volatile int failed[3]; uint8_t got[3];
static void work(void *a, void *b, void *c)
{
	int n = (int)a;
	for (;;) {
		failed[n] |= i2c_reg_write_byte(bus, 0x50 + n, 0x20, rounds[n] + 16 * n);
		failed[n] |= i2c_reg_read_byte(bus, 0x50 + n, 0x20, &got[n]);
		if (got[n] != (uint8_t)(rounds[n] + 16 * n)) failed[n] |= 1 << 16;
		rounds[n]++;
	}
}
K_THREAD_DEFINE(one, 1024, work, 0, 0, 0, 5, 0, 0);
K_THREAD_DEFINE(two, 1024, work, 1, 0, 0, 5, 0, 0);
K_THREAD_DEFINE(three, 1024, work, 2, 0, 0, 5, 0, 0);
