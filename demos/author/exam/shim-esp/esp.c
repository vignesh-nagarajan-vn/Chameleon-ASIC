/* The side of esp-idf-lib of ../bridge.h. */
#include <i2cdev.h>
#include "bridge.h"

esp_err_t i2c_dev_read_reg(const i2c_dev_t *dev, uint8_t reg, void *data, size_t size)
{
	struct part parts[] = {{.data = &reg, .length = 1, .start = 1}, {data, size, .read = 1, .start = 1, .stop = 1}};

	return bridge(dev->addr, parts, 2) ? ESP_FAIL : ESP_OK;
}

esp_err_t i2c_dev_write_reg(const i2c_dev_t *dev, uint8_t reg, const void *data, size_t size)
{
	struct part parts[] = {{.data = &reg, .length = 1, .start = 1}, {(uint8_t *)data, size, .stop = 1}};

	return bridge(dev->addr, parts, 2) ? ESP_FAIL : ESP_OK;
}

void vTaskDelay(TickType_t ticks) { bridge_sleep(ticks * 1000); }
