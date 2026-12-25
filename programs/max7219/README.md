# MAX7219 LED display driver

Public draw #64, group (b), on SPI mode 0. No new program words, the host is
`programs/spi_controller/spi_stream.cham` with CS_N as the LOAD line.

The test sets the registers and writes the digits. The model shifts 16 bits and takes them
when LOAD rises.

Source: Maxim MAX7219 data sheet, known from general use. Not opened in this session.

Limits: host role only, 2 MHz. Several drivers in a chain are not tested, and the decoder
knows only one driver.
