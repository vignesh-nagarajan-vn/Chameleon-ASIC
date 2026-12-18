# spi_controller

Transfers one byte per transaction using SPI mode 0, MSB first. Engine pin 0
is SCK, pin 1 is MOSI, pin 2 is MISO, and pin 3 is active-low chip select.
Each TX FIFO word starts a transaction; each received byte appears in bits
7:0 of an RX FIFO word. Chip select rises between bytes, so this program does
not support devices that require a multi-byte transaction under one selection.
Use an external pull-up on chip select so the target stays deselected before
the engine enables its output.

Configure `SIDE_BASE = 0`, `OUT_BASE = 1`, `IN_BASE = 2`, `OUT_RIGHT = 0`,
`IN_RIGHT = 0`, `PULL_BITS = 8`, `AUTOPUSH = 1`, and `PUSH_BITS = 8`.
The clock period is three engine ticks, with two ticks low and one high.
Set `DIV` to `60e6 / (4 * 3 * spi_hz)` in 16.8 fixed point. The host must
drain RX FIFO words; a full FIFO pauses the transaction with chip select low.

The model waveform is decoded in both directions by sigrok's SPI decoder.
The engine also runs this program in lockstep against the model.
