# LTC2607, LTC2617 and LTC2627 DACs

Public draw #43, group (b), I2C. No new program words.

| Role | Program |
| --- | --- |
| Host | `programs/i2c_controller/i2c_transfer.cham`, 400 kHz |
| DAC | `programs/i2c_target/i2c_target.cham` at the address of the DAC, 100 kHz |

Each frame has the address, command and DAC number, and two bytes of data. The test
writes, updates and switches off, at the pin address and at the global address.

Source: LTC2607/LTC2617/LTC2627 data sheet, known from general use. Not opened in this
session.

Limits: in the DAC role the chip answers one address, not also the global one, and it has
no analog output: the host gets the codes.
