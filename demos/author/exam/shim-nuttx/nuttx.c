/* NuttX's side of ../bridge.h: an I2C bus with the calls of i2c_master.h. */
#include <nuttx/config.h>
#include <nuttx/i2c/i2c_master.h>
#include "bridge.h"

static int transfer(struct i2c_master_s *dev, struct i2c_msg_s *msgs, int count)
{
	struct part parts[2];

	if (count > 2) {
		return -EINVAL;
	}
	for (int i = 0; i < count; i++) {
		parts[i] = (struct part){.data = msgs[i].buffer, .length = msgs[i].length,
			.read = msgs[i].flags & I2C_M_READ, .start = !(msgs[i].flags & I2C_M_NOSTART),
			.stop = !(msgs[i].flags & I2C_M_NOSTOP)};
	}
	return bridge(msgs[0].addr, parts, count);
}

static const struct i2c_ops_s ops = {.transfer = transfer};
static struct i2c_master_s bus = {.ops = &ops};

struct i2c_master_s *nuttx_bus(void) { return &bus; }

void nuttx_sleep(uint32_t us) { bridge_sleep(us); }

void *kmm_zalloc(size_t n)
{
	static uint64_t block[256];
	static size_t used;
	void *p = &block[used];

	used += (n + 7) / 8;
	return used > 256 ? 0 : memset(p, 0, n);
}

int register_driver(const char *path, const struct file_operations *fops, int mode, void *priv) { return 0; }
int work_queue(int queue, struct work_s *work, void (*worker)(void *), void *arg, clock_t delay) { return 0; }
int kthread_create(const char *name, int priority, int stack, int (*entry)(int, char **), char *const argv[])
{
	return 1;       /* it never runs: no case needs it */
}
