/* A sender for a protocol that nobody has heard of, with the pin moved by hand. The data sheet is
   in sheet.h, which exam.py writes: the head, the line code, the fields, the checks and so on.
   The program above it (../random/randomc.py) calls wires_send and wires_block. */
#include "values.h"
#include "sheet.h"

#define PIN (*(volatile unsigned int *) 0x40000000)     /* write: 1 pulls low */

static unsigned char chips[4000];
static unsigned int count, state, last, run;
static unsigned char clear[1024];                       /* the bits that the checks cover */
static unsigned int bits, unit_at[80], unit_value[80], units;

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

static unsigned int symbol, have;

static void code(unsigned int bit)                      /* collects a symbol, then writes its chips */
{
	symbol = symbol << 1 | bit;
	if (++have < CODE_BITS) {
		return;
	}
	const struct word *w = &table[state][symbol];
	for (int k = 0; k < w->length; k++) {
		chips[count++] = w->chips[k];
	}
	state = w->next;
	symbol = have = 0;
}

static void stuffed(unsigned int bit)
{
	code(bit);
	if (!STUFF_N) {
		return;
	}
	run = bit == last ? run + 1 : 1;
	last = bit;
	if (run == STUFF_N && (STUFF_KIND == 2 || STUFF_KIND == bit)) {
		last = !bit;
		run = 1;
		code(last);
	}
}

static unsigned int noise;

/* One unit of up to 16 bits. whole: the field it belongs to */
static void unit(unsigned int value, int width, int lsb, int from, int size, int white)
{
	unsigned int ones = 0;

	for (int k = 0; k < WRAP_BEFORE_N; k++) {
		stuffed(wrap_before[k]);
	}
	for (int k = from; k < from + size; k++) {
		unsigned int bit = value >> (lsb ? k : width - 1 - k) & 1;

		clear[bits++] = bit;
		if (white) {
			unsigned int top = noise >> (WHITEN_BITS - 1) & 1;

			noise = (noise << 1 ^ (top ? WHITEN_POLY : 0)) & WHITEN_MASK;
			bit ^= top;
		}
		ones += bit;
		stuffed(bit);
	}
	if (PARITY) {
		stuffed((ones + (PARITY == 1)) & 1);
	}
	for (int k = 0; k < WRAP_AFTER_N; k++) {
		stuffed(wrap_after[k]);
	}
}

static void field(unsigned int value, int width, int lsb, int white)
{
	int from = 0, rest = width;

	unit_at[units] = bits;
	unit_value[units++] = value;
	while (rest > 16) {                             /* long checks go out in parts */
		unit(value, width, lsb, from, 16 - 16 % CODE_BITS, white);
		from += 16 - 16 % CODE_BITS;
		rest -= 16 - 16 % CODE_BITS;
	}
	unit(value, width, lsb, from, rest, white);
}

static unsigned int check(const struct field *f)
{
	unsigned int from = first_unit[f->start], top = 1u << (f->bits - 1), mask = top | (top - 1), r = f->init;

	if (f->type == CRC) {
		for (unsigned int k = unit_at[from]; k < bits; k++) {
			unsigned int bit = !!(r & top) != clear[k];

			r = (r << 1 ^ (bit ? f->poly : 0)) & mask;
		}
	} else {
		for (unsigned int k = from; k < units; k++) {
			r = f->type == SUM ? r + unit_value[k] : r ^ unit_value[k];
		}
	}
	return (r & mask) ^ f->xorout;
}

static void frame(const unsigned char *data, int length)
{
	count = bits = units = symbol = have = 0;
	state = START_STATE;
	last = HEAD_BIT;
	run = 1;
	noise = WHITEN_SEED;
	for (int k = 0; k < HEAD_N; k++) {
		chips[count++] = head_chips[k];
	}
	for (int k = 0; k < FIELDS; k++) {
		const struct field *f = &fields[k];

		first_unit[k] = units;
		if (f->type == PAYLOAD) {
			for (int n = 0; n < length; n++) {
				field(data[n], f->bits, f->lsb, WHITEN_BITS);
			}
		} else {
			field(f->type == CONST ? f->init : f->type == USER ? 0 : f->type == LENGTH ? length + f->init : check(f),
			      f->bits, f->lsb, 0);
		}
	}
	PIN = !IDLE;
	unsigned int t = clock() + CHIP;
	for (unsigned int k = 0; k < count; k++) {
		until(t);
		PIN = !chips[k];
		t += CHIP;
	}
	until(t);
	PIN = !IDLE;
	until(t + 2 * REST + 150000);                   /* the rest that the protocol asks for, and time to empty the chip's memory */
}

void wires_begin(void)
{
	PIN = !IDLE;
	until(clock() + 60000);
}

void wires_send(unsigned char at, unsigned char value)
{
	unsigned char data[32] = {0};

	data[0] = at;
	data[AT] = value;
	frame(data, LENGTH_HERE);
}

void wires_block(unsigned char at, const unsigned char *data, int n)
{
	for (int k = 0; k < n; k++) {
		wires_send(at + k, data[k]);
	}
}

int __real_main(void);
int __wrap_main(void)
{
	wires_begin();
	return __real_main();
}
