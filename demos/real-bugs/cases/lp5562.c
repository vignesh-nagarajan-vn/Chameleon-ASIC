#include <zephyr/drivers/led.h>
#include "board.h"

#define RED 2                   /* the driver's channels are B, G, R, W */

int prepare(void) { return led_on(&driver, RED); }

int call(void) { return led_off(&driver, RED); }
