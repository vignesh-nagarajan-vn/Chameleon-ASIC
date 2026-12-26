# DS1307 real-time clock

Public draw #53, group (b), I2C at 100 kHz. No new program words.

| Role | Program |
| --- | --- |
| Host | `programs/i2c_controller/i2c_transfer.cham` |
| Clock | `programs/i2c_target/i2c_target.cham` at address 0x68 |

The test sets date, time, square wave output and a byte of RAM, then reads the time.

Source: [Maxim DS1307 data sheet](https://cdn-shop.adafruit.com/datasheets/DS1307.pdf),
tables 2 and 3, 2-wire serial data bus. Opened and compared on 2026-12-25. The program
and the test agree with it.

Limits: in the clock role the registers are in host software, and the test does not let
the time run. The bits are BCD, 24-hour mode only.
