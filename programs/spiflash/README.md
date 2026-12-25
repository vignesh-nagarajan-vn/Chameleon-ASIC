# 25-series SPI flash

Public draw #13, group (b).

| Role | Program | New words |
| --- | --- | --- |
| Controller | `programs/spi_controller/spi_stream.cham` | none |
| Flash of 256 bytes | `spiflash.cham` | all, one engine, no host words |

The controller does identification, write enable, sector erase, page program, status
polling and read. The flash role answers 0x9F, 0x05, 0x06, 0x03 and 0x02 from the
chip's own memory.

Source: [Winbond W25Q80DV data sheet, revision
H](https://www.winbond.com/resource-files/w25q80dv%20dl_revh_10022015.pdf), sections 7.1
and 8.2. Opened and compared on 2026-12-25. The program and the test agree with it.

Limits of the flash role: SCK up to 400 kHz, because the first data bit must be
ready half a clock after the last address bit. No erase, and a page program can also
set bits. No busy time. Single data line only.
