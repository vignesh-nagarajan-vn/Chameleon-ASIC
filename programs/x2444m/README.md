# Xicor X2444 NOVRAM

Public draw #18, group (b): commands on SPI. No new program words, the controller is
`programs/spi_controller/spi_stream.cham`. The CE pin of the part is active high, so
the host sets the invert bit in the route of CS_N.

The host words are all seven commands: RCL, READ, WREN, WRITE, STO, WRDS and SLEEP. The
test checks that the device refuses a write before WREN and after STO.

Source: Xicor X2444 data sheet, known from general use. Not opened in this session.

Limits: controller role only. WRDS is not in the test.
