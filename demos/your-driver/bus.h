/* What your file needs to talk to its device. Include this, and write a function `void app(void)`.
 *
 *     i2c_put(0x48, 0x01, data, 2);        writes 2 bytes from register 0x01 on
 *     i2c_get(0x48, 0x00, data, 2);        reads 2 bytes
 *     wait_us(1000);
 *
 * Both give 0, or a negative number if the device does not answer. A driver for Zephyr can call
 * Zephyr's own functions instead, such as i2c_burst_read(&i2c0, 0x48, 0x00, data, 2). */
#ifndef YOUR_BUS_H
#define YOUR_BUS_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <zephyr/kernel.h>
#include <zephyr/drivers/i2c.h>

extern const struct device i2c0;
void app(void);

static inline int i2c_put(uint8_t device, uint8_t reg, const void *data, unsigned int n)
{
	return i2c_burst_write(&i2c0, device, reg, data, n);
}

static inline int i2c_get(uint8_t device, uint8_t reg, void *data, unsigned int n)
{
	return i2c_burst_read(&i2c0, device, reg, data, n);
}

static inline void wait_us(unsigned int us)
{
	unsigned int start, now;

	__asm__ volatile("csrr %0, mcycle" : "=r"(start));
	do {
		__asm__ volatile("csrr %0, mcycle" : "=r"(now));
	} while (now - start < us * 60);
}
#endif
