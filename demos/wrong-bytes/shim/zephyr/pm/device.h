/* Shim: no power management (CONFIG_PM_DEVICE is off). */
#ifndef SHIM_PM_H
#define SHIM_PM_H
#include <zephyr/device.h>
#define PM_DEVICE_DT_INST_DEFINE(...)  extern const struct device driver
#define PM_DEVICE_DT_INST_GET(inst)    0
static inline void pm_device_busy_set(const struct device *dev) { (void)dev; }
static inline void pm_device_busy_clear(const struct device *dev) { (void)dev; }
#endif
