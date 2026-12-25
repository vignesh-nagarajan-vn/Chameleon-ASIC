# nRF905 radio

Public draw #60, group (b), on SPI mode 0. No new program words, the host is
`programs/spi_controller/spi_stream.cham`.

The test writes and reads the ten configuration bytes and the address, sends a payload,
changes the channel with the short command and reads a received payload.

Source: [Nordic nRF905 data sheet
1.1](https://www.sparkfun.com/datasheets/IC/nRF905_rev1_1.pdf), tables 8 and 9, figures
7 and 8. Opened and compared on 2026-12-25. The program and the test agree with it.

Limits: host role only, 1.5 MHz. The pins PWR_UP, TRX_CE, TX_EN, CD, AM and DR are not in
the test. There is no radio.

The sigrok decoder stops with a TypeError at the short channel command: it adds a number
and a tuple. The test sends this command after the recording and checks it with the model.
