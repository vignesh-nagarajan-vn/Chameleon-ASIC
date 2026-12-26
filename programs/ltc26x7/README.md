# LTC2607, LTC2617 and LTC2627 DACs

Public draw #43, group (b), I2C. No new program words.

| Role | Program |
| --- | --- |
| Host | `programs/i2c_controller/i2c_transfer.cham`, 400 kHz |
| DAC | `programs/i2c_target/i2c_target.cham` at the address of the DAC, 100 kHz |

Each frame has the address, command and DAC number, and two bytes of data. The test
writes, updates and switches off, at the pin address and at the global address.

Source: [LTC2607 data sheet](https://static.chipdip.ru/lib/218/DOC027218947.pdf), tables
1 and 2. Opened and compared on 2026-12-25. The program and the test agree with it.

Limits: in the DAC role the chip answers one address, not also the global one, and it has
no analog output: the host gets the codes.
