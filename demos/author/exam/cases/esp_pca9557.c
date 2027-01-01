#include <pca9557.h>
#include "board.h"

static i2c_dev_t pins;

int prepare(void) { return pca9557_init_desc(&pins, PCA9557_I2C_ADDR_BASE, 0, 21, 22); }

int call(void) { return pca9557_set_mode(&pins, 3, PCA9557_MODE_OUTPUT); }
