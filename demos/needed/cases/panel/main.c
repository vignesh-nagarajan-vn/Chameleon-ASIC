/* Starts the parts of the panel, and then serves it. */
#include "kernel.h"
#include "panel.h"

typedef int (*part)(void);

/* From what is only a guess to what the user has chosen: the later one counts. */
static part parts[] = {display_start, power_start, light_start, resume_start, settings_start};
#define PARTS (sizeof(parts) / sizeof(parts[0]))

/* Parts that are not ready have another turn, so that one of them does not hold up the rest. */
static int start_parts(void)
{
	unsigned int left = PARTS, tries = 0;
	part now;
	int err;

	while (left) {
		now = parts[0];
		for (unsigned int i = 1; i < left; i++) {
			parts[i - 1] = parts[i];
		}
		err = now();
		if (err == LATER) {
			if (++tries > 50) {
				return err;
			}
			parts[left - 1] = now;
			thread_sleep(2);
			continue;
		}
		left--;                         /* a part that fails is left out */
	}
	return 0;
}

int app(void)
{
	int err = start_parts();

	if (err) {
		return err;
	}
	for (int round = 0; round < 8; round++) {
		show();
		buttons();
		thread_sleep(10);
	}
	return 0;
}
