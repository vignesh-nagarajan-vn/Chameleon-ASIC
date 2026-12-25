# MEMSIC MXC6225XU orientation sensor

Public draw #28, group (b): registers on I2C at address 0x15. No new program words, the
controller is `programs/i2c_controller/i2c_transfer.cham`.

The host reads XOUT, YOUT and STATUS in one burst and writes DETECTION.

Source: MEMSIC MXC6225XU data sheet, known from general use. Not opened in this session.

Limits: controller role only. `programs/eeprom24xx/eeprom24xx.cham` can play a register
device, but it was not tried here. sigrok shows XOUT and YOUT without the sign; the data
sheet has two's complement.
