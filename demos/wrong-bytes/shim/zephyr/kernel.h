/* Shim: a cycle counter and sleeps. There is no scheduler, so a sleep is a loop.
   Sleeps are 1000 times shorter than the driver asks for, to save simulation
   time. The simulated devices need no longer than that. Delays inside
   i2c_bitbang.c are not changed. */
#ifndef SHIM_KERNEL_H
#define SHIM_KERNEL_H

#include <stdint.h>
#include <zephyr/sys/util.h>
#include <zephyr/sys/time_units.h>

#define NSEC_PER_SEC 1000000000u

uint32_t k_cycle_get_32(void);
void shim_sleep(uint32_t us);

typedef uint32_t k_timeout_t;                           /* microseconds */
#define K_USEC(us)     ((k_timeout_t)(us))
#define K_MSEC(ms)     ((k_timeout_t)(ms) * 1000u)
#define K_NO_WAIT      0u
#define k_sleep(t)     shim_sleep(t)
#define k_msleep(ms)   shim_sleep((ms) * 1000u)
#define k_usleep(us)   shim_sleep(us)

#endif
