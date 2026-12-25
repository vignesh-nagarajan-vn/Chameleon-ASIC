# LTC2421 and LTC2422 ADCs

Public draw #67, group (b), on SPI mode 0, read only. No new program words, the host is
`programs/spi_controller/spi_stream.cham`.

The host reads 24 bits. If the first one is 1 the conversion is not ready, and the host
reads again. The two channels of the LTC2422 take turns.

Source: [LTC2421/LTC2422 data sheet](https://cdn.eicom.ru/media/PDF/2512660.pdf), timing
characteristics, output data format. Opened and compared on 2026-12-25. SCK was high for
222 ns at 1.5 MHz. The data sheet asks for 250 ns. The test now runs at 1 MHz.

Limits: host role only, 1 MHz. The conversion time is shorter in the model than in the
device (133 ms).
