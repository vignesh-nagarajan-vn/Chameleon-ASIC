# Avago ADNS-5020 optical mouse sensor

Public draw #22, group (b).

| Role | Program | New words |
| --- | --- | --- |
| Host | `spi_3wire.cham`, SPI mode 3 with one data line | all, one engine |

The program is not tied to this sensor: the host word has the number of bits to write and
to read. The data line turns around with a pause of 8 us at 1 MHz (the sensor wants 4 us
between address and data). CS_N stays low for 22 us after a write.

Source: [Avago ADNS-5020-EN data sheet](https://kontest.ru/ajax/getdoc/?id=1108879), AC
specifications, synchronous serial port. Opened and compared on 2026-12-25. NCS rose too
soon after a write. The program now waits 22 us, the data sheet asks for 20 us. The test
measures it. The copy is from a third party.

Limits: up to 16 bits written and 32 bits read per host word. No motion burst.
