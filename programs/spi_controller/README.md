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

`spi_stream.cham` is a second program for multi-byte transactions. It uses
the same pins and mode but requires `PULL_BITS = 32`. First write a header
with `(byte_count - 1)` in bits 31:16, then one TX FIFO word per byte with
the byte in bits 31:24. It keeps CS_N low for the entire transaction, for 1
to 65,536 bytes, and pushes one RX FIFO byte per transmitted byte. If the TX
FIFO runs dry between bytes, it holds SCK low and keeps CS_N asserted. The
controller must drain the RX FIFO and refill TX in time for the target's
maximum allowed inter-byte pause. This program has model, engine lockstep,
sigrok and chip RTL tests. Gate-level tests await the chip harden.
