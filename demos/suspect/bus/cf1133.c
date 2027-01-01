#include <zephyr/device.h>
#include <zephyr/kernel.h>
#include "board.h"

int prepare(void) { return 0; }

int call(void) { return 0; }            /* the driver's start has the bug */
