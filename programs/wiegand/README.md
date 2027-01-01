# wiegand

Wiegand access-control interface, card reader and controller. Sealed list #22;
decoder `wiegand`.

- `wiegand_reader` sends frames. It computes the two parity bits of the 26-bit
  and 34-bit card formats, or sends 1 to 32 bits as they are.
- `wiegand_controller` receives frames of 1 to 64 bits, and reports both lines
  low at once and a line that stays low.

Pins: DATA0 on engine pin or input 0, DATA1 on 1. Both idle high. The reader
drives them push-pull. For open-drain lines, set `od` in the crossbar route.

Configuration: the reader has `OUT_RIGHT` 0 and a 20 us tick (`DIV` 0x12C00).
The controller has `IN_RIGHT` 0 and a 10 us tick (`DIV` 0x9600).

Timing at the nominal rate: 60 us pulses, one bit each 1 ms, at least 30 ms
between frames. The controller accepts pulses of 20 us or more and intervals of
200 us to 20 ms. It ends a frame after 25 ms without a pulse.

Host words to the reader, two for each frame:

1. Bits 7:0 are 2 (n - 1). Bit 8 = 1 adds the parities: even over the first n
   data bits, odd over the next n. n is 12 for the 26-bit format and 16 for 34
   bits. With bit 8 = 0 the frame is n bits as they are.
2. The data, first bit sent in bit 31.

Example: facility 118, card 1603 is `0x116`, `0x76064300`.

The controller pushes three words for each frame: the first 32 bits if the
frame has 32 or more, else 0; the other bits; and the count with an error flag
in bit 15. The last bit received is in bit 0. The host checks the parities.

Tested: at 100 times the nominal rate, with the dividers and the sample rate of
the decoder scaled together, in
[test_wiegand_chip.py](../../test/test_wiegand_chip.py): 26-bit, 34-bit and raw
frames queued together, every pulse width, interval and gap, the controller at
the ends of its timing range, both error cases and the recovery after them. The
negative control moves one pulse to the other line and puts one pulse on both.
One card also ran [at the real rate](../../docs/real-rate.md), outside the chip tests.

ISA features used: pattern waits with timeouts, `ST` and `LD`.

Limits: both lines low is seen only when it lasts 50 us or more. The controller
does not send the LED and beeper signals; those are plain outputs.

Source: general knowledge of the Wiegand interface, the open 26-bit format and
the SIA timing range. No standard was opened in this session. The sigrok
decoder was read for its channels, options and output.

**What the host has to do, and by when.** A frame gives three words, and the FIFO holds
two. The first two come 25 ms after the last pulse of a frame, and the next frame may
begin 30 ms after it. So the host has to read at least one word within 5 ms after the
first one came. If it is late, the controller stands still and misses the first bits of
the next frame. The count of that frame is too small, and its error bit is 0. So compare
the count with the format that you expect. Found by
[formal/ontime](../../formal/ontime/README.md#what-it-found).
