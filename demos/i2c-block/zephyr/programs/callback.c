/* A transfer that nobody waits for: i2c_transfer_cb() returns at once, and the interrupt calls a function
   when the bytes are through. Two other threads have work of their own. */
#include <zephyr/kernel.h>
#include <zephyr/drivers/i2c.h>

static const struct device *const bus = DEVICE_DT_GET(DT_NODELABEL(i2c0));
static uint8_t bytes[] = { 0x20, 1, 2, 3, 4, 5 };
static struct i2c_msg message = { .buf = bytes, .len = sizeof(bytes), .flags = I2C_MSG_WRITE | I2C_MSG_STOP };
volatile int through, other;

static void done(const struct device *dev, int result, void *userdata)
{
	through++;
}

static void sender(void *a, void *b, void *c)
{
	for (;;) {
		(void)i2c_transfer_cb(bus, &message, 1, 0x51, done, NULL);     /* this line is not on any stack */
		k_sleep(K_MSEC(5));
	}
}

static void worker(void *a, void *b, void *c)
{
	for (;;) {
		other++;
		k_busy_wait(50);
		k_yield();
	}
}

K_THREAD_DEFINE(sender_thread, 1024, sender, NULL, NULL, NULL, 4, 0, 0);
K_THREAD_DEFINE(worker_thread, 1024, worker, NULL, NULL, NULL, 5, 0, 0);
K_THREAD_DEFINE(second_thread, 1024, worker, NULL, NULL, NULL, 5, 0, 0);
