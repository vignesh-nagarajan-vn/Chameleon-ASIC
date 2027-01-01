#include <zephyr/drivers/rtc.h>
#include "board.h"

int prepare(void) { return 0; }

int call(void)          /* at 7, and no minute given */
{
	const struct rtc_time time = {.tm_hour = 7};

	return rtc_alarm_set_time(&driver, 0, RTC_ALARM_TIME_MASK_HOUR, &time);
}
