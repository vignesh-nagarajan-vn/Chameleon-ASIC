#include <stdint.h>
#define US_PER_MS 1000u
void shim_sleep(uint32_t us);           /* 1,000 times shorter, as in ../wrong-bytes */
static inline void xtimer_usleep(uint32_t us) { shim_sleep(us); }
