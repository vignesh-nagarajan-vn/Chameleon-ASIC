# 24xx I2C EEPROM

Public draw #2, group (b). The chip is the memory and the controller.

| Role | Program | New words |
| --- | --- | --- |
| Memory (24xx02: 256 bytes, page of 8) | `eeprom24xx.cham`, new, one engine, no host words | all, based on `programs/i2c/i2c_target.cham` |
| Controller | `programs/i2c/i2c_transfer.cham` | none |

Source: Microchip 24AA02 (DS20001709) and 24AA64/24LC64 (DS21189) data sheets, both open.

The memory keeps its bytes in the shared program SRAM, one per word. It does
page writes that wrap inside the page, byte writes, random, sequential and
current address reads, and it does not answer during the write time. The word
`busy` sets that time. A real part takes up to 5 ms. The test uses 100 us.

Limits: a byte is stored when it is acknowledged, not at the STOP. A write that
is broken off before the STOP still changes the memory. One word address byte
only, so memories above 2 Kbit are covered by the controller, not the memory role.
