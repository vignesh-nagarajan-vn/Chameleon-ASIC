/* A panel of lamps behind one controller (IS31FL3731 at 0x74). It has several banks
   of registers. Register 0xFD chooses the bank that the messages after it mean. */
#ifndef MATRIX_H
#define MATRIX_H

#include <stdint.h>

#define MATRIX 0x74

enum bank {
	TEXT_BANK = 0,          /* the running text */
	METER_BANK = 1,         /* the bar of the level meter */
	KEYS_BANK = 2,          /* the lamps in the keys */
	STATUS_BANK = 3,        /* the temperature, in dots */
	FUNCTION_BANK = 0x0B,   /* brightness, and which picture is shown */
};

#define DUTY 0x24               /* in the first four banks: one register for each lamp */

int matrix_start(void);
void matrix_bank(enum bank bank);
void matrix_put(uint8_t reg, uint8_t value);
void matrix_row(uint8_t row, const uint8_t *lamps, int n);

#endif
