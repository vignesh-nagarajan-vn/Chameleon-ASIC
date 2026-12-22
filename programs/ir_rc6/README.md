# ir_rc6

Philips RC-6 infrared remote control frame, demodulated: transmitter and
receiver. Sealed list #35; decoder `ir_rc6`. Engine only, no lane.

| Program | Role |
| --- | --- |
| `ir_rc6_tx.cham` | Sends mode 0 (16 bits) or any other mode with 1 to 32 bits, with repeats every 106.7 ms |
| `ir_rc6_rx.cham` | Receives every mode with up to 32 bits after the toggle bit |

Pins and configuration: the transmitter drives engine pin 0, the receiver
reads input 0. The signal is as an IR receiver module gives it: idle 1, mark 0.
For the other polarity, set the invert bit of the crossbar route. All bases 0,
both shift directions left. One tick is t/8 with t = 444.4 us (16 periods of 36
kHz), so `DIV` = 833.33 (`0x34155`) at the nominal rate.

Host words:

- TX, two words per message. First: 31 always 1 (the start bit), 30:28 mode, 27
  toggle, 26:22 number of data bits minus 1, 21:14 repeats, 13:0 zero. Second:
  the data, first bit in bit 31. Example: mode 0, toggle 1, address 0xA5,
  command 0x3C: `0x8BC00000, 0xA53C0000`.
- RX, two words per frame. First: the data, last bit in bit 0. Second: 0
  toggle, 3:1 mode, 13:8 number of data bits, 15 error (a bit without its
  middle edge, more than 32 bits, a start bit of 0, or a mode 0 frame that does
  not have 16 bits).

Tested at 400 times the nominal rate (t = 1.11 us; the clock divider and the
sample rate given to the decoder are scaled by the same factor), in
[test_ir_rc6_chip.py](../../test/test_ir_rc6_chip.py):

- transmitter: a mode 0 message with a repeat, and a 32-bit mode 6A message
  queued behind it. Every mark and space is within 0.08 t, frames start 240 t
  apart and at least 6 t are free of signal between them;
- receiver: modes 0 and 6A, both toggle values, 16, 24 and 32 bits, with edges
  moved by 0.2 t in both directions and a sender clock up to 4% off;
- sigrok's `ir_rc6` decoder gives the mode, toggle, address and data of every
  frame;
- negative control: a frame of 15 bits and a mark of 4 t inside the data. The
  chip flags both, and sigrok does not give the frame's values. A leader of 3 t
  gives no word, a flipped bit changes the decoded value, and the next good
  frame arrives.

ISA features used: `WAIT` with timeout on each middle edge, `CALL`, `LD` and
`ST` for the repeat count and the data, `WAIT ticks` for the frame period.

Limits:

- The 36 kHz carrier is not generated. An IR LED needs a modulator outside the
  chip or a second engine.
- Mode 6A messages longer than 32 bits are flagged as errors by the receiver
  and cannot be sent.
- A longer interval than 106.7 ms between frames is up to the host.
- If the host does not read, the receiver waits with a full FIFO and misses
  frames. The two words of a frame always stay together.

Source: no Philips document was opened in this session. The format and times
are from general knowledge. The sigrok decoder, read for its options and
output, has the same bit time of 0.889 ms.
