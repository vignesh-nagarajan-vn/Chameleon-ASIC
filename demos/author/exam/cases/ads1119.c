#include <zephyr/drivers/adc.h>
#include "board.h"

int prepare(void) { return 0; }

int call(void)
{
	const struct adc_channel_cfg channel = {
		.gain = ADC_GAIN_4, .reference = ADC_REF_INTERNAL, .input_positive = 0,
		.acquisition_time = ADC_ACQ_TIME(ADC_ACQ_TIME_TICKS, 2),        /* 330 samples per second */
	};

	return adc_channel_setup(&driver, &channel);
}
