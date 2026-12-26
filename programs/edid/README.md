# EDID over DDC

Public draw #52, group (b), I2C. No new program words.

| Role | Program |
| --- | --- |
| Display | `programs/eeprom24xx/eeprom24xx.cham`, with the EDID in its memory |
| Source | `programs/i2c_controller/i2c_transfer.cham`, 100 kHz |

As the display the chip works without its host. The test reads all 128 bytes with a name,
the range limits, one video mode and a right checksum.

Source: [VESA E-EDID, release A revision
2](https://glenwing.github.io/docs/VESA-EEDID-A2.pdf), 3.4 to 3.11, table 3.26. Opened
and compared on 2026-12-25. EDID 1.3 asks for a descriptor with the range limits. The
block did not have one. It has one now.

Limits: the source test reads the first 20 bytes only, to keep the simulation short. No
extension blocks. The display test runs at about 400 kHz.
