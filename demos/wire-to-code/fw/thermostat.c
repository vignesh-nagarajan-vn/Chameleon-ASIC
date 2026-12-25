/* A thermostat. After power-on it logs a few readings of its sensor, then it
   keeps the alarm at the limit. Log and limit share an EEPROM. The limit gets
   lost. Why? */
#include "i2c.h"

#define SENSOR      0x48
#define EEPROM      0x50

#define TEMPERATURE 0x00        /* registers of the sensor */
#define ALARM       0x03

#define LOG         0x1E        /* EEPROM: two readings, then the limit */
#define LOG_SIZE    2
#define LIMIT       0x20

#ifdef FIXED
#define ROOM_FOR(n) ((n) < LOG_SIZE)
#else
#define ROOM_FOR(n) ((n) <= LOG_SIZE)
#endif

volatile byte alarm_at;
unsigned rounds;

static void log_reading(byte degrees)
{
    static byte entries;

    if (ROOM_FOR(entries)) {
        i2c_write_register(EEPROM, LOG + entries, degrees);
        entries++;
    }
}

static void update_alarm(void)
{
    alarm_at = i2c_read_register(EEPROM, LIMIT);
    i2c_write_register(SENSOR, ALARM, alarm_at);
}

int main(void)
{
    i2c_init();
    i2c_write_register(EEPROM, LIMIT, 80);
    for (int n = 0; n < 4; n++)
        log_reading(i2c_read_register(SENSOR, TEMPERATURE));
    for (;;) {
        update_alarm();
        rounds++;
        i2c_delay(30000);
    }
}
