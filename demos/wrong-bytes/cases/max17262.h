/* The values that the binding suggests */
#define CASE "max17262"
#define ADDRESS 0x36
#define P_design_voltage 3600
#define P_desired_voltage 3600
#define P_desired_charging_current 2000
#define P_design_cap 3000
#define P_empty_voltage 3300
#define P_recovery_voltage 3880
#define P_charge_voltage 3600
#define CHANNELS SENSOR_CHAN_GAUGE_VOLTAGE, SENSOR_CHAN_GAUGE_AVG_CURRENT,                         \
	SENSOR_CHAN_GAUGE_STATE_OF_CHARGE, SENSOR_CHAN_GAUGE_TEMP,                                 \
	SENSOR_CHAN_GAUGE_FULL_CHARGE_CAPACITY, SENSOR_CHAN_GAUGE_REMAINING_CHARGE_CAPACITY,       \
	SENSOR_CHAN_GAUGE_TIME_TO_EMPTY, SENSOR_CHAN_GAUGE_TIME_TO_FULL,                           \
	SENSOR_CHAN_GAUGE_CYCLE_COUNT, SENSOR_CHAN_GAUGE_NOM_AVAIL_CAPACITY,                       \
	SENSOR_CHAN_GAUGE_DESIRED_CHARGING_CURRENT
