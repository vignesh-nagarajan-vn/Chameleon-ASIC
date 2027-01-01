/* The other half of a random program on this computer: the device, with the registers
   that build.sh gives the simulated one. */
#include "values.h"

val block[8];
unsigned char device[256] = {
#define A(n) (unsigned char)((n) * 37 + 11),
#define B(n) A(n) A(n + 1) A(n + 2) A(n + 3)
#define C(n) B(n) B(n + 4) B(n + 8) B(n + 12)
#define D(n) C(n) C(n + 16) C(n + 32) C(n + 48)
	D(0) D(64) D(128) D(192)
};
