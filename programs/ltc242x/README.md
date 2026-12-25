# LTC2421 and LTC2422 ADCs

Public draw #67, group (b), on SPI mode 0, read only. No new program words, the host is
`programs/spi_controller/spi_stream.cham`.

The host reads 24 bits. If the first one is 1 the conversion is not ready, and the host
reads again. The two channels of the LTC2422 take turns.

Source: Linear Technology LTC2421/LTC2422 data sheet, known from general use. Not opened
in this session.

Limits: host role only, 1.5 MHz. The conversion time is shorter in the model than in the
device (133 ms).
