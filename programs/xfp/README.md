# XFP module management

Public draw #66, group (b), I2C at address 0x50. No new program words.

| Role | Program |
| --- | --- |
| Module | `programs/eeprom24xx/eeprom24xx.cham`, with the management bytes in its memory |
| Host | `programs/i2c_controller/i2c_transfer.cham`, 400 kHz |

As the module the chip answers without its host: identity, alarm limits, readings, and
serial number table 01.

Source: [INF-8077i 4.5](https://members.snia.org/document/dl/26514), chapter 5, tables
32, 35, 41, 42 and 46 to 53. Opened and compared on 2026-12-25. The program and the test
agree with it.

sigrok prints the bias current ten times too small: 0.2 uA per step, section 5.6 has 2 uA.
The test expects what sigrok prints.

Limits: one table only, a write to byte 127 does not change it. At 830 kHz
the module answers a read too late for a controller that samples as SCL rises, so the
test runs at 400 kHz, the rate of XFP. The decoder stops with a
TypeError at limits for the AUX channels, so they are 0 in the test.
