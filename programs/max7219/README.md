# MAX7219 LED display driver

Public draw #64, group (b), on SPI mode 0. No new program words, the host is
`programs/spi_controller/spi_stream.cham` with CS_N as the LOAD line.

The test sets the registers and writes the digits. The model shifts 16 bits and takes them
when LOAD rises.

Source: [Maxim MAX7219/MAX7221 data
sheet](https://www.sparkfun.com/datasheets/Components/General/COM-09622-MAX7219-MAX7221.pdf),
timing characteristics, tables 1 to 10. Opened and compared on 2026-12-25. The program
and the test agree with it.

Limits: host role only, 2 MHz. Several drivers in a chain are not tested, and the decoder
knows only one driver.
