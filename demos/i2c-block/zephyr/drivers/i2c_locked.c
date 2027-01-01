/* A lock around an I2C driver that has none. i2c_sifive.c of Zephyr polls and does not take a lock,
   so two threads that call it at once would mix up their bytes. Programs put a mutex around it
   themselves. This is that mutex, in the shape of a device. Ours.

   It evens out two more things, so that the driver stays as it is. The driver puts the address on the
   wire as it gets it, without the shift that makes room for the read bit. And it sends a START before
   each message, also before the second part of one write, which i2c_burst_write() makes. So here such
   parts are put together first. */
#define DT_DRV_COMPAT held_i2c_locked

#include <string.h>
#include <zephyr/kernel.h>
#include <zephyr/drivers/i2c.h>

struct i2c_locked_data {
	struct k_mutex lock;
	uint8_t together[32];
};

static int i2c_locked_transfer(const struct device *dev, struct i2c_msg *msgs, uint8_t num_msgs, uint16_t addr)
{
	struct i2c_locked_data *data = dev->data;
	struct i2c_msg one;
	int ret = -EINVAL;

	k_mutex_lock(&data->lock, K_FOREVER);
	if (num_msgs == 2 && !((msgs[0].flags | msgs[1].flags) & I2C_MSG_READ) &&
	    !(msgs[1].flags & I2C_MSG_RESTART)) {
		if (msgs[0].len + msgs[1].len <= sizeof(data->together)) {
			memcpy(data->together, msgs[0].buf, msgs[0].len);
			memcpy(data->together + msgs[0].len, msgs[1].buf, msgs[1].len);
			one = (struct i2c_msg){ .buf = data->together, .len = msgs[0].len + msgs[1].len,
						.flags = msgs[1].flags };
			ret = i2c_transfer(dev->config, &one, 1, addr << 1);
		}
	} else {
		ret = i2c_transfer(dev->config, msgs, num_msgs, addr << 1);
	}
	k_mutex_unlock(&data->lock);
	return ret;
}

static int i2c_locked_configure(const struct device *dev, uint32_t config)
{
	return i2c_configure(dev->config, config);
}

static DEVICE_API(i2c, i2c_locked_api) = {
	.configure = i2c_locked_configure,
	.transfer = i2c_locked_transfer,
};

#define I2C_LOCKED(n)                                                                                                \
	static struct i2c_locked_data i2c_locked_data_##n = { .lock = Z_MUTEX_INITIALIZER(i2c_locked_data_##n.lock) }; \
	I2C_DEVICE_DT_INST_DEFINE(n, NULL, NULL, &i2c_locked_data_##n, DEVICE_DT_GET(DT_INST_PHANDLE(n, i2c_parent)), \
				  POST_KERNEL, CONFIG_I2C_LOCKED_INIT_PRIORITY, &i2c_locked_api);

DT_INST_FOREACH_STATUS_OKAY(I2C_LOCKED)
