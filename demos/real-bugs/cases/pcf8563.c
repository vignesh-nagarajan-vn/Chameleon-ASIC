#include <zephyr/drivers/rtc.h>
#include "board.h"

int prepare(void) { return 0; }

int call(void)
{
	/* 27 December 2026, a Sunday. tm_year counts from 1900, as in C. This old
	   driver also sent the month one too low, which was fixed later: 0f4cc3fb13 */
	static const struct rtc_time now = {
		.tm_year = 126, .tm_mon = 11, .tm_mday = 27, .tm_wday = 0, .tm_hour = 12, .tm_min = 34, .tm_sec = 56,
	};

	return rtc_set_time(&driver, &now);
}

int later(void)
{
	struct rtc_time time;

	return rtc_get_time(&driver, &time);
}
