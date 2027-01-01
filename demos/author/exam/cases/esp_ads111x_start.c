#include <ads111x.h>
#include "board.h"

static i2c_dev_t adc;

int prepare(void) { return ads111x_init_desc(&adc, ADS111X_ADDR_GND, 0, 21, 22); }

int call(void) { return ads111x_set_gain(&adc, ADS111X_GAIN_4V096); }
