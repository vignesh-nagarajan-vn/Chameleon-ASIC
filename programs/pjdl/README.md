# pjdl

PJDL v5.0 (Padded Jittering Data Link), the single-wire link of PJON: sender
and receiver, each with the synchronous response. Sealed list #28; decoder
`pjdl`. Written from the PJDL v5.0 specification.

Both programs use engine pin 0 and engine input 0 on the bus, which has a
pull-down. A node drives the bus only while it sends. One tick is 1/16 of a
data bit. `OUT_RIGHT` 1, `IN_RIGHT` 1, `OUT_BASE` 0, `IN_BASE` 0. The sender
also needs `AUTOPULL` 1.

| Mode | Data bit | Padding bit | `DIV` |
|---|---|---|---|
| 4 | 26 us | 65 us | 0x1860 |
| 3 | 28 us | 70 us | 0x1A40 |
| 1 | 44 us | 110 us | 0x2940 |

## Sender: pjdl_send.cham

TX words of a frame:

1. Bits 15:0: how many ticks the bus must be low first. This is one byte (a
   padding bit and 9 data bits), the latency and a small random time that the
   host picks. Bits 31:16: preamble length in ticks, 0 for none, else 6 or
   more.
2. Bits 15:0: bytes - 1. Bits 31:16: how often to keep the bus busy and look
   for a response, one data bit each time. 0 if none is wanted.
3. The bytes, 4 per word, first byte in bits 7:0.

RX word: `0x200` sent without a response, `0x100` no response, else the
response byte (6 is PJON's ACK).

Example, one byte 0xA6 in mode 4 with no response:
`0x000000C1`, `0x00000000`, `0x000000A6`.

## Receiver: pjdl_receive.cham

RX words: each data byte in bits 7:0, then one word that ends the frame.

| Word | Meaning |
|---|---|
| `0x200` | End of frame |
| `0x201` | End of frame, and the sender waits for a response |
| `0x202` | Synchronization lost in the frame |
| `0x203` | After `0x201`: the sender gave up first |

TX word: the response byte, at any time after the first byte of the frame. An
answer that comes too late is dropped at the next frame.

## Tested

In [test_pjdl_chip.py](../../test/test_pjdl_chip.py):

- Mode 4 at the real rate: a frame and its response between the two engines.
  The response starts within the 5 us latency.
- At 16.25 times the nominal rate, with the divider and the decoder's sample
  rate scaled by the same factor: the sender in modes 4 and 1 on a busy bus,
  with frames queued together, a preamble, an answer and no answer. The
  receiver in mode 4 with bit times at both ends of the tolerance, a preamble
  of 1500 us, an early, a late and a missing answer.
- Every edge of a sent frame, the carrier sense time and the keep-busy
  pulses, measured on the pins. No clock where two nodes drive.
- sigrok reads the same bytes, frame starts and responses.
- Negative control: a missing low bit after a pad, a pad of 90 us in the frame
  initializer and a flipped data bit. The next good frame arrives.

Tested a second time by a session that had not read the programs, in
[test_cross_pjdl_chip.py](../../test/test_cross_pjdl_chip.py), from the same
specification: the sender in modes 3 and 4, the receiver at each end of the
tolerances and with a sender 1.8 % fast for 16 bytes (FV-25, fixed: it fell
behind a fast sender and lost the frame).

ISA features used: `CALL`, timed waits for carrier sense and tolerances,
`ST` and `LD` for scratch, and the TX FIFO flag.

## Limits

- Mode 2 is not built: its padding bit is not 2.5 data bits.
- Mode 3 is tested for the sender only, by its edges. sigrok expects an 88 us
  padding bit there, and the v5.0 specification says 70 us.
- sigrok loses the first padding bit when a preamble comes before it, so the
  preamble is checked by its edges only.
- The host picks the random part of the carrier sense time and counts
  retries. The sender does not detect a collision.
- The receiver does not parse PJON packets. The host decides if a frame is for
  it and whether to answer.
- A data byte is dropped if the host leaves the RX FIFO full. The end word is
  not.

Source: PJDL specification v5.0, opened in this session, and parts of the
PJON SoftwareBitBang code for the response sequence. The sigrok decoder's
source was read for its options, tolerances and output.

**What the host has to do, and by when.** Two things, both for the receiver. First, an
answer is dropped only if it is there before the initializer of the next frame ends. An
answer that is written later goes out as the answer to that next frame. The host has as
long as the sender waits, for `pjdl_send` one data bit (26 us in mode 4) for each look
that its second word asks for. Write no answer after `0x203`, or after the first byte of
a new frame. Second, read every RX word within 197 ticks (0.32 ms in mode 4) after it
came. If two words wait, the program stands still at the end word, and misses that the
sender has given up. It then takes the next frame for the old sender, and drives its
answer into that frame, so that two nodes drive the wire. Nothing tells the host in
either case. Found by [formal/ontime](../../formal/ontime/README.md#what-it-found).
