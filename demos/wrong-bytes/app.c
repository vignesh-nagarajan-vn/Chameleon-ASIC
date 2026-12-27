/* The application of demos/wrong-bytes. It starts one driver, reads all of its
   values three times and puts them where the bench can see them. It does what an
   application may expect to work: it uses a value when the call returned 0. */
#include <errno.h>
#include <zephyr/device.h>
#include <zephyr/drivers/sensor.h>
#include <zephyr/drivers/fuel_gauge.h>
#include "app.h"

unsigned int logged_errors, logged_warnings;
volatile struct result result;

#ifdef GAUGE
static const fuel_gauge_prop_t what[] = { CHANNELS };

static int fetch(void) { return 0; }

static int get(unsigned int n, struct sensor_value *value)
{
	const struct fuel_gauge_driver_api *api = driver.api;
	union fuel_gauge_prop_val got = {0};
	int rc = api->get_property(&driver, what[n], &got);

	value->val1 = got.voltage_uv;           /* the members share one place */
	if (what[n] == FUEL_GAUGE_RELATIVE_STATE_OF_CHARGE_PCT) {
		value->val1 = got.relative_state_of_charge_pct;
	} else if (what[n] == FUEL_GAUGE_TEMPERATURE_DK) {
		value->val1 = got.temperature_dk;
	}
	return rc;
}

#else
static const int what[] = { CHANNELS };

static int fetch(void)
{
	return ((const struct sensor_driver_api *)driver.api)->sample_fetch(&driver, SENSOR_CHAN_ALL);
}

static int get(unsigned int n, struct sensor_value *value)
{
	return ((const struct sensor_driver_api *)driver.api)->channel_get(&driver, what[n], value);
}
#endif

static void store(int round, unsigned int n, int rc, const struct sensor_value *value)
{
	result.rounds[round].rc[n] = rc;
	result.rounds[round].value[n][0] = value->val1;
	result.rounds[round].value[n][1] = value->val2;
}

int app(void)
{
	result.started = driver_init(&driver);
	result.stage = 1;
	for (int round = 0; round < ROUNDS && result.started == 0; round++) {
		int rc = fetch();

		result.rounds[round].fetch = rc;
		for (unsigned int n = 0; n < ARRAY_SIZE(what) && rc == 0; n++) {
			struct sensor_value value = {0};
			int got = get(n, &value);

			store(round, n, got, &value);
		}
		result.errors[round] = logged_errors;
		result.warnings[round] = logged_warnings;
		result.stage++;
	}
	result.done = 1;
	return 0;
}
