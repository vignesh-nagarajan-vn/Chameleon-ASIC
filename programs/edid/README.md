# EDID over DDC

Public draw #52, group (b), I2C. No new program words.

| Role | Program |
| --- | --- |
| Display | `programs/eeprom24xx/eeprom24xx.cham`, with the EDID in its memory |
| Source | `programs/i2c_controller/i2c_transfer.cham`, 100 kHz |

As the display the chip works without its host. The test reads all 128 bytes with a name,
one video mode and a right checksum.

Source: VESA E-EDID standard, known from general use. Not opened in this session.

Limits: the source test reads the first 20 bytes only, to keep the simulation short. No
extension blocks. The display test runs at about 400 kHz.
