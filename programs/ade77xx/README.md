# ADE7758 energy meter

Public draw #46, group (b), SPI mode 1. No new program words, the
controller is `programs/st25r39xx_spi/spi_stream_mode1.cham`.

A frame has a register address with a write bit, then 1 to 3 bytes. The test writes and
reads registers of 8, 16 and 24 bits.

Source: ADE7758 data sheet, known from general use. Not opened in this session. The names
and widths of the registers come from sigrok's list.

Limits: host role only. The meter is a model in the test.
