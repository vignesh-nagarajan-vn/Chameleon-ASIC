/* The driver of our DMA engine (rtl/i2c_dma.v). Ours.

   Upstream Zephyr has drivers that move I2C bytes by DMA, and none of them that also sleeps has a
   controller whose hardware is open. So this one is written for the demo. It is built as
   i2c_mcux.c of Zephyr is: a semaphore that is the lock of the bus, a second one that the interrupt
   gives when the transfer has ended, and calls with a callback that return at once. */
#define DT_DRV_COMPAT held_i2c_dma

#include <zephyr/kernel.h>
#include <zephyr/irq.h>
#include <zephyr/drivers/i2c.h>

/* the DMA engine */
#define LIST   0x0
#define STATUS 0x4
#define FAILED BIT(2)
#define ABORT  BIT(4)

/* the OpenCores I2C controller, a byte in each word */
#define PRESCALE_LOW  0x00
#define PRESCALE_HIGH 0x04
#define CONTROL       0x08
#define ENABLE        BIT(7)

#define MOST 4                          /* messages in one transfer */

struct message {                        /* as rtl/i2c_dma.v reads it */
	uint32_t head;
	void *buffer;
	uint32_t length;
};
#define STOP_AFTER BIT(8)
#define LAST       BIT(9)
#define GO_ON      BIT(10)              /* more bytes of the same write */

struct i2c_dma_config {
	mem_addr_t engine, controller;
	void (*irq_config)(void);
};

struct i2c_dma_data {
	struct k_sem lock;
	struct k_sem device_sync_sem;
	struct message list[MOST];
	int status;
#ifdef CONFIG_I2C_CALLBACK
	i2c_callback_t cb;
	void *userdata;
#endif
};

static void i2c_dma_reset(const struct i2c_dma_config *config)
{
	sys_write32(ABORT, config->engine + STATUS);
	sys_write8(0, config->controller + CONTROL);    /* lets go of both lines */
	sys_write8(ENABLE, config->controller + CONTROL);
}

static int i2c_dma_start(const struct device *dev, struct i2c_msg *msgs, uint8_t num_msgs, uint16_t addr)
{
	const struct i2c_dma_config *config = dev->config;
	struct i2c_dma_data *data = dev->data;

	if (num_msgs == 0 || num_msgs > MOST) {
		return -EINVAL;
	}
	for (int i = 0; i < num_msgs; i++) {
		data->list[i].head = addr << 1 | ((msgs[i].flags & I2C_MSG_READ) ? 1 : 0) |
				     ((msgs[i].flags & I2C_MSG_STOP) ? STOP_AFTER : 0) |
				     (i == num_msgs - 1 ? LAST : 0) |
				     (i > 0 && !((msgs[i - 1].flags | msgs[i].flags) & I2C_MSG_READ) &&
				      !(msgs[i - 1].flags & I2C_MSG_STOP) && !(msgs[i].flags & I2C_MSG_RESTART) ? GO_ON : 0);
		data->list[i].buffer = msgs[i].buf;
		data->list[i].length = msgs[i].len;
	}
	compiler_barrier();
	sys_write32((uint32_t)data->list, config->engine + LIST);
	return 0;
}

static int i2c_dma_transfer(const struct device *dev, struct i2c_msg *msgs, uint8_t num_msgs, uint16_t addr)
{
	struct i2c_dma_data *data = dev->data;
	int ret;

	k_sem_take(&data->lock, K_FOREVER);
	k_sem_reset(&data->device_sync_sem);
	ret = i2c_dma_start(dev, msgs, num_msgs, addr);
	if (ret == 0) {
		ret = k_sem_take(&data->device_sync_sem, K_MSEC(CONFIG_I2C_HELD_DMA_TIMEOUT_MS));
		if (ret == 0) {
			ret = data->status;
		} else {
			i2c_dma_reset(dev->config);
			ret = -ETIMEDOUT;
		}
	}
	k_sem_give(&data->lock);
	return ret;
}

#ifdef CONFIG_I2C_CALLBACK
static int i2c_dma_transfer_cb(const struct device *dev, struct i2c_msg *msgs, uint8_t num_msgs, uint16_t addr,
			       i2c_callback_t cb, void *userdata)
{
	struct i2c_dma_data *data = dev->data;
	int ret;

	if (k_sem_take(&data->lock, K_NO_WAIT) != 0) {
		return -EWOULDBLOCK;
	}
	data->cb = cb;
	data->userdata = userdata;
	ret = i2c_dma_start(dev, msgs, num_msgs, addr);
	if (ret != 0) {
		data->cb = NULL;
		k_sem_give(&data->lock);
	}
	return ret;
}
#endif

static void i2c_dma_isr(const struct device *dev)
{
	const struct i2c_dma_config *config = dev->config;
	struct i2c_dma_data *data = dev->data;

	data->status = (sys_read32(config->engine + STATUS) & FAILED) ? -EIO : 0;
	sys_write32(0, config->engine + STATUS);
#ifdef CONFIG_I2C_CALLBACK
	if (data->cb) {
		i2c_callback_t cb = data->cb;

		data->cb = NULL;
		k_sem_give(&data->lock);
		cb(dev, data->status, data->userdata);
		return;
	}
#endif
	k_sem_give(&data->device_sync_sem);
}

static int i2c_dma_configure(const struct device *dev, uint32_t dev_config)
{
	const struct i2c_dma_config *config = dev->config;
	uint32_t speed = I2C_SPEED_GET(dev_config) == I2C_SPEED_FAST ? 400000 : 100000;
	uint32_t prescale = CONFIG_SYS_CLOCK_HW_CYCLES_PER_SEC / (5 * speed) - 1;

	if (!(dev_config & I2C_MODE_CONTROLLER)) {
		return -ENOTSUP;
	}
	sys_write8(0, config->controller + CONTROL);
	sys_write8(prescale & 0xff, config->controller + PRESCALE_LOW);
	sys_write8(prescale >> 8, config->controller + PRESCALE_HIGH);
	sys_write8(ENABLE, config->controller + CONTROL);
	return 0;
}

static int i2c_dma_init(const struct device *dev)
{
	const struct i2c_dma_config *config = dev->config;
	struct i2c_dma_data *data = dev->data;

	k_sem_init(&data->lock, 1, 1);
	k_sem_init(&data->device_sync_sem, 0, 1);
	config->irq_config();
	return i2c_dma_configure(dev, I2C_MODE_CONTROLLER | I2C_SPEED_SET(I2C_SPEED_STANDARD));
}

static DEVICE_API(i2c, i2c_dma_api) = {
	.configure = i2c_dma_configure,
	.transfer = i2c_dma_transfer,
#ifdef CONFIG_I2C_CALLBACK
	.transfer_cb = i2c_dma_transfer_cb,
#endif
#ifdef CONFIG_I2C_RTIO
	.iodev_submit = i2c_iodev_submit_fallback,
#endif
};

#define I2C_DMA(n)                                                                                          \
	static void i2c_dma_irq_##n(void)                                                                   \
	{                                                                                                   \
		IRQ_CONNECT(DT_INST_IRQN(n), 0, i2c_dma_isr, DEVICE_DT_INST_GET(n), 0);                     \
		irq_enable(DT_INST_IRQN(n));                                                                \
	}                                                                                                   \
	static const struct i2c_dma_config i2c_dma_config_##n = {                                           \
		.engine = DT_INST_REG_ADDR_BY_IDX(n, 0),                                                    \
		.controller = DT_INST_REG_ADDR_BY_IDX(n, 1),                                                \
		.irq_config = i2c_dma_irq_##n,                                                              \
	};                                                                                                  \
	static struct i2c_dma_data i2c_dma_data_##n;                                                        \
	I2C_DEVICE_DT_INST_DEFINE(n, i2c_dma_init, NULL, &i2c_dma_data_##n, &i2c_dma_config_##n, POST_KERNEL, \
				  CONFIG_I2C_INIT_PRIORITY, &i2c_dma_api);

DT_INST_FOREACH_STATUS_OKAY(I2C_DMA)
