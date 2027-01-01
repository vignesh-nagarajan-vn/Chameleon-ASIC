/* SPI and UART by hand, for the programs of random/ on a bus that the chip only listens to.
   Two pins that can pull low and do nothing else. Each value goes out as two bytes: the
   register, then the value. */
#include "values.h"

#define PINS (*(volatile unsigned int *) 0x40000000)    /* write: 1 pulls low */

static unsigned int clock(void)
{
	unsigned int t;

	__asm__ volatile("csrr %0, mcycle" : "=r"(t));
	return t;
}

static void until(unsigned int t)
{
	while ((int)(clock() - t) < 0) {
	}
}

#ifdef SPI
static void byte(unsigned char b)           /* mode 0, highest bit first: pin 0 clock, pin 1 data */
{
	for (int k = 0; k < 8; k++) {
		unsigned int low = b & 0x80 ? 0 : 2;

		PINS = low | 1;
		until(clock() + HALF);
		PINS = low;
		until(clock() + HALF);
		b <<= 1;
	}
	PINS = 3;
}
#else
static void byte(unsigned char b)           /* 8N1 on pin 0 */
{
	unsigned int t = clock(), frame = (b | 0x100) << 1;

	for (int k = 0; k < 10; k++) {
		PINS = !(frame & 1);
		frame >>= 1;
		until(t += BIT);
	}
}
#endif

void wires_begin(void)
{
#ifdef SPI
	PINS = 3;
#endif
	until(clock() + 60000);             /* 1 ms, so that the chip can start to listen */
}

void wires_send(unsigned char at, unsigned char value)
{
	byte(at);
	byte(value);
	until(clock() + 1200);
}

void wires_block(unsigned char at, const unsigned char *data, int count)
{
	for (int k = 0; k < count; k++) {
		wires_send(at + k, data[k]);
	}
}

/* The linker sends the call of main here (--wrap=main) */
int __real_main(void);
int __wrap_main(void)
{
	wires_begin();
	return __real_main();
}
