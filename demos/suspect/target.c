/* ../wrong-bytes/target.c with other sleeps, for the programs of bus.toml and planted.c:
   below a millisecond they are as long as the program asks for, from there on 10 times
   shorter. The devices of busy.h are faster by the same factor. */
#define shim_sleep shim_sleep_short
#include "../wrong-bytes/target.c"
#undef shim_sleep

void shim_sleep(uint32_t us)
{
	uint32_t start = k_cycle_get_32(), cycles = us < 1000 ? us * 60 : us * 6;

	while (k_cycle_get_32() - start < cycles) {
	}
}
