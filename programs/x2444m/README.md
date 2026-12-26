# Xicor X2444 NOVRAM

Public draw #18, group (b): commands on SPI. No new program words, the controller is
`programs/spi_controller/spi_stream.cham`. The CE pin of the part is active high, so
the host sets the invert bit in the route of CS_N.

The host words are all seven commands: RCL, READ, WREN, WRITE, STO, WRDS and SLEEP. The
test checks that the device refuses a write before WREN and after STO.

Source: [Xicor data book
1985](https://bitsavers.mirrorservice.org/components/xicor/1985_Xicor_Data_Book.pdf),
X2444 and X2444M. Opened and compared on 2026-12-25. The test ran too fast. It now runs
at 0.8 MHz and keeps the waits for store and recall.

Limits: controller role only, 0.8 MHz (the part allows 1 MHz). WRDS is not in the test.
