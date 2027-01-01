#include <zephyr/drivers/led.h>
#include "board.h"

int prepare(void) { return 0; }

int call(void) { return led_set_brightness(&driver, 0, 50); }
