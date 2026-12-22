# ir_rc5

Philips RC-5 infrared remote control, demodulated signal, transmitter and
receiver, standard and extended (7-bit command). Sealed list #21; decoder
`ir_rc5`.

Pins and configuration: one line, active low as an infrared receiver module
gives it (0 = carrier). `rc5_tx.cham` drives engine pin 0, `rc5_rx.cham` reads
engine input 0. The crossbar can invert the output. `DIV` 0x34166 (833.4) gives
a tick of 1/16 half bit at the nominal 889 us. Set `OUT_RIGHT` 0 and `IN_RIGHT`
0. The two programs need different engines.

Host words, both directions:

| Bits | Meaning |
|---|---|
| 5:0 | Command |
| 10:6 | Address |
| 11 | Toggle bit |
| 12 | Field bit: 1, or in extended RC-5 the inverse of command bit 6 |
| 13 | Receiver: start bit, always 1 |
| 15 | Receiver: error. A bit had no edge in its middle, or a signal followed the last bit |
| 31:24 | Transmitter: how many times the frame is repeated (key held) |

Example: 0x01001163 sends address 5, command 35, toggle 0, two times.

The transmitter starts frames 64 bit times apart (113.8 ms), for a repeated
frame and for keys that are queued. The receiver times each bit from the edge
of the one before and waits for 2 bit times of silence after an error.

Tested, in [test_ir_rc5_chip.py](../../test/test_ir_rc5_chip.py), at 784 times
the nominal rate (a half bit of 1.13 us), with the clock divider scaled.
sigrok reads address, command and toggle bit of five frames in both of its
modes, and the test checks every half bit and the time between frames. The
receiver reads random frames from senders that are up to 12 % off. Negative
control: a missing edge, a frame cut short and a frame that is too long are
flagged, and sigrok sees a changed command or no frame in a corrupted waveform.

ISA features used: Manchester bits with `JMP` and delays, `WAIT ticks`, timed
waits, `ISR` as storage for the repeats.

Limits: the 36 kHz carrier is not generated. An LED needs an outside
modulator. The host changes the toggle bit for each new key press.

Source: general knowledge of Philips RC-5 and the bit time in the sigrok
decoder. No Philips document was opened in this session.
