/* A thermostat, written against Zephyr's I2C calls. It stores a limit in an
   EEPROM, saves each reading of its sensor there too, and keeps the alarm at
   the limit. The limit gets lost. Why? */
#include <zephyr/kernel.h>
#include <zephyr/drivers/i2c.h>

#define SENSOR      0x48
#define EEPROM      0x50

#define TEMPERATURE 0x00        /* registers of the sensor */
#define ALARM       0x03

#define LIMIT       0x18        /* addresses in the EEPROM */
#ifdef FIXED
#define READING     0x20
#else
#define READING     0x1D
#endif

extern const struct device i2c0;
static const struct device *const bus = &i2c0;

uint8_t alarm_at;
unsigned int rounds;

static void save_reading(uint8_t degrees)
{
	uint8_t day = 25, hour = 9, minute = 41 + rounds;
	uint8_t reading[] = {day, hour, minute, degrees};

	i2c_burst_write(bus, EEPROM, READING, reading, sizeof(reading));
	k_msleep(5);            /* the EEPROM needs this long to store it */
}

static void update_alarm(void)
{
	i2c_reg_read_byte(bus, EEPROM, LIMIT, &alarm_at);
	i2c_reg_write_byte(bus, SENSOR, ALARM, alarm_at);
}

int main(void)
{
	uint8_t degrees;

	i2c_reg_write_byte(bus, EEPROM, LIMIT, 80);
	k_msleep(5);
	for (;;) {
		i2c_reg_read_byte(bus, SENSOR, TEMPERATURE, &degrees);
		save_reading(degrees);
		update_alarm();
		rounds++;
	}
}
