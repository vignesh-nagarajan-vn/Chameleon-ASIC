# Synchronous Serial Interface, 32 bits

Public draw #47, group (b), SPI mode 0. No new program words, the controller is
`programs/spi_controller/spi_stream.cham`.

Both sides send at the same time: a control byte, a unit number, a size, a CRC byte and
then the data, always 64 bytes. An ACK frame has 4 bytes and bit 7 of its first byte set.

Source: none is public. The format is that of the sigrok decoder, so this result shows
the transport and the frames, not a standard.

Limits: controller role only. The decoder does not check the CRC byte.
