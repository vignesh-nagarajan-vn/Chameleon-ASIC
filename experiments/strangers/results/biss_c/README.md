# biss_c

Reads the position of a BiSS-C encoder: one frame of 26 bits for each word of the host.
Written from the text in [pool.md](../../pool.md), not from a data sheet.

- **Pins:** engine pin 0 is MA (output), engine pin 1 is SLO (input). The test uses engine 1 on `uio[1:0]`, with its input 1 on `uio[1]`.
- **Settings:** `DIV` 0x780 (MA at 1 MHz), `IN_BASE` 1, `IN_RIGHT` 0.
- **Host words:** any TX word starts one read. The RX word has the position in bits 25:8, error in 7, warning in 6 and the CRC in 5:0. Bit 26 is the clock after the start bit, which should be 0. `0xFFFFFFFF` means that no start bit came, or that SLO did not rest high.
- **Times:** MA rests high for at least 20 us between two reads. SLO is taken at the rising edge that ends each bit, so it may come up to about 0.9 us after the edge that caused it. There may be up to 61 low clocks before the start bit.
- **Tested in simulation:** `test/test_biss_c_chip.py`, with an encoder and a reader of the wires written from the text: 1 to 50 low clocks, SLO 0.05 and 0.85 us late, a slow host, no encoder, and three planted faults.
- **Limits:** the program does not check the CRC, the host must. The text names no polynomial, so the test sends any 6 bits. No register access over the CDM and CDS bits, one encoder only.
- `edges.txt` and `values.txt` come from `chip_biss_c`, run with `BISS_C_OUT=1`.
