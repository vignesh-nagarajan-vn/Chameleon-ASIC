# PCA9571 output expander

Public draw #61, group (b), I2C. No new program words.

| Role | Program |
| --- | --- |
| Host | `programs/i2c_controller/i2c_transfer.cham`, 400 kHz |
| Expander | `programs/i2c_target/i2c_target.cham` at address 0x25 |

As the expander the chip acknowledges, takes each written byte and answers a read with the
last one. The host software keeps the byte.

Source: NXP PCA9571 data sheet, known from general use. Not opened in this session.

Limits: the eight outputs are not on pins of our chip in the test. They could be, with one
more engine or host writes. Output changes would lag the bus by the time of the host.
