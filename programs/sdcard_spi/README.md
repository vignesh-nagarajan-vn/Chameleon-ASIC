# SD card in SPI mode

Public draw #70, group (b), on SPI mode 0. No new program words, the host is
`programs/spi_controller/spi_stream.cham`.

The test starts the card (CMD0, CMD8, CMD55 with ACMD41), sets the block length, writes a
block, waits while the card is busy and reads the block back. The model checks CRC7 and
CRC16.

Source: [SD Physical Layer Simplified Specification
3.01](https://www.cs.utexas.edu/~simon/378/resources/Part_1_Physical_Layer_Simplified_Specification_Ver_3.01_Final_100518.pdf),
6.4.1 and chapter 7. Opened and compared on 2026-12-25. The start-up was missing. The
test now gives 80 clocks with CS_N high and stays below 400 kHz until the card is ready.

Limits: host role only, 0.38 MHz for the start-up and 2.5 MHz after it. The host computes both CRCs. Blocks of 16 bytes,
which only standard capacity cards allow (and for a write only if WRITE_BL_PARTIAL is 1), to keep the simulation short. One block at a time.
After a write the decoder takes every later answer for a write, so the read has a
recording of its own.
