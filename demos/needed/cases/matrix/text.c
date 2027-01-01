/* The running text: one column more each time. */
#include "kernel.h"
#include "matrix.h"
#include "plan.h"

static const uint8_t columns[] = {0x7E, 0x09, 0x09, 0x7E, 0x00, 0x7F, 0x40, 0x40, 0x00};

void text(void)
{
	uint8_t at = 0, lamps[4];

	thread_sleep(plan.text.first);
	for (;;) {
		for (int i = 0; i < 4; i++) {
			lamps[i] = columns[(at + i) % sizeof(columns)];
		}
		at++;
		matrix_bank(TEXT_BANK);
		matrix_row(0, lamps, 4);
		thread_sleep(plan.text.every);
	}
}
