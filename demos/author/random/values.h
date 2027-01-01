/* The values of a random program (randomc.py). On the microcontroller all of this is
   plain C: a `val` is an unsigned int, and the macros are gone after the preprocessor.

   On this computer a `val` also carries the line that made it. The C compiler itself
   fills that in (__LINE__), so neither the chip nor rewind.py has a part in the truth.

       MAKE(expression)     a value is worked out here
       PICK(table, row)     a value comes out of a table: the line of the table
       V(x)                 the number in x
   With LISTEN the bytes leave on SPI or UART (wires.c), where nothing comes back.
   Handing a value on, through variables, structures, queues and calls, keeps its line. */
#ifndef VALUES_H
#define VALUES_H

#ifdef HOST
#include <stdint.h>
#include <stdio.h>
typedef struct { unsigned int v; int line; } val;
#define V(x) ((x).v)
#define MAKE(e) ((val){(e), __LINE__})
#define PICK(table, row) ((val){table[row], line_of_##table})
#define TABLE(name) static const int line_of_##name = __LINE__;
#define NUMBER(n) {n, __LINE__}
extern unsigned char device[256];
static inline void sent(int reg, val x, int line)
{
	printf("%d %d %d %d\n", reg & 255, V(x) & 255, x.line, line);
	device[reg & 255] = V(x);
}
#define SEND(reg, x) sent(V(reg), x, __LINE__)
#define SEND_BLOCK(reg, n) do { for (int k_ = 0; k_ < (n); k_++) sent(V(reg) + k_, block[k_], __LINE__); } while (0)
#define PUT(k, x) block[k] = (x)
#ifndef LISTEN
#define RECEIVE(x, reg) (x) = ((val){device[V(reg) & 255], __LINE__})
#endif
extern val block[8];
static inline void finished(void) { }
#else
#ifndef LISTEN
#include <zephyr/kernel.h>
#include <zephyr/drivers/i2c.h>
#endif
typedef unsigned int val;
#define V(x) (x)
#define MAKE(e) (e)
#define PICK(table, row) (table[row])
#define TABLE(name)
#define NUMBER(n) n
extern unsigned char block[8], byte_;
#define PUT(k, x) block[k] = (x)
void finished(void);
#ifdef LISTEN                       /* SPI or UART, and nobody answers */
void wires_begin(void);
void wires_send(unsigned char at, unsigned char value);
void wires_block(unsigned char at, const unsigned char *data, int count);
#define SEND(reg, x) wires_send(reg, x)
#define SEND_BLOCK(reg, n) wires_block(reg, block, n)
#else
extern const struct device i2c0;
#define SEND(reg, x) i2c_reg_write_byte(&i2c0, 0x50, reg, x)
#define SEND_BLOCK(reg, n) i2c_burst_write(&i2c0, 0x50, reg, block, n)
#define RECEIVE(x, reg) do { i2c_reg_read_byte(&i2c0, 0x50, reg, &byte_); (x) = byte_; } while (0)
#endif
#endif
#ifdef LISTEN
#define RECEIVE(x, reg) (x) = MAKE(V(reg) * 37 + 11)
#endif

struct part { val level, mode, gain; };
extern val shadow[8], queue[16];
extern unsigned int head, tail;
extern struct part parts[2];
#endif
