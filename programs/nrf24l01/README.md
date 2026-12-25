# Nordic nRF24L01+ radio

Public draw #39, group (b), SPI mode 0. No new program words, the controller is
`programs/spi_controller/spi_stream.cham`.

The host words are W_REGISTER, R_REGISTER with registers of 1 and 5 bytes, payloads of up
to 32 bytes, R_RX_PL_WID and NOP. STATUS comes back with every command byte.

Source: Nordic nRF24L01+ product specification 1.0, known from general use. Not opened in
this session.

Limits: controller role only. CE and IRQ are not used. The radio side is a model in the
test.
