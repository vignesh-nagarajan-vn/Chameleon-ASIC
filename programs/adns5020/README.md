# Avago ADNS-5020 optical mouse sensor

Public draw #22, group (b).

| Role | Program | New words |
| --- | --- | --- |
| Host | `spi_3wire.cham`, SPI mode 3 with one data line | all, one engine |

The program is not tied to this sensor: the host word has the number of bits to write and
to read. The data line turns around with a pause of 8 us at 1 MHz (the sensor wants 4 us
between address and data).

Source: Avago ADNS-5020-EN data sheet, known from general use. Not opened in this
session.

Limits: up to 16 bits written and 32 bits read per host word. No motion burst.
