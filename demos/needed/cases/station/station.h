/* A room monitor: it averages the temperature, keeps the peaks of the last days,
   and sets the alarm of the sensor, which has a lamp of its own. */
#ifndef STATION_H
#define STATION_H

#include <stdint.h>

#define CORRECTIONS 4
#define SAMPLES     6
#define DAYS        4

struct station {
	int8_t corrections[CORRECTIONS];        /* for 0, 20, 40 and 60 degrees */
	uint8_t samples[SAMPLES];
	uint8_t peaks[DAYS];
	uint8_t alarm;                          /* degrees. What the sensor should have */
	uint8_t shown;                          /* degrees. The average */
};

/* From the EEPROM */
struct options {
	uint8_t window;         /* how many samples make the average */
	uint8_t days;           /* how many peaks are kept */
	uint8_t day_alarm, night_alarm;
	uint8_t day_from, night_from;   /* hours */
};

extern struct station station;
extern struct options options;

int options_load(void);
void corrections_load(void);
uint8_t corrected(uint8_t degrees);
void average_add(uint8_t degrees);
void peaks_add(uint8_t degrees, uint8_t day);
void profile_hour(uint8_t hour);
void remote_poll(void);
void guard(void);

#endif
