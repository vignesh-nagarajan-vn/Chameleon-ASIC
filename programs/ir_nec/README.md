# ir_nec

NEC infrared remote frame (demodulated), transmitter and receiver. Sealed list #10; decoder `ir_nec`.

Pins and configuration: the line idles high and a mark is low, as an IR receiver module gives it. `nec_tx.cham` drives engine pin 0. `nec_rx.cham` reads engine input 0. Both use `OUT_RIGHT = 1`, `IN_RIGHT = 1` and one tick of T / 16, with T = 562.5 us: `DIV` = 527.34375 slots (`0x020F58`) at 60 MHz.

Host words, transmitter: bits 15:0 are the address field as sent (address, then inverted address, or a 16-bit extended address), 23:16 the command, 31:24 the number of repeat codes after the frame. The engine makes the inverted command. `0x0108FB04` is address `04`, command `08` and one repeat code. Frames and repeat codes start 108 ms apart, whatever the data, as long as the next word is in the FIFO.

Host words, receiver: bits 15:0 address field, 23:16 command, 31:24 status.

| Status | Meaning |
|---|---|
| `0x00` | Frame |
| `0x80` | Frame whose inverted command does not match |
| `0x01` | Repeat code, other bits 0 |
| `0x40` | Timing error after a leader mark, or a signal after bit 32, other bits 0 |

The receiver does not judge the inverted address, because the extended form has none. The host compares the two bytes if it wants to. Marks shorter than 12 T outside a frame are noise and give no word. The word of a frame comes 4 T (2.25 ms) after its last mark, when it is certain that no 33rd bit follows (FV-75).

Tested: at 500 times the nominal rate (`DIV` 270), with the sample rate given to sigrok scaled the same way. Every mark and space of the transmitter is within 5 clocks (0.07 T) of the standard, and starts are 192 T apart for the shortest and the longest frame. The receiver reads senders 5% fast and 5% slow with marks 0.2 T too long or too short, a repeat code, and a frame after noise. sigrok's `ir_nec` checks every address, command, inverse and repeat code. Negative controls: a wrong inverted command, a frame that breaks off, and a transmitted bit made longer. All in [test_ir_nec_chip.py](../../test/test_ir_nec_chip.py). [test_cross_ir_nec_length_chip.py](../../test/test_cross_ir_nec_length_chip.py) plays frames of 33, 42 and 48 bits, and transmitters with a 400 and a 500 kHz resonator. It also makes every mark half a T shorter or longer, as an infrared receiver module may do (FV-82, fixed).

ISA features used: `wait ticks`, timed waits as pulse-width windows, `mov` invert, a gap counter that subtracts the length of each bit.

Limits: no 38 kHz carrier, only the demodulated line. The chip tests do not run at the nominal rate, because one frame takes 108 ms. One frame ran [at the real rate](../../docs/real-rate.md) outside them. A repeat count is fixed when the frame is queued. The receiver drops a word and sets `RX_OVERFLOW` if the host leaves two unread.

Decoder note: after a repeat code the `ir_nec` decoder assigns `self.samplenum`. libsigrokdecode allows this. pysigrok 0.4.2 has a read-only property and raises. The test gives the decoder class a settable property with the behavior of the C library. The decoder's code is unchanged.

Source: general knowledge of the NEC frame, when the program was written. On 2026-12-27 it was compared with NEC's [uPD6121 and uPD6122 data sheet](https://archive.org/details/manuallib-id-2635203) (U10114EJ6V0DS00), sections 1, 2 and 4: every time agrees, and the check for a 33rd bit comes from there. The sigrok decoder was read for its options and output format, and its time constants agree with the ones used here.
