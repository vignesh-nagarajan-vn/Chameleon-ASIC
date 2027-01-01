#include <zephyr/drivers/gpio.h>
#include <zephyr/drivers/i2c.h>
#include <zephyr/drivers/mfd/adp5585.h>
#include "board.h"

/* The device above the pins: it has the bus and a lock, as its own driver leaves them */
static const struct mfd_adp5585_config parent_config = {.i2c_bus = {.bus = &i2c0, .addr = ADDRESS}};
static struct mfd_adp5585_data parent_data = {.lock = {.count = 1, .limit = 1}};
const struct device parent = {.name = "adp5585", .config = &parent_config, .data = &parent_data};

int prepare(void) { return 0; }

int call(void) { return gpio_pin_configure(&driver, 3, GPIO_OUTPUT_HIGH); }
