# HopeRF RFM12 radio

Public draw #29, group (b): 16-bit commands on SPI mode 0. No new program words, the
controller is `programs/spi_controller/spi_stream.cham`.

The host words are the commands: configuration, power, frequency, data rate, receiver,
data filter, FIFO, AFC, transmitter, PLL, transmit register, wake-up timer, FIFO read
and status read.

Source: [HopeRF RF12B programming
guide](https://www.argentdata.com/files/RF12B_code.pdf), commands 1 to 18. Opened and
compared on 2026-12-25. The commands agree with it. The deviation is 15 kHz x (M + 1),
so 90 kHz for 0x9850. The decoder prints 75 kHz, and the test leaves that line out.

Limits: controller role only, no radio. Two commands are not in the decoder test, because
the decoder stops there with a Python error: the frequency setting (0xA, it reads a third
byte that a 16-bit command does not have) and the sync pattern (0xCE, it uses a variable
that it never sets). The test checks the frequency setting at the radio model only.
