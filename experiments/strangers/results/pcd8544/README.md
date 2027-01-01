# pcd8544

Writes commands and data to a PCD8544 display, the display of an old phone, in one transfer.

- **Source:** the description in [pool.md](../../pool.md), which was written from memory. No data sheet was opened.
- **Pins:** engine pin 0 is CLK, 1 is DIN, 2 is D/C, 3 is CE. The test uses engine 1 on `uio[3:0]`.
- **Settings:** `DIV` 0x100 (3.75 MHz), `OUT_BASE` 1, `OUT_RIGHT` 0, `PULL_BITS` 16.
- **Host words:** one TX word for each byte. Bits 7:0 are the byte, bit 8 is D/C (1 is data), bit 9 is 1 for the last byte of the transfer, and bits 15:10 must be 0. No RX words.
- **Tested in simulation:** `test/test_pcd8544_chip.py`, with a display model and sigrok's `st7735` decoder, which reads the same four wires.
- **Late host:** CE stays low and CLK rests low between two bytes. The description does not say if a display allows this.
- **Limits:** no reset pin. CE is not driven before the program starts, so a board needs a pull-up there. CE is high for at least 0.2 us between two transfers, and the description gives no minimum.
