# SD card in SPI mode

Public draw #70, group (b), on SPI mode 0. No new program words, the host is
`programs/spi_controller/spi_stream.cham`.

The test starts the card (CMD0, CMD8, CMD55 with ACMD41), sets the block length, writes a
block, waits while the card is busy and reads the block back. The model checks CRC7 and
CRC16.

Source: SD Physical Layer Simplified Specification, chapter 7, known from general use.
Not opened in this session.

Limits: host role only, 2.5 MHz. The host computes both CRCs. Blocks of 16 bytes, which
only standard capacity cards allow, to keep the simulation short. One block at a time.
After a write the decoder takes every later answer for a write, so the read has a
recording of its own.
