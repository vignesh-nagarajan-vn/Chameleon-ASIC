/* An I2C controller made of two open-drain pins and a loop, as on any small
   microcontroller without a free I2C block. A device may hold SCL low. */
#ifndef I2C_H
#define I2C_H

typedef unsigned char byte;

void i2c_init(void);
void i2c_write_register(byte device, byte reg, byte value);
byte i2c_read_register(byte device, byte reg);
void i2c_delay(unsigned clocks);

#endif
