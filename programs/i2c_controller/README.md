# i2c_controller

Two I2C controller programs. Both use engine pin 0 for SCL and pin 1 for SDA,
need external pull-ups, keep the output latches low and only pull a line low
or release it. Both wait for SCL to read high after releasing it, so a target
can stretch the clock.

## i2c_transfer.cham: reads, writes, repeated START

One byte per TX FIFO word. The host chooses, per byte, whether a START (or a
repeated START) comes before it, what goes on SDA, and whether a STOP comes
after it. Configure `DIV`, `OUT_BASE = 1`, `IN_BASE = 1`, `OUT_RIGHT = 0`,
`IN_RIGHT = 0`, `PULL_BITS = 16`, and `AUTOPUSH = 0`.

| TX word bits | Meaning |
|---|---|
| 15 | START before the byte. After a byte this is a repeated START |
| 14:6 | Nine SDA output enables, first bit first: 1 pulls SDA low, 0 releases it |
| 5 | STOP after the byte |

For a written byte `d`, bits 14:6 are `(~d & 0xff) << 1`: the inverted data,
then 0 to release SDA for the target's ACK. For a read byte, bits 14:6 are
`1` to ACK it or `0` to NACK it (the last byte of a read). So
`write(d) = (start << 15) | (((~d & 0xff) << 1) << 6) | (stop << 5)` and
`read(ack) = (start << 15) | (ack << 6) | (stop << 5)`.

Each byte pushes one RX word: the nine SDA levels seen on the rising SCL
edges, so the byte is in bits 8:1 and the ACK bit in bit 0 (0 is ACK). For a
write this is the byte as it appeared on the bus and the target's ACK; for a
read it is the target's byte and the controller's own ACK or NACK.

A transfer that writes register `r` of the target at address `a` and reads
two bytes from it is five words: `write(a << 1, start)`, `write(r)`,
`write(a << 1 | 1, start)`, `read(1)`, `read(0, stop)`.

The SCL period is about 8 ticks: `DIV = 0x1000` (16 slots, 64 clocks a tick)
gives about 117 kHz at a 60 MHz chip clock. The program does not check ACKs:
the host reads them from the RX words and decides whether to go on, which
needs a round trip when a target may NACK. A full RX FIFO stalls the program
with SCL low, which is legal I2C. It assumes a single controller and does not
detect arbitration loss, although the RX words show what was on the bus.
`START` waits for SDA to read high, so a target that holds SDA low stops the
program until it lets go.

**Changed on 2026-12-21.** `i2c_transfer.cham` is new; `i2c_controller.cham`
did not change. Host words for `i2c_transfer.cham` come from
`chameleon.host.i2c_transfer_write`, `i2c_transfer_read` and
`i2c_transfer_result`.

Tests: [test_i2c_controller_chip.py](../../test/test_i2c_controller_chip.py)
through the chip pins against an EEPROM-like target model written from the
I2C specification ([test/i2c_bus.py](../../test/i2c_bus.py)) that stretches
SCL before every byte it sends, with sigrok's `i2c` decoder checking every
START, repeated START, address, byte, ACK, NACK and STOP; model tests in
[tools/tests/test_i2c_transfer.py](../../tools/tests/test_i2c_transfer.py).

## i2c_controller.cham: two-byte writes

The first, minimal program. Each TX word writes an address byte followed by
one data byte, with START, an ACK sample after each byte, and STOP.

Configure `DIV = 0x100`, `OUT_BASE = 1`, `IN_BASE = 1`, `OUT_RIGHT = 0`,
`IN_RIGHT = 1`, `PULL_BITS = 16`, `AUTOPUSH = 1`, and `PUSH_BITS = 32`.
For address byte `a` and data byte `d`, write `(~((a << 8) | d)) & 0xffff`
to the TX FIFO. Each RX FIFO word contains two sampled ACK bits: bit 0 is the
first byte's ACK, bit 1 is the second byte's ACK; zero means ACK.

It does not abort on NACK or support repeated START, reads, or other lengths;
use `i2c_transfer.cham` for those. Ensure the RX FIFO is drained and the bus
is idle before starting. Protocol timing is tested in simulation but has not
been measured on silicon or characterized against all I2C timing modes.
