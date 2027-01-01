#ifndef CLIMATE_H
#define CLIMATE_H

#include <stdint.h>

extern uint8_t degrees;         /* the last measurement */

void climate(void);             /* thread: heater and inner fan */

#endif
