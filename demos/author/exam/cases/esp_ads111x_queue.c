#include <ads111x.h>
#include "board.h"

static i2c_dev_t adc;

int prepare(void) { return ads111x_init_desc(&adc, ADS111X_ADDR_GND, 0, 21, 22); }

int call(void) { return ads111x_set_comp_queue(&adc, ADS111X_COMP_QUEUE_2); }
