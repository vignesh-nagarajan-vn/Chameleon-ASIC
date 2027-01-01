# lin

LIN bus (ISO 17987), commander and responder. Sealed list #19; decoder `lin`
on `uart`. Engine only, no lane.

One program, `lin_node.cham`, holds both tasks, as the standard divides a
node: the commander task sends the header (break, delimiter, sync, protected
ID), and the responder task sends or receives the data and the checksum. A
node that never gets a header word from the host is a pure responder. The
responder answers from the SRAM, without the host in the loop.

Pins and configuration: TXD on engine pin 0, RXD on input 0, for a LIN
transceiver. `OUT_BASE` 0, `IN_BASE` 0, both shift directions right. One tick
is 1/64 bit: `DIV` = 60 MHz / (256 x baud rate), 12.2 for 19.2 kbit/s.

Host words:

- Response table, 64 words at `0x300`, one per frame ID, 0 to ignore it. Bits
  7:0 protected ID, 11:8 data bytes (1 to 8), 12 this node sends the data, 13
  classic checksum (IDs 0x3C and 0x3D, and LIN 1.x), 25:16 buffer address.
  Write all 64 words before the start.
- Buffers hold one byte per word, for data to send and data received.
- TX FIFO: a protected ID. The node sends its header, then does what the table
  says for that ID.
- RX FIFO: one word after each frame in the table. Bits 7:0 protected ID, 11:8
  result: 0 done, 1 no or incomplete response, 2 checksum, 3 framing, 4 bit
  error while sending, 5 ID parity, 6 bad sync field or a header that stops
  before the ID.

Example: ID 0x11 has protected ID 0x11. The table word `0x03401411` at `0x311`
sends the 4 bytes at `0x340`. The TX word `0x11` then starts the frame.

Tested at 230.4 kbit/s, 12 times the nominal 19.2 kbit/s, in
[test_lin_chip.py](../../test/test_lin_chip.py). The second node on the wire is
written in the test and shares no code with the program. Its bit rate is 1.5%
off in each direction.

- Commander: two headers queued together, data from the chip, data from the
  other node, a frame nobody answers, and a diagnostic frame. The break is at
  least 13 bits and the delimiter at least 1. The program makes it 1.13 bits, so
  that it is still a whole bit when the wire rises slowly.
- Responder: sends data, receives data, leaves another ID alone, and follows a
  new break that cuts a response short.
- sigrok's `lin` decoder gives the ID, its parity, the data and the checksum of
  every frame.
- Negative control: bad checksum, ID parity, sync field and stop bit, and a bit
  of the chip's response pulled low by the other node. The chip reports each
  one, and sigrok reports the first three. A flipped bit in a good recording
  gives sigrok's "Checksum invalid".

ISA features used: `LD` and `ST` for the table, the buffers and four variables,
`WAIT` with timeout, `CALL`.

Limits:

- The responder uses its own clock. It checks the sync field but does not
  measure the bit rate from it.
- A response counts as missing when no byte starts for 36 bits. The standard
  limits the whole frame, not the gap between bytes.
- While the node sends a response, a new break is seen only if 11 bits of it
  are left after the byte that hit it.
- After a break, a new break in place of the sync field starts the header again.
  A low of 9.5 to 11 bits there is dropped without a word.
- Wake-up signals, sleep and schedule tables are for the host.
- The host must not change a buffer while its frame
  is on the bus.

Source: general knowledge of ISO 17987 and LIN 2.x for the frame, the ID parity,
the checksums and the time limits. The rules for the break (2.3.1.1, 2.3.1.2 and
2.5.2.1) were read later in the LIN Specification Package 2.2A.

**What the host has to do, and by when.** Copy the data of a received frame out of its
buffer before the same ID comes again. The next frame with that ID is stored in the same
buffer. Its first byte is there about 44 bit times or more after the report (break,
delimiter, sync, ID and one byte), 2.3 ms at 19.2 kbit/s. The schedule of the commander
may leave more time. If the host reads later, it gets bytes of two frames, with the
report of a good one, and nothing tells it. Found by
[formal/ontime](../../formal/ontime/README.md#what-it-found).
