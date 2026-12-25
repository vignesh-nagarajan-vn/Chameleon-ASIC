# RTC-8564 real-time clock

Public draw #54, group (b), I2C at 100 kHz. No new program words.

| Role | Program |
| --- | --- |
| Host | `programs/i2c_controller/i2c_transfer.cham` |
| Clock | `programs/i2c_target/i2c_target.cham` at address 0x51 |

The test sets and reads the registers 2 to 8, date and time.

Source: [Epson RTC-8564 data
sheet](https://static.datasheets.com/doc/10026738-seiko-rtc-8564nb-ds.pdf), register
table and AC characteristics. Opened and compared on 2026-12-25. SCL has to be high for
4 us before a STOP, also at 400 kHz. The test ran at 400 kHz with less. It now runs at
100 kHz and measures it.

Limits: no alarms and no timer in the test. In the clock role the registers are in host
software, and the time does not run.
