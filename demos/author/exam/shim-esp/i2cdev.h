/* Shim: the part of ESP-IDF and of esp-idf-lib's i2cdev that the four drivers use, on
   the bus of the board. All other headers of this folder include only this one.
   i2c_dev_read_reg() and i2c_dev_write_reg() make the same messages as theirs: the
   register and the data in one write, and a repeated start before a read. */
#ifndef SHIM_I2CDEV_H
#define SHIM_I2CDEV_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef int esp_err_t;
#define ESP_OK                 0
#define ESP_FAIL               (-1)
#define ESP_ERR_NO_MEM         0x101
#define ESP_ERR_INVALID_ARG    0x102
#define ESP_ERR_INVALID_STATE  0x103
#define ESP_ERR_INVALID_SIZE   0x104
#define ESP_ERR_NOT_FOUND      0x105
#define ESP_ERR_NOT_SUPPORTED  0x106
#define ESP_ERR_TIMEOUT        0x107
#define ESP_ERR_INVALID_RESPONSE 0x108
#define ESP_LOGE(...)          ((void)0)
#define ESP_LOGW(...)          ((void)0)
#define ESP_LOGI(...)          ((void)0)
#define ESP_LOGD(...)          ((void)0)
#define ESP_LOGV(...)          ((void)0)
#define HELPER_TARGET_IS_ESP32 1
#define BIT(n)                 (1u << (n))

typedef int i2c_port_t, gpio_num_t;
typedef struct {
	struct { gpio_num_t sda_io_num, scl_io_num; struct { uint32_t clk_speed; } master; } cfg;
	i2c_port_t port;
	uint8_t addr;
	int mutex;
	uint32_t timeout_ticks;
} i2c_dev_t;

esp_err_t i2c_dev_read_reg(const i2c_dev_t *dev, uint8_t reg, void *data, size_t size);
esp_err_t i2c_dev_write(const i2c_dev_t *dev, const void *reg, size_t reg_size, const void *data, size_t size);
esp_err_t i2c_dev_write_reg(const i2c_dev_t *dev, uint8_t reg, const void *data, size_t size);
static inline esp_err_t i2c_dev_create_mutex(i2c_dev_t *dev) { dev->mutex = 0; return ESP_OK; }
static inline esp_err_t i2c_dev_delete_mutex(i2c_dev_t *dev) { return ESP_OK; }
static inline esp_err_t i2c_dev_take_mutex(i2c_dev_t *dev) { dev->mutex++; return ESP_OK; }
static inline esp_err_t i2c_dev_give_mutex(i2c_dev_t *dev) { dev->mutex--; return ESP_OK; }
#define I2C_DEV_TAKE_MUTEX(dev)  do { esp_err_t e_ = i2c_dev_take_mutex(dev); if (e_ != ESP_OK) return e_; } while (0)
#define I2C_DEV_GIVE_MUTEX(dev)  do { esp_err_t e_ = i2c_dev_give_mutex(dev); if (e_ != ESP_OK) return e_; } while (0)
#define I2C_DEV_CHECK(dev, x) \
	do { esp_err_t r_ = x; if (r_ != ESP_OK) { I2C_DEV_GIVE_MUTEX(dev); return r_; } } while (0)
#define I2C_DEV_CHECK_LOGE(dev, x, ...)  I2C_DEV_CHECK(dev, x)
#define I2CDEV_MAX_STRETCH_TIME  0

typedef uint32_t TickType_t;
#define pdMS_TO_TICKS(ms)      (ms)
#define portTICK_PERIOD_MS     1
void vTaskDelay(TickType_t ticks);      /* 1000 times shorter than asked for */

#endif
