/* Another alarm at night than during the day. */
#include <stdbool.h>
#include "station.h"

static int night = -1;

void profile_hour(uint8_t hour)
{
	bool now = hour >= options.night_from || hour < options.day_from;

	if (now != night) {                     /* so that the radio can change it in between */
		night = now;
		station.alarm = now ? options.night_alarm : options.day_alarm;
	}
}
