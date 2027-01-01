/* A thermostat with three threads, on one I2C bus. `control` reads the limit from an EEPROM and gives it
   to the alarm of the sensor. `logger` logs a few temperatures after power-on. `counter` counts the hours
   in an EEPROM of its own. The limit and the log share an EEPROM. The limit gets lost. Why? */
#include <zephyr/kernel.h>
#include <zephyr/drivers/i2c.h>

#define SENSOR      0x48
#define EEPROM      0x50
#define HOURS       0x51                /* another EEPROM */

#define TEMPERATURE 0x00                /* registers of the sensor */
#define ALARM       0x03

#define LOG         0x1E                /* EEPROM: two readings, then the limit */
#define LOG_SIZE    2
#define LIMIT       0x20

#ifdef FIXED
#define ROOM_FOR(n) ((n) < LOG_SIZE)
#else
#define ROOM_FOR(n) ((n) <= LOG_SIZE)
#endif

static const struct device *const bus = DEVICE_DT_GET(DT_NODELABEL(i2c0));
static K_SEM_DEFINE(ready, 0, 2);
volatile uint8_t limit;
volatile int good;

/* GDB has a breakpoint on these two */
__noinline void limit_is_wrong(void) { k_sleep(K_FOREVER); }
__noinline void all_is_well(void) { k_sleep(K_FOREVER); }

static void store_limit(uint8_t degrees)
{
	i2c_reg_write_byte(bus, EEPROM, LIMIT, degrees);
}

static void update_alarm(void)
{
	uint8_t degrees = 0;

	i2c_reg_read_byte(bus, EEPROM, LIMIT, &degrees);
	limit = degrees;
	i2c_reg_write_byte(bus, SENSOR, ALARM, limit);
}

static void log_reading(int entry)
{
	uint8_t degrees[2];

	i2c_burst_read(bus, SENSOR, TEMPERATURE, degrees, 2);
	if (ROOM_FOR(entry)) {
		i2c_reg_write_byte(bus, EEPROM, LOG + entry, degrees[0]);
	}
}

static void control(void *a, void *b, void *c)
{
	store_limit(80);
	k_sem_give(&ready);
	k_sem_give(&ready);
	while (good < 8) {
		update_alarm();
		if (limit != 80) {
			limit_is_wrong();
		}
		good++;
		k_sleep(K_MSEC(1));
	}
	all_is_well();
}

static void logger(void *a, void *b, void *c)
{
	k_sem_take(&ready, K_FOREVER);
	for (int entry = 0; entry < 4; entry++) {
		log_reading(entry);
	}
}

static void counter(void *a, void *b, void *c)
{
	uint8_t hours = 0;

	k_sem_take(&ready, K_FOREVER);
	for (;;) {
		i2c_reg_write_byte(bus, HOURS, 0, hours++);
		k_sleep(K_USEC(300));
	}
}

K_THREAD_DEFINE(control_thread, 2048, control, NULL, NULL, NULL, 5, 0, 0);
K_THREAD_DEFINE(logger_thread, 2048, logger, NULL, NULL, NULL, 5, 0, 0);
K_THREAD_DEFINE(counter_thread, 2048, counter, NULL, NULL, NULL, 5, 0, 0);
