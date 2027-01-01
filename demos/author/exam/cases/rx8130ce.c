#include <zephyr/drivers/rtc.h>
#include "board.h"

int prepare(void) { return 0; }

int call(void)          /* on the 13th at 07:30 */
{
	const struct rtc_time time = {.tm_min = 30, .tm_hour = 7, .tm_mday = 13};

	return rtc_alarm_set_time(&driver, 0, RTC_ALARM_TIME_MASK_MINUTE | RTC_ALARM_TIME_MASK_HOUR
				  | RTC_ALARM_TIME_MASK_MONTHDAY, &time);
}
