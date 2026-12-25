# HopeRF RFM12 radio

Public draw #29, group (b): 16-bit commands on SPI mode 0. No new program words, the
controller is `programs/spi_controller/spi_stream.cham`.

The host words are the commands: configuration, power, frequency, data rate, receiver,
data filter, FIFO, AFC, transmitter, PLL, transmit register, wake-up timer, FIFO read
and status read.

Source: HopeRF RFM12B data sheet, known from general use. Not opened in this session.

Limits: controller role only, no radio. Two commands are not in the decoder test, because
the decoder stops there with a Python error: the frequency setting (0xA, it reads a third
byte that a 16-bit command does not have) and the sync pattern (0xCE, it uses a variable
that it never sets). The test checks the frequency setting at the radio model only.
