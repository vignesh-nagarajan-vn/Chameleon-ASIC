/* Shim: a device, and the few devicetree macros that the drivers use. In a full
   build they come from the board's devicetree. Here cases/NAME.h gives the
   properties as P_name, and the I2C address as ADDRESS. */
#ifndef SHIM_DEVICE_H
#define SHIM_DEVICE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <zephyr/sys/util.h>

struct device {
	const char *name;
	const void *config, *api;
	void *data;
};

#define DEVICE_API(kind, name)     const struct kind##_driver_api name
#define DEVICE_API_GET(kind, dev)  ((const struct kind##_driver_api *)(dev)->api)
static inline bool device_is_ready(const struct device *dev) { return dev != 0; }

extern const struct device i2c0;
extern const struct device driver;                   /* the one under test */
extern int (*const driver_init)(const struct device *);

#define DEVICE_DT_DEFINE(node, init_, pm, data_, config_, level, prio, api_, ...)                \
	const struct device driver = {.name = CASE, .config = config_, .api = api_, .data = data_}; \
	int (*const driver_init)(const struct device *) = init_
#define DEVICE_DT_INST_DEFINE(inst, ...) DEVICE_DT_DEFINE(inst, __VA_ARGS__)

#define DT_DRV_INST(inst)                  inst
#define DT_INST_FOREACH_STATUS_OKAY(fn)    fn(0)
#define DT_FOREACH_STATUS_OKAY_NODE(fn)
#define DT_BUS(node)                       i2c0
#define DEVICE_DT_GET(node)                (&node)
#define DT_ON_BUS(node, bus)               0
#define DT_REG_ADDR(node)                  ADDRESS
#define DT_INST_PROP(inst, prop)           P_##prop
#define DT_INST_ENUM_IDX(inst, prop)       P_##prop
/* dht20.c has a block for each of three names of the device */
#define DT_HAS_COMPAT_STATUS_OKAY(compat)  UTIL_CAT(HAS_, compat)

#endif
