# RTC-8564 real-time clock

Public draw #54, group (b), I2C at 400 kHz. No new program words.

| Role | Program |
| --- | --- |
| Host | `programs/i2c_controller/i2c_transfer.cham` |
| Clock | `programs/i2c_target/i2c_target.cham` at address 0x51 |

The test sets and reads the registers 2 to 8, date and time.

Source: Epson RTC-8564 application manual, known from general use. Not opened in this
session.

Limits: no alarms and no timer in the test. In the clock role the registers are in host
software, and the time does not run.
