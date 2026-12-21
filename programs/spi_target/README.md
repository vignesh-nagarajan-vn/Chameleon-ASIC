# spi_target

An SPI mode 0 target: any number of 8-bit, MSB-first words per chip-select
assertion. Engine input pin 0 is SCK, input pin 1 is MOSI, output pin 2 is
MISO, and input pin 3 is active-low chip select. Each received byte appears
in bits 7:0 of an RX FIFO word. Each TX FIFO word is the reply to one byte.

Set `DIV = 0x100`, `OUT_BASE = 2`, `IN_BASE = 1`, `OUT_RIGHT = 0`,
`IN_RIGHT = 0`, `PULL_BITS = 8`, `AUTOPUSH = 1`, and `PUSH_BITS = 8`.

**Replies.** In mode 0 the first bit of a byte must be on MISO before its
first clock edge, so the program takes the reply for the first byte when it
detects selection, and the reply for each later byte as soon as the byte
before it ends. If the TX FIFO is empty at that moment, the byte's reply is
`0xFF`. If the selection ends before a loaded reply was clocked out, the
program keeps it for the next selection, so replies are never lost or
reordered. A reply cut off in the middle of a byte is dropped.

**Long selections.** The FIFOs hold 2 words each way, so in a selection of
more than two bytes the host must drain RX and refill TX while the
controller clocks. The chip test does this with a 5-byte selection at
SCK half periods of 200 chip clocks; the host writes one reply per received
byte. A full RX FIFO stalls the program and loses bits.

**Timing.** The controller must leave enough time between asserting chip
select and the first rising clock edge, and between edges, for the input
synchronizer and engine instructions. The tests use at least 64 chip clocks
for each high and low half-cycle and 80 clocks of setup and deselection time.
MISO is released after the engine detects deselection, not at the chip-select
edge; a shared bus needs guard time for that delay. Higher rates and timing
margins have not been characterized.

**Aborted bytes.** If chip select rises in the middle of a byte, the bits
received so far are dropped and the next selection starts on a byte boundary.

**Changed on 2026-12-21.** The RX and TX word formats did not change. Before,
the program handled one byte per selection and the host preloaded one reply
before each selection. Now a selection carries any number of bytes, an
empty TX FIFO sends `0xFF`, and an unsent reply waits for the next
selection instead of being lost.

Tests: [test_spi_target_chip.py](../../test/test_spi_target_chip.py) through
the chip pins, with sigrok's `spi` decoder checking every byte pair and the
number of selections; model tests in
[tools/tests/test_spi_target.py](../../tools/tests/test_spi_target.py).
