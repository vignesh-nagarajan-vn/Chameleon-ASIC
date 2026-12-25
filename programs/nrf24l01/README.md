# Nordic nRF24L01+ radio

Public draw #39, group (b), SPI mode 0. No new program words, the controller is
`programs/spi_controller/spi_stream.cham`.

The host words are W_REGISTER, R_REGISTER with registers of 1 and 5 bytes, payloads of up
to 32 bytes, R_RX_PL_WID and NOP. STATUS comes back with every command byte.

Source: [nRF24L01+ product specification
1.0](https://cdn.sparkfun.com/assets/3/d/8/5/1/nRF24L01P_Product_Specification_1_0.pdf),
8.3 and 9.1. Opened and compared on 2026-12-25. STATUS after RX_DR is cleared was wrong
in the model. It is 0x0E: the RX FIFO is empty.

Limits: controller role only. CE and IRQ are not used. The radio side is a model in the
test.
