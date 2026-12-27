#include <zephyr/drivers/rtc.h>
#include "board.h"

int prepare(void) { return 0; }

int call(void)
{
	return rtc_set_calibration(&driver, -43400);
}
