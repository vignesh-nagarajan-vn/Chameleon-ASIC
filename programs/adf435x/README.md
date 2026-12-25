# ADF4350 and ADF4351 synthesizers

Public draw #65, group (b), on SPI mode 0. No new program words, the host is
`programs/spi_controller/spi_stream.cham` with CS_N as the LE line.

The test programs the six registers for one output frequency, from register 5 down to 0
as the data sheet asks. The host computes INT, FRAC, MOD and the RF divider.

Source: Analog Devices ADF4351 data sheet, known from general use. Not opened in this
session.

Limits: host role only, 2 MHz. MUXOUT is not read, and there is no synthesizer.
