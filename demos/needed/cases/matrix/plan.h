/* When each part of the panel has its turn, from the EEPROM at 0x50. In ticks. */
#ifndef PLAN_H
#define PLAN_H

#include <stdint.h>

struct turn {
	uint8_t first, every;
};

struct plan {
	struct turn text, meter, keys, status, dimmer;
};

extern struct plan plan;

int plan_load(void);

/* Threads */
void text(void);
void meter(void);
void keys(void);
void status(void);
void dimmer(void);

#endif
