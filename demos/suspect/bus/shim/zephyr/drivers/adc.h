/* Shim: what one driver needs of Zephyr's adc.h, which wants a large part of the kernel */
#pragma once
#include <zephyr/device.h>
#include <zephyr/kernel.h>

struct adc_channel_cfg { uint8_t channel_id; };
struct adc_sequence { uint32_t channels; void *buffer; size_t buffer_size; uint8_t resolution; };
struct adc_driver_api {
	int (*channel_setup)(const struct device *dev, const struct adc_channel_cfg *cfg);
	int (*read)(const struct device *dev, const struct adc_sequence *sequence);
	uint16_t ref_internal;
};
