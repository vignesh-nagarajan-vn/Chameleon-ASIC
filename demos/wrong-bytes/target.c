/* What is under Zephyr's I2C driver on the simulated microcontroller: two pins,
   the cycle counter, and the few C library calls that the drivers make. */
#include <stddef.h>
#include <zephyr/drivers/i2c.h>
#include "i2c_bitbang.h"
#include "app.h"

#define PINS (*(volatile uint32_t *)0x40000000)     /* write: pull low. read: level */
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

static int transfer(const struct device *dev, struct i2c_msg *msgs, uint8_t num, uint16_t address)
{
	return i2c_bitbang_transfer(dev->data, msgs, num, address);
}

static const struct i2c_driver_api api = {.transfer = transfer};
const struct device i2c0 = {.name = "i2c0", .api = &api, .data = &bitbang};

uint32_t k_cycle_get_32(void)
{
	uint32_t now;

	__asm__ volatile("csrr %0, mcycle" : "=r"(now));
	return now;
}

void shim_sleep(uint32_t us)
{
	uint32_t start = k_cycle_get_32(), cycles = us * 60 / 1000;

	while (k_cycle_get_32() - start < cycles) {
	}
}

void *memset(void *to, int c, size_t n)
{
	for (char *p = to; n--;) {
		*p++ = c;
	}
	return to;
}

void *memcpy(void *to, const void *from, size_t n)
{
	const char *q = from;

	for (char *p = to; n--;) {
		*p++ = *q++;
	}
	return to;
}

float floorf(float x)
{
	int32_t whole = (int32_t)x;

	if (x >= 2147483648.0f || x < -2147483648.0f) {
		return x;                       /* no fraction at this size */
	}
	return whole > x ? whole - 1 : whole;
}

void finished(void) { __asm__ volatile(""); }           /* for GDB */

int main(void)
{
	i2c_bitbang_init(&bitbang, &io, NULL);
	i2c_bitbang_configure(&bitbang, I2C_MODE_CONTROLLER | I2C_SPEED_SET(I2C_SPEED_FAST));
	app();
	finished();
	return 0;
}
