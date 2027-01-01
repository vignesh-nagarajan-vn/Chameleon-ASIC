/* The sensor (LM75 at 0x48) compares by itself, and switches its lamp. It forgets
   the limit when somebody pulls its plug, so it gets it again and again. */
#include "bus.h"
#include "station.h"

#define SENSOR 0x48
#define LIMIT  0x03
#define BACK   0x02             /* where the lamp goes off again */

void guard(void)
{
	bus_put(SENSOR, LIMIT, station.alarm);
	bus_put(SENSOR, BACK, station.alarm - 5);
}
