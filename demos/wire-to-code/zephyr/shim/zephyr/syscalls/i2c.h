/* Shim: a Zephyr build generates this file. Without user mode the calls go
   straight to the functions in <zephyr/drivers/i2c.h>. */
static inline int i2c_configure(const struct device *dev, uint32_t dev_config)
{
	return z_impl_i2c_configure(dev, dev_config);
}

static inline int i2c_transfer(const struct device *dev, struct i2c_msg *msgs, uint8_t num_msgs,
			       uint16_t addr)
{
	return z_impl_i2c_transfer(dev, msgs, num_msgs, addr);
}
