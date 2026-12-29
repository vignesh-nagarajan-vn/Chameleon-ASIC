# i2c_target

An I2C target at 7-bit address `0x50`: writes of any length, reads, and
repeated START. Engine pin 0 is SCL and pin 1 is SDA, and both need
external pull-ups. The program keeps both output latches low and only pulls
a line low or releases it; it never drives a line high.

Configure `DIV = 0x100`, `IN_BASE = 1`, `IN_RIGHT = 0`, `AUTOPUSH = 0`,
`OUT_BASE = 1`, `OUT_RIGHT = 0`, and `PULL_BITS = 8`. The address is a
literal in the program (`0xa0` and `0xa1` in the two `cmp` lines) and can be
changed by assembling a modified copy.

**RX FIFO words.**

| Word | Meaning |
|---|---|
| `0x1nn` | First data byte `nn` after the write address (for example a register pointer) |
| `0x0nn` | A later data byte of the same write |
| `0x200` | The controller addressed a read; queue the bytes to send |

**Reads.** After it ACKs a read address, the target pushes `0x200`. Before
every byte it sends, it holds SCL low (clock stretching) until the TX FIFO has
a byte, so the host can answer at its own pace. A combined transfer such as
"write register pointer, repeated START, read" therefore works: the host sees
`0x1nn` with the pointer, then `0x200`, and queues the bytes from that
register. The read ends when the controller NACKs a byte; the target then
releases SDA and waits for the next START.

Some controllers acknowledge the last byte too and then send STOP or a repeated
START. The target sees both during a read, whenever it leaves SDA high. By then
it has asked the host for one more byte, which is lost, as in a real memory. If
the host has queued more, it clears the FIFO (`CONTROL` bit 3).

**Writes.** Every byte is ACKed. If the RX FIFO is full, the target holds SCL
low after the byte until the host drains it, so no byte is lost. It holds
SCL only then, so a host that keeps up never sees stretching on writes.

**START and STOP detection.** In the first bit of each written byte and while
idle, the program waits on a pattern of both lines, so it sees a STOP or a
repeated START wherever the specification allows one. Within a written byte it
does not check for them after the first bit. A START followed at once by a STOP,
which UM10204 forbids, costs the next transfer: its address is not acknowledged.
Addresses other than `0x50` are not acknowledged, and the target waits for the
next START.

Tests use at least 80 chip clocks for each high and low half-cycle of SCL.
Higher rates and timing margins have not been characterized. The program does
not support 10-bit addresses, general call, or arbitration.

**In place of real devices.** In [recordings](../../docs/recordings.md) of 103
I2C buses the program answers instead of the memory, clock or sensor that was
there. It is never busy: a real memory does not acknowledge while it stores.

**Changed on 2026-12-28.** Before, the program let SCL go 0.13 us after the first bit of a
byte that the host had kept it waiting for. On a real board SDA rose too slowly for that
(FV-84 in [firmware-verification.md](../../docs/firmware-verification.md)). Now it waits 1.4 us.

**Changed on 2026-12-27.** Before, the program looked for STOP and START in
writes only. A controller that acknowledged the last byte of a read made it hang
(FV-81 in [firmware-verification.md](../../docs/firmware-verification.md)).

**Changed on 2026-12-21.** Before, the program took one-byte writes only
and pushed the byte as `0x0nn`. Now the first byte of each write has bit 8
set (`0x1nn`), later bytes are `0x0nn`, and `0x200` announces a read. It
also needs `OUT_BASE`, `OUT_RIGHT` and `PULL_BITS`, which the old program
did not use. A host that read bits 7:0 of every word must now look at bits
9:8 first (`chameleon.host.i2c_target_event`).

Tests: [test_i2c_target_chip.py](../../test/test_i2c_target_chip.py) through
the chip pins, with a controller model written from the I2C specification
([test/i2c_bus.py](../../test/i2c_bus.py)) and sigrok's `i2c` decoder
checking every START, repeated START, address, byte, ACK and STOP; model
tests in [tools/tests/test_i2c_target.py](../../tools/tests/test_i2c_target.py).
