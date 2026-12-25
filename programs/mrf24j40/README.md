# MRF24J40 radio

Public draw #73, group (b), on SPI mode 0. No new program words, the host is
`programs/spi_controller/spi_stream.cham`.

The test sets the network and the channel with short and long addresses, fills the
transmit buffer, starts the frame, reads the status and reads a received frame.

Source: Microchip MRF24J40 data sheet, known from general use. Not opened in this
session.

Limits: host role only, 2.5 MHz. The pins INT, WAKE and RESET are not in the test. There
is no radio.
