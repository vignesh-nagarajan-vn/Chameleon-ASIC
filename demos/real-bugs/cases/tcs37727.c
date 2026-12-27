#include <tcs37727.h>
#include "../board.h"

static tcs37727_t sensor;

int prepare(void) { return 0; }

int call(void) { return tcs37727_init(&sensor, I2C_DEV(0), TCS37727_I2C_ADDRESS, TCS37727_ATIME_DEFAULT); }
