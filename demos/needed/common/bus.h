/* The I2C bus. All devices here have registers of one byte, and count up. */
#ifndef BUS_H
#define BUS_H

#include <stdint.h>

/* One message. Other threads can use the bus before and after it. */
int bus_write(uint8_t device, uint8_t reg, const uint8_t *data, int n);
int bus_read(uint8_t device, uint8_t reg, uint8_t *data, int n);

int bus_put(uint8_t device, uint8_t reg, uint8_t value);
int bus_get(uint8_t device, uint8_t reg);       /* the value, or less than 0 */

/* Keep the bus for several messages. They may be nested. */
void bus_take(void);
void bus_give(void);

#endif
