#include "host.h"

struct where calls_to[64];
int deep;
const struct device i2c0;

static uint8_t memory[256], pointer[2];                         /* 24C02 */
static uint8_t registers[4][2] = {{21, 0}, {0, 0}, {75, 0}, {80, 0}};   /* LM75 */

static void say(struct where at, char kind, unsigned address, unsigned value)
{
	printf("%c %06x %u %u", kind, address, value, calls);
	for (int k = 0; k < deep; k++) {
		printf(" %s:%s:%d", calls_to[k].function, calls_to[k].file, calls_to[k].line);
	}
	printf(" %s:%s:%d\n", at.function, at.file, at.line);
}

int i2c_transfer(struct where at, const struct device *bus, struct i2c_msg *m, int count, uint16_t device)
{
	int eeprom = device == 0x50, first = 1;         /* first: the next byte sets the pointer */
	uint8_t *p = &pointer[eeprom];

	for (; count--; m++) {
		for (uint32_t k = 0; k < m->len; k++) {
			if (!(m->flags & I2C_MSG_READ) && first) {
				first = 0;
				*p = m->buf[k];
			} else if (eeprom) {
				if (m->flags & I2C_MSG_READ) {          /* counts through the whole memory */
					m->buf[k] = memory[*p];
					say(at, 'r', 0x500000 | *p, m->buf[k]);
					(*p)++;
				} else {                                /* counts inside its page */
					memory[*p] = m->buf[k];
					say(at, 'w', 0x500000 | *p, m->buf[k]);
					*p = (*p & ~7) | ((*p + 1) & 7);
				}
			} else {
				if (m->flags & I2C_MSG_READ) {
					m->buf[k] = registers[*p][k];
				} else {
					registers[*p][k] = m->buf[k];
				}
				say(at, m->flags & I2C_MSG_READ ? 'r' : 'w', 0x480000 | *p << 8 | k, m->buf[k]);
			}
		}
	}
	return 0;
}

void finished(struct where at) { exit(0); }

__attribute__((constructor)) static void erase(void)
{
	for (int k = 0; k < 256; k++) {
		memory[k] = 0xff;
	}
}
