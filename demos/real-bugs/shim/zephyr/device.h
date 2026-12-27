/* Shim: a device, and the devicetree macros that the drivers use. In a full
   build they come from the board's devicetree. Here cases/NAME.h gives them:

       ADDRESS                 the I2C address
       HAS_vendor_part 1       which of the names of the driver this device has
       P_name value            a property; T_name for its upper-case token
       H_name 1                an optional property, or an optional pin, is there */
#ifndef SHIM_DEVICE_H
#define SHIM_DEVICE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <errno.h>
#include <zephyr/sys/util.h>

struct device {
	const char *name;
	const void *config, *api;
	void *data;
};

typedef int16_t device_handle_t;

#define DEVICE_API(kind, name)     const struct kind##_driver_api name
#define DEVICE_API_GET(kind, dev)  ((const struct kind##_driver_api *)(dev)->api)
#define DEVICE_API_IS(kind, dev)   true
static inline bool device_is_ready(const struct device *dev) { return dev != 0; }

extern const struct device i2c0, gpio0;
extern const struct device driver;                   /* the one under test */
extern int (*const driver_init)(const struct device *);

#define DEVICE_DT_DEFINE(node, init_, pm, data_, config_, level, prio, api_, ...)                \
	const struct device driver = {.name = CASE, .config = config_, .api = api_, .data = data_}; \
	int (*const driver_init)(const struct device *) = init_
#define DEVICE_DT_INST_DEFINE(inst, ...) DEVICE_DT_DEFINE(inst, __VA_ARGS__)

#define DT_DRV_INST(inst)                  inst
#define DT_INST(inst, compat)              inst
#define DT_HAS_COMPAT_STATUS_OKAY(compat)  UTIL_CAT(HAS_, compat)
#define DT_NUM_INST_STATUS_OKAY(compat)    1
#define DT_FOREACH_STATUS_OKAY_NODE(fn)
#define DT_INST_FOREACH_STATUS_OKAY(fn)    fn(0)
#define DT_INST_FOREACH_STATUS_OKAY_VARGS(fn, ...) \
	COND_CODE_1(UTIL_CAT(HAS_, DT_DRV_COMPAT), (fn(0, __VA_ARGS__)), ())
#define DT_COMPAT_FOREACH_STATUS_OKAY_VARGS(compat, fn, ...) \
	COND_CODE_1(UTIL_CAT(HAS_, compat), (fn(0, compat, __VA_ARGS__)), ())

/* The device is on I2C */
#define DT_BUS(node)                       i2c0
#define DEVICE_DT_GET(node)                (&node)
#define SHIM_ON_i2c                        1
#define SHIM_ON_i3c                        0
#define SHIM_ON_spi                        0
#define DT_ON_BUS(node, bus)               SHIM_ON_##bus
#define DT_INST_ON_BUS(inst, bus)          SHIM_ON_##bus
#define DT_ANY_INST_ON_BUS_STATUS_OKAY(bus)            SHIM_ON_##bus
#define DT_HAS_COMPAT_ON_BUS_STATUS_OKAY(compat, bus)  SHIM_ON_##bus
#define DT_REG_ADDR(node)                  UTIL_CAT(SHIM_REG_, node)
#define SHIM_REG_0                         ADDRESS

#define DT_INST_NODE_HAS_COMPAT(inst, compat)  UTIL_CAT(HAS_, compat)
#define DT_INST_FOREACH_CHILD_STATUS_OKAY(inst, fn)  fn(CHILDREN)    /* CHILDREN of the case: one node */

#define DT_PROP(node, prop)                P_##prop
#define DT_PROP_OR(node, prop, other)      COND_CODE_1(H_##prop, (P_##prop), (other))
#define DT_NODE_HAS_PROP(node, prop)       IS_ENABLED(H_##prop)
#define DT_INST_PROP(inst, prop)           P_##prop
#define DT_INST_PROP_OR(inst, prop, other) DT_PROP_OR(inst, prop, other)
#define DT_INST_ENUM_IDX(inst, prop)       P_##prop
#define DT_INST_STRING_UPPER_TOKEN(inst, prop)     T_##prop
#define DT_INST_NODE_HAS_PROP(inst, prop)          IS_ENABLED(H_##prop)
#define DT_PROP_HAS_IDX(node, prop, idx)           IS_ENABLED(H_##prop)
#define DT_INST_PROP_HAS_IDX(inst, prop, idx)      IS_ENABLED(H_##prop)
#define DT_ANY_INST_HAS_PROP_STATUS_OKAY(prop)     IS_ENABLED(H_##prop)

/* Pins. One that a case asks for with H_name 1 is on gpio0 of board.c */
#define DT_GPIO_CTLR_BY_IDX(node, prop, i)   gpio0
#define DT_GPIO_PIN_BY_IDX(node, prop, i)    1
#define DT_GPIO_FLAGS_BY_IDX(node, prop, i)  0

#endif
