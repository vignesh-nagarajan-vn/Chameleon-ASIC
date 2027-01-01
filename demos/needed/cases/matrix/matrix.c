#include "bus.h"
#include "matrix.h"

#define CHOOSE   0xFD
#define SHUTDOWN 0x0A           /* function bank. 1: the panel is on */

int matrix_start(void)
{
	matrix_bank(FUNCTION_BANK);
	return bus_put(MATRIX, SHUTDOWN, 1);
}

void matrix_bank(enum bank bank)
{
	bus_put(MATRIX, CHOOSE, bank);
}

void matrix_put(uint8_t reg, uint8_t value)
{
	bus_put(MATRIX, reg, value);
}

void matrix_row(uint8_t row, const uint8_t *lamps, int n)
{
	bus_write(MATRIX, DUTY + 16 * row, lamps, n);
}
