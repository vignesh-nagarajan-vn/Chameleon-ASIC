/* Shim: pmsa003i.c has two optional pins. This board does not connect them. */
#ifndef SHIM_GPIO_H
#define SHIM_GPIO_H
#include <zephyr/device.h>
struct gpio_dt_spec { const struct device *port; };
#define GPIO_DT_SPEC_INST_GET_OR(inst, prop, other)  other
#define GPIO_OUTPUT_ACTIVE 0
static inline bool gpio_is_ready_dt(const struct gpio_dt_spec *s) { return s->port != 0; }
static inline int gpio_pin_configure_dt(const struct gpio_dt_spec *s, int f) { return -1; }
static inline int gpio_pin_set_dt(const struct gpio_dt_spec *s, int v) { return -1; }
#endif
