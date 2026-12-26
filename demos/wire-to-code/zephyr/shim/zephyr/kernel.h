/* Shim for demos/wire-to-code: the cycle counter and a sleep. There is no
   scheduler, so a sleep is a loop. */
#ifndef SHIM_KERNEL_H
#define SHIM_KERNEL_H

#include <stdint.h>
#include <zephyr/sys/util.h>
#include <zephyr/sys/time_units.h>      /* k_us_to_cyc_ceil32 and the clock rate */

#define NSEC_PER_SEC 1000000000u

static inline uint32_t k_cycle_get_32(void)
{
	uint32_t now;

	__asm__ volatile("csrr %0, mcycle" : "=r"(now));
	return now;
}

static inline void k_msleep(int32_t ms)
{
	uint32_t start = k_cycle_get_32();

	while (k_cycle_get_32() - start < k_ms_to_cyc_ceil32(ms)) {
	}
}

#endif
