/* What the application leaves for the bench. All members are 32 bits wide, and
   runs.py knows the order. */
#include <stdint.h>

#define ROUNDS 3
#define VALUES 13

struct result {
	int32_t done, stage;            /* stage: 1 after the start, +1 with each round */
	int32_t started;                /* what the driver's init returned */
	uint32_t errors[ROUNDS], warnings[ROUNDS];      /* in the log so far */
	struct {
		int32_t fetch;
		int32_t rc[VALUES];
		int32_t value[VALUES][2];
	} rounds[ROUNDS];
};

extern volatile struct result result;
int app(void);
