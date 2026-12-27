/* Shim: a Zephyr build generates this file. The application of this demo calls
   the driver through its table (app.c), so nothing is needed here. */
static inline int fuel_gauge_set_prop(const struct device *dev, fuel_gauge_prop_t prop, union fuel_gauge_prop_val val)
{
	return -88;     /* -ENOSYS */
}
