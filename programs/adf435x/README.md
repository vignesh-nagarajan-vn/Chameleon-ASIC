# ADF4350 and ADF4351 synthesizers

Public draw #65, group (b), on SPI mode 0. No new program words, the host is
`programs/spi_controller/spi_stream.cham` with CS_N as the LE line.

The test programs the six registers for one output frequency, from register 5 down to 0
as the data sheet asks. The host computes INT, FRAC, MOD and the RF divider.

Source: [ADF4351 data sheet, revision
A](https://datasheet.chipsmall.com/ADF4351BCPZ/394751.pdf), timing characteristics,
figures 24 to 29. Opened and compared on 2026-12-25. The program and the test agree with
it.

Limits: host role only, 2 MHz. MUXOUT is not read, and there is no synthesizer.
