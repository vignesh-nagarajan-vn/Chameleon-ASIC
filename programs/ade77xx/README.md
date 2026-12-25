# ADE7758 energy meter

Public draw #46, group (b), SPI mode 1. The controller is `ade77xx_spi.cham`:
`spi_stream_mode1.cham` with a pause of about 5 us after each byte.

A frame has a register address with a write bit, then 1 to 3 bytes. The test writes and
reads registers of 8, 16 and 24 bits.

Source: [ADE7758 data sheet, revision E](https://www.piekarz.pl/pdf/17136), table 2,
serial interface and register tables. Opened and compared on 2026-12-25. A read needs 4
us between the command and the data (t9). The shared SPI program had no pause. This
protocol now has its own program with one, and the test measures the times of table 2.

Limits: host role only. The meter is a model in the test.
