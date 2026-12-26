/* The part under Zephyr's driver: two pins of this microcontroller, and the
   device that joins them to the I2C calls. In a full Zephyr build this comes from
   the board, the GPIO driver and drivers/i2c/i2c_gpio.c. */
#include <zephyr/drivers/i2c.h>
#include "i2c_bitbang.h"

#define PINS (*(volatile uint32_t *) 0x40000000)    /* write: pull low. read: level */
#define SCL  1u
#define SDA  2u

static uint32_t pulled;

static void set(uint32_t pin, int state)
{
	pulled = state ? pulled & ~pin : pulled | pin;
	PINS = pulled;
}

static void set_scl(void *context, int state) { set(SCL, state); }
static void set_sda(void *context, int state) { set(SDA, state); }
static int get_scl(void *context) { return (PINS & SCL) != 0; }
static int get_sda(void *context) { return (PINS & SDA) != 0; }

static const struct i2c_bitbang_io io = {
	.set_scl = set_scl, .get_scl = get_scl, .set_sda = set_sda, .get_sda = get_sda,
};
static struct i2c_bitbang bitbang;

static int transfer(const struct device *dev, struct i2c_msg *msgs, uint8_t num_msgs, uint16_t addr)
{
	return i2c_bitbang_transfer(dev->data, msgs, num_msgs, addr);
}

static const struct i2c_driver_api api = { .transfer = transfer };
const struct device i2c0 = { .name = "i2c0", .api = &api, .data = &bitbang };

/* Zephyr starts its drivers before main. The linker sends the call of main here
   (--wrap=main). */
int __real_main(void);
int __wrap_main(void)
{
	i2c_bitbang_init(&bitbang, &io, NULL);
	return __real_main();
}
