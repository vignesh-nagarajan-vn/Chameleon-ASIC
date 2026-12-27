/* What every small program of this demo has in common: start the driver, do what
   its case file says, and stop. ../wrong-bytes/target.c is below: pins, clock, main. */
#include <zephyr/device.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/kernel.h>
#include "board.h"

const char *volatile last_error;
volatile int started = -1, prepared = -1, returned = -1;

__attribute__((weak)) int later(void) { return 0; }

int app(void)
{
	started = driver_init(&driver);
	if (started == 0) {
		prepared = prepare();
	}
	if (prepared == 0) {
		returned = call();
	}
	if (returned == 0) {
		returned = later();
	}
	return 0;
}

/* A second pin controller, for drivers that want an interrupt pin. Its pins are
   not connected, so nothing ever interrupts. */
static int configure(const struct device *dev, gpio_pin_t pin, gpio_flags_t flags) { return 0; }
static int interrupt(const struct device *dev, gpio_pin_t pin, enum gpio_int_mode mode, enum gpio_int_trig trig)
{
	return 0;
}
static int callback(const struct device *dev, struct gpio_callback *cb, bool set) { return 0; }
static int get(const struct device *dev, gpio_port_value_t *value) { *value = 0; return 0; }
static int put(const struct device *dev, gpio_port_pins_t pins) { return 0; }

static DEVICE_API(gpio, gpio0_api) = {
	.pin_configure = configure, .pin_interrupt_configure = interrupt, .manage_callback = callback,
	.port_get_raw = get, .port_set_bits_raw = put, .port_clear_bits_raw = put,
};
static const struct gpio_driver_config gpio0_config = {.port_pin_mask = 0xFFFFFFFF};
static struct gpio_driver_data gpio0_data;
const struct device gpio0 = {.name = "gpio0", .config = &gpio0_config, .api = &gpio0_api, .data = &gpio0_data};
