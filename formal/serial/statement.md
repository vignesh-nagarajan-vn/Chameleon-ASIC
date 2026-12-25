# What uart_break Must Do

Written from [its README](../../programs/uart_break/README.md) alone, before the program was opened. The proofs in this folder have to show this, or say what is missing.

## The World Around the Chip

- **Sender.** 8N1: a start bit, eight data bits, the lowest first, a stop bit. Any data. The line rests high for any time between two bytes, also for none. Its clock is off by at most a stated amount from the rate that the chip is set to. Edges are clean.
- **Flow control to the sender.** Low means go. When the chip raises it, the sender may start at most 16 more bytes, the README's "a UART with a FIFO". It starts none after that until the line is low again.
- **Receiver.** It takes any byte while its own line says go. It may say stop or go at any time.
- **Host.** It clears the interrupt and writes `hold` at any time after a stop. It may set or empty a breakpoint at any time.
- **Chip.** 60 MHz. Both engines run from the start, before the first byte.

## What Has to Hold

1. **Each byte once.** The bytes that leave the chip are the bytes that came in, in the same order. None is lost, added, or changed, unless the host writes to the ring at a stop.
2. **Each byte whole.** What leaves is 8N1 at the rate that the chip is set to: every bit has its length, and the stop bit is at least one bit long.
3. **A stop is quiet.** From a stop until the host lets go, no byte starts, and the line to the receiver rests high.
4. **It goes on.** A byte that waits leaves, if the host lets go of every stop and the receiver says go.
5. **The ring never overflows.** Under the flow control above, at most 63 bytes wait. So `head = tail` always means empty.
6. **No bad moment.** The sending engine reads a place of the ring only after the receiving engine has finished writing it, and the receiving engine writes a place only after the byte in it has gone out.
7. **It says stop in time, and go again.** The line to the sender goes high while there is room for the 16 bytes. It goes low again when the ring has room.
8. **The receiver's stop holds.** After the receiver says stop, no new byte starts, but for one that has begun.

## The Clock Tolerance

The README says up to 468,750 baud, and that a sender 2 % off works at 460,800 baud. The proof has to give the exact limit for both signs, for the rates that the README and the demo name, and show on the golden model that one step more fails.

## The Limits That the README Names

These are not faults: without flow control more than 63 bytes are lost; a low pulse of less than half a bit is ignored; the chip starts a byte every 10.0 to 10.4 bits, so a long stream needs flow control even without a stop.
