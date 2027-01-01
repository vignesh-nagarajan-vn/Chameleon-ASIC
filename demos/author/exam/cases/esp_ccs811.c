#include <ccs811.h>
#include "board.h"

static ccs811_dev_t gas;

int prepare(void) { return ccs811_init_desc(&gas, CCS811_I2C_ADDRESS_1, 0, 21, 22); }

int call(void) { return ccs811_set_environmental_data(&gas, 20.0f, 60.0f); }
