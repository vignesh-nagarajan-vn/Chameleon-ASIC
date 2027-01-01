#include <pcf8563.h>
#include "board.h"

static i2c_dev_t rtc;

int prepare(void) { return pcf8563_init_desc(&rtc, 0, 21, 22); }

int call(void)          /* Tuesday, 13 July 2021, 07:30:15 */
{
	struct tm time = {.tm_sec = 15, .tm_min = 30, .tm_hour = 7, .tm_wday = 2, .tm_mday = 13, .tm_mon = 6,
			  .tm_year = 121};

	return pcf8563_set_time(&rtc, &time);
}
