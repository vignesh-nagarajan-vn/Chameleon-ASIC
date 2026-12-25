# XFP module management

Public draw #66, group (b), I2C at address 0x50. No new program words.

| Role | Program |
| --- | --- |
| Module | `programs/eeprom24xx/eeprom24xx.cham`, with the management bytes in its memory |
| Host | `programs/i2c_controller/i2c_transfer.cham`, 400 kHz |

As the module the chip answers without its host: identity, alarm limits, readings, and
serial number table 01.

Source: XFP specification INF-8077i, chapter 5, known from general use. Not opened in this
session.

Limits: one table only, a write to byte 127 does not change it. At 830 kHz
the module answers a read too late for a controller that samples as SCL rises, so the
test runs at 400 kHz, the rate of XFP. The decoder stops with a
TypeError at limits for the AUX channels, so they are 0 in the test.
