#include <zephyr/device.h>
#include <zephyr/drivers/sensor.h>
#include "board.h"

int prepare(void) { return 0; }

int call(void) { return sensor_sample_fetch(&driver); }

uint8_t crc8(const uint8_t *data, size_t n, uint8_t poly, uint8_t crc, bool reversed)
{
	while (n--) {
		crc ^= *data++;
		for (int i = 0; i < 8; i++) {
			crc = crc & 0x80 ? crc << 1 ^ poly : crc << 1;
		}
	}
	return crc;
}
