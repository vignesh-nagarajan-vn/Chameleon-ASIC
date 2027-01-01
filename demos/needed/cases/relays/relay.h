/* Eight relays on a port expander (PCA9554 at 0x20). */
#ifndef RELAY_H
#define RELAY_H

#include <stdbool.h>
#include <stdint.h>

#define HEATER (1 << 0)
#define FAN    (1 << 1)         /* the slow one, inside */
#define PUMP   (1 << 2)
#define LAMP   (1 << 3)
#define HORN   (1 << 4)
#define VENT   (1 << 5)         /* the strong one, to the outside */

int relay_start(void);
uint8_t relay_all(void);        /* how they are now */
void relay_write(uint8_t all);
void relay_set(uint8_t which, bool on);

#endif
