# MRF24J40 radio

Public draw #73, group (b), on SPI mode 0. No new program words, the host is
`programs/spi_controller/spi_stream.cham`.

The test sets the network and the channel with short and long addresses, fills the
transmit buffer, starts the frame, reads the status and reads a received frame.

Source: [Microchip MRF24J40 data sheet
DS39776C](https://ww1.microchip.com/downloads/en/DeviceDoc/39776C.pdf), 2.13, 2.14,
3.11, 3.12 and table 5-5. Opened and compared on 2026-12-25. The model kept INTSTAT
after a read, and the received frame had no LQI and RSSI. Both are fixed.

Limits: host role only, 2.5 MHz. The pins INT, WAKE and RESET are not in the test. There
is no radio.
