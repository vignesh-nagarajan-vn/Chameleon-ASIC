/* A small program with its own I2C, as many small projects have one. FAULT plants one fault in it.
   These are mine, not bugs of anybody else: no public fix for them turned up (rules.md).

       0  none                         1  no STOP after the last message
       2  SDA goes up before SCL is down, once in each byte with a 0 before a 1
       3  the clock is low for half the time that Fast-mode wants
       4  SDA changes at the same time as the clock goes up */
#include <stdint.h>

#define PINS (*(volatile uint32_t *)0x40000000)         /* write: pull low. read: level */
#define SCL  1u
#define SDA  2u

static uint32_t pulled;

static void wait(uint32_t clocks)
{
	uint32_t start, now;

	__asm__ volatile("csrr %0, mcycle" : "=r"(start));
	do {
		__asm__ volatile("csrr %0, mcycle" : "=r"(now));
	} while (now - start < clocks);
}

static void pull(uint32_t pin, int low)
{
	pulled = low ? pulled | pin : pulled & ~pin;
	PINS = pulled;
}

static void clock_up(void)
{
	pull(SCL, 0);
	while (!(PINS & SCL)) {
	}
	wait(60);
}

static void start(void)
{
	pull(SDA, 1);
	wait(60);
	pull(SCL, 1);
}

static void stop(void)
{
	pull(SDA, 1);
	wait(90);
	clock_up();
	pull(SDA, 0);
	wait(120);
}

static void bit(int one)
{
#if FAULT == 4
	wait(90);
	pulled = one ? 0 : SDA;
	PINS = pulled;
#else
	pull(SDA, !one);
	wait(FAULT == 3 ? 15 : 90);
#endif
	clock_up();
}

static int write_byte(int value)
{
	int answer;

	for (int i = 7; i >= 0; i--) {
		bit(value >> i & 1);
#if FAULT == 2
		if (i && !(value >> i & 1) && value >> (i - 1) & 1) {
			pull(SDA, 0);
		}
#endif
		pull(SCL, 1);
	}
	bit(1);
	answer = !(PINS & SDA);
	pull(SCL, 1);
	return answer;
}

static int set_register(int reg, int value, int last)
{
	int answer;

	start();
	answer = write_byte(0x29 << 1) && write_byte(reg) && write_byte(value);
	if (!(FAULT == 1 && last)) {
		stop();
	}
	return answer;
}

void finished(void) { __asm__ volatile(""); }

int main(void)
{
	wait(600);
	set_register(0x81, 0xF6, 0);
	set_register(0x80, 0x03, 0);
	set_register(0x8F, 0x01, 1);
	finished();
	return 0;
}
