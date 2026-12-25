# uart_break

Breakpoints on a serial line. The chip sits in the wire from a sender to a
receiver (8N1, hardware flow control). It takes every byte in and sends it on.
When a byte matches a breakpoint, the line to the receiver rests. The host
reads the byte and what is queued behind it, may change any of it, and lets
the line go on.

Two engines, 98 words plus a ring of 64 bytes, no lane.
`tools/chameleon/serialbreak.py` is the host side.

| Engine | Starts at | Does |
|---|---|---|
| Receiver | `rx` | Puts each byte into the ring in the shared memory |
| Sender | `tx` | Takes it out, compares, stops or sends, and runs the flow control |

| Pin | Line |
|---|---|
| Receiver, input 0 | From the sender |
| Sender, input 0 | The receiver's flow control, low = go (its RTS). It must read low if it is not wired |
| Sender, output 0 | To the receiver |
| Sender, output 1 | Flow control to the sender, low = go (its CTS) |

`serialbreak.configs(program, baud)` gives the configuration of both engines.
The other direction needs no engine: the crossbar passes it straight through.

**Why nobody complains.** A serial line may rest between two bytes for as long
as it likes, so the receiver sees a sender with nothing to say. The sender may
go on until the ring is nearly full. Then its flow control line tells it to
wait. 20 places stay free for a sender that does not stop at once: a UART with
a FIFO may send 16 more bytes.

**Breakpoints.** Four slots, `slot0` to `slot3`, of four instructions each,
written by the host while the line runs.

| `serialbreak` call | Stops before |
|---|---|
| `pair(p, slot, before, byte)` | `byte`, if `before` was the byte before it, as the receiver got it. `pair(p, 0, 10, ord('r'))` is an r at the start of a line |
| `value(p, slot, byte)` | `byte` |
| `every_byte(p, slot)` | Every byte: a single step on the wire |
| `empty(p, slot)` | Nothing |

The first byte after the start counts as the start of a line, as if a 10 had
passed before it. The chip compares a byte until it sends it. So a breakpoint
set while the receiver holds the line still stops the byte that waits. A byte
stops once, also if the receiver holds the line after the stop.

**At a stop** the sending engine raises its interrupt. `head` and `tail` say
which places of the ring wait (`serialbreak.waiting`), the byte at the stop
first. Write to them to change the bytes. The number of bytes stays the same.
Then clear the interrupt (sticky clear) and write 0 to `hold`.

**Speed.** Up to 468,750 baud, where the sending engine runs at full speed.
The tests use 460,800 baud with a sender up to 2 % off. The chip sends with
its own clock.

**Limits.**

- Without flow control the ring holds 63 bytes, which is 5.4 ms at 115,200
  baud. If more arrive during a stop, bytes are lost: at 64 the ring looks
  empty to the host, and the 65th takes the place of all 64 before it, the byte
  at the stop too.
- The host can reach the memory only while at least one engine is stopped
  ([host-interface.md](../../docs/host-interface.md) 3.1). So one direction
  can have breakpoints and `i2c_break` can run on the third engine. With
  breakpoints on both directions all four engines run, and the host could no
  longer set or read anything.
- With bytes waiting, the chip starts one every 10.0 to 10.4 bits, the slower
  the more the slots compare. A long stream at full rate needs the flow control
  even without a stop.
- Set the glitch filter of the four pins to 8 clocks. A spike of 17 ns can
  otherwise change a bit, as in any receiver that looks once a bit
  ([bad wires](../../docs/bad-wires.md)).
- A low pulse shorter than half a bit is noise and is ignored. If a start bit
  follows less than about 0.65 bit after the pulse began, that byte can come
  out wrong.
- 8N1 only. A break reaches the other side as a zero byte.

Tests: [test_uart_break_chip.py](../../test/test_uart_break_chip.py) through
the chip pins, with sigrok's `uart` decoder on both sides. A random test mixes
breakpoints, edits, clock errors and flow control, and predicts every stop. One of them holds a
serial line and an I2C bus at the same time and changes a byte on each. With
two Linux machines and GDB: [demos/serial-break](../../demos/serial-break/README.md).

A tester who had not opened the program wrote
[test_blind_uart_break_chip.py](../../test/test_blind_uart_break_chip.py).
