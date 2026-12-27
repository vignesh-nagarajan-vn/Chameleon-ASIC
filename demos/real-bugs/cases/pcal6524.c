#include <zephyr/drivers/gpio.h>
#include "board.h"

int prepare(void) { return gpio_pin_configure(&driver, 16, GPIO_INPUT); }

int call(void) { return gpio_pin_interrupt_configure(&driver, 16, GPIO_INT_EDGE_RISING); }
