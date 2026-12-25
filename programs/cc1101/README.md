# TI CC1101 radio

Public draw #23, group (b): commands on SPI mode 0. No new program words, the controller
is `programs/spi_controller/spi_stream.cham`.

The host words are strobes, single and burst register access, the FIFO, the power table
and the status registers. The bench device sends the status byte with every header.

Source: TI CC1101 data sheet (SWRS061), open at ti.com. Not opened in this session.

Limits: controller role only. No radio. The bench device gives the free bytes of the TX
FIFO in every status byte, where the part gives the RX count for reads. sigrok shows
the count of a single read as TX bytes; the data sheet says RX.
