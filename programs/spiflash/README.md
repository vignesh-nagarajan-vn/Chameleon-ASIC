# 25-series SPI flash

Public draw #13, group (b).

| Role | Program | New words |
| --- | --- | --- |
| Controller | `programs/spi_controller/spi_stream.cham` | none |
| Flash of 256 bytes | `spiflash.cham` | all, one engine, no host words |

The controller does identification, write enable, sector erase, page program, status
polling and read. The flash role answers 0x9F, 0x05, 0x06, 0x03 and 0x02 from the
chip's own memory.

Source: Winbond W25Q80DV data sheet, known from general use. Not opened in this
session.

Limits of the flash role: SCK up to about 700 kHz, because the first data bit must be
ready half a clock after the last address bit. No erase, and a page program can also
set bits. No busy time. Single data line only.
