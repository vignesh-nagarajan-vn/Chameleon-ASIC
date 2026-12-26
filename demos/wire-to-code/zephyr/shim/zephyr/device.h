/* Shim for demos/wire-to-code: just the device that <zephyr/drivers/i2c.h> needs. */
#ifndef SHIM_DEVICE_H
#define SHIM_DEVICE_H

#include <stdbool.h>

struct device {
	const char *name;
	const void *config, *api;
	void *data;
};

#define DEVICE_API_GET(kind, dev) ((const struct kind##_driver_api *) (dev)->api)
static inline bool device_is_ready(const struct device *dev) { return dev != 0; }

#endif
