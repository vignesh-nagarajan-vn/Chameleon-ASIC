#include <zephyr/drivers/gpio.h>
#include "board.h"

int prepare(void) { return 0; }

int call(void) { return gpio_pin_configure(&driver, 0, GPIO_OUTPUT_LOW); }
