#include <zephyr/device.h>
#include <zephyr/kernel.h>
#include <zephyr/drivers/adc.h>
#include "board.h"

static uint16_t sample;
static const struct adc_sequence sequence = {.channels = 1, .buffer = &sample, .buffer_size = sizeof(sample), .resolution = 16};

static int once(void) { return ((const struct adc_driver_api *)driver.api)->read(&driver, &sequence); }

int prepare(void)
{
	k_msleep(50);                   /* the program does something else first */
	return once();
}

int call(void) { return once(); }
