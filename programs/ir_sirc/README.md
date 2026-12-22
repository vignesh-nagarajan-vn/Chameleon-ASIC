# ir_sirc

Sony SIRC infrared remote control frame, demodulated: transmitter and
receiver. Sealed list #27; decoder `ir_sirc`. Engine only, no lane.

| Program | Role |
| --- | --- |
| `ir_sirc_tx.cham` | Sends 12, 15 or 20 bits, with up to 127 repeats every 45 ms |
| `ir_sirc_rx.cham` | Receives all three lengths and says which one came |

Pins and configuration: the transmitter drives engine pin 0, the receiver
reads input 0. The signal is as an IR receiver module gives it: idle 1, mark 0.
For the other polarity, set the invert bit of the crossbar route. All bases 0,
both shift directions right. One tick is T/16 with T = 600 us, so `DIV` = 562.5
(`0x23280`) at the nominal rate.

Host words, with the first bit on the line in bit 0 (7 command bits, then the
address):

- TX: 19:0 the bits, 24:20 their number minus 1, 31:25 repeats. Example:
  command 0x15, address 1, 12 bits, sent three times in total: `0x04B00095`.
- RX: 19:0 the bits, 28:24 their number. Bit 31 marks an error: a frame of
  another length, or a mark that is neither a 0 nor a 1 (then the rest is 0).

Tested at 200 times the nominal rate (T = 3 us; the clock divider and the
sample rate given to the decoder are scaled by the same factor), in
[test_ir_sirc_chip.py](../../test/test_ir_sirc_chip.py):

- transmitter: the three lengths queued together, the first with a repeat.
  Every mark and space is within 5% of T, and frames start 75 T (45 ms) apart
  whatever they contain;
- receiver: the three lengths with edges moved by 0.2 T in both directions and
  a sender clock 5% off;
- sigrok's `ir_sirc` decoder gives the command, address and extended bits of
  every frame;
- negative control: a frame of 11 bits, one of 21 bits and a mark of 3.4 T. The
  chip and sigrok report each one. A noise pulse and a mark of 7 T give no
  word, and the next good frame arrives.

ISA features used: `WAIT` with timeout to measure marks and spaces, `ST` and
`LD` for the time left in a frame.

Limits:

- The 40 kHz carrier is not generated. An IR LED needs a modulator outside the
  chip or a second engine.
- The receiver reports repeats as separate frames.
- A receiver whose host does not read drops words and sets `RX_OVERFLOW`.

Source: no Sony document was opened in this session. The format and times are
from general knowledge. The sigrok decoder, read for its options and output,
has the same 2400, 1200 and 600 us.
