/* RIOT's interface to an I2C bus, as far as the two drivers use it. It changed in
   2018: before that a call returned the number of bytes and had no flags. */
#ifndef PERIPH_I2C_H
#define PERIPH_I2C_H
#include <stddef.h>
#include <stdint.h>

typedef unsigned int i2c_t;
typedef enum { I2C_SPEED_NORMAL, I2C_SPEED_FAST } i2c_speed_t;
#define I2C_DEV(x) (x)

/* The bus of ../board: one message, or two with a repeated start for a read */
int shim_write(uint8_t address, const void *data, size_t n);
int shim_read(uint8_t address, uint8_t reg, void *data, size_t n);

static inline int i2c_acquire(i2c_t dev) { return 0; }
static inline int i2c_release(i2c_t dev) { return 0; }

#ifdef RIOT_BEFORE_2018
static inline int i2c_init_master(i2c_t dev, i2c_speed_t speed) { return 0; }
int i2c_read_regs(i2c_t dev, uint8_t address, uint8_t reg, char *data, int length);
int i2c_read_reg(i2c_t dev, uint8_t address, uint8_t reg, char *data);
int i2c_write_reg(i2c_t dev, uint8_t address, uint8_t reg, char data);
#else
int i2c_read_regs(i2c_t dev, uint16_t address, uint16_t reg, void *data, size_t length, uint8_t flags);
int i2c_read_reg(i2c_t dev, uint16_t address, uint16_t reg, void *data, uint8_t flags);
int i2c_write_reg(i2c_t dev, uint16_t address, uint16_t reg, uint8_t data, uint8_t flags);
#endif
#endif
