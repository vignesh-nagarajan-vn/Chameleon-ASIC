/* What is under the programs of this folder on the simulated microcontroller: two pins,
   the cycle counter, and main(). The bytes are made by Zephyr's bit-banged I2C. */
#include <stddef.h>
#include <zephyr/device.h>
#include <zephyr/drivers/i2c.h>
#include "i2c_bitbang.h"

#define PINS (*(volatile uint32_t *)0x40000000)     /* write: pull low. read: level */
#define SCL  1u
#define SDA  2u

int app(void);

const char *volatile last_error;        /* the shim of Zephyr's log puts it here */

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

int wire_transfer(struct i2c_msg *msgs, uint8_t num, uint16_t address)
{
	return i2c_bitbang_transfer(&bitbang, msgs, num, address);
}

int wire(uint8_t device, uint8_t *out, int n, uint8_t *in, int m)
{
	struct i2c_msg msgs[2] = {
		{.buf = out, .len = n, .flags = I2C_MSG_WRITE | (m ? 0 : I2C_MSG_STOP)},
		{.buf = in, .len = m, .flags = I2C_MSG_RESTART | I2C_MSG_READ | I2C_MSG_STOP},
	};

	return wire_transfer(msgs, m ? 2 : 1, device);
}

uint32_t k_cycle_get_32(void)
{
	uint32_t now;

	__asm__ volatile("csrr %0, mcycle" : "=r"(now));
	return now;
}

void busy_wait_us(uint32_t us)
{
	uint32_t from = k_cycle_get_32();

	while (k_cycle_get_32() - from < us * 60) {
	}
}

void shim_sleep(uint32_t ns) { busy_wait_us(ns / 1000); }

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

void finished(void) { __asm__ volatile(""); }           /* for GDB */

volatile int ended = -1;

int main(void)
{
	i2c_bitbang_init(&bitbang, &io, NULL);
	i2c_bitbang_configure(&bitbang, I2C_MODE_CONTROLLER | I2C_SPEED_SET(I2C_SPEED_FAST));
	ended = app();
	finished();
	return 0;
}
