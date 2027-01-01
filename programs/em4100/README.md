# em4100

EM4100 (EM4102, H4100) read-only RFID tag, the demodulated Manchester signal,
tag and reader. Sealed list #37; decoder `em4100`.

Pins and configuration: one line. A 1 is high then low, a 0 is low then high,
the default (`active-high`) of the sigrok decoder. `em4100_tag.cham` drives
engine pin 0, `em4100_reader.cham` reads engine input 0. Set `OUT_RIGHT` 0 and
`IN_RIGHT` 0. `DIV` for a 125 kHz field:

| Field clocks per bit | Bit | Tag `DIV` | Reader `DIV` |
|---|---|---|---|
| 64 | 512 us | 240.0 | 120.0 |
| 32 | 256 us | 120.0 | 60.0 |
| 16 | 128 us | 60.0 | 30.0 |

Tag, host words, two per tag: the version or customer code in bits 7:0, then
the 32 data bits. The engine computes the row and column parities, builds the
64-bit frame in memory and repeats it without a gap. A new pair of words
replaces the tag at the end of a frame.

Reader, host words, two per frame: bits 7:0 of the first word are the version
or customer code and bits 15:8 are 0 for a good frame. Bit 15 is a row parity
error, bits 12:9 the columns with an error (bit 12 the first), bit 8 a wrong
stop bit. The second word is the 32 data bits. The tag number 0x5A1234C0DE is
`0x5A, 0x1234C0DE` in both directions. A frame with a missing edge is dropped.

Tested, in [test_em4100_chip.py](../../test/test_em4100_chip.py), with the clock
divider scaled: the tag at 240 times, the reader at 120 times the rate of 64
field clocks per bit. sigrok reads three tag numbers from the tag, and the test
checks every half bit of three frames. The reader reads tags that start in the
middle of a frame, at bit rates 5 % off, among them all zeros and all ones. It
also reads a signal in which one level is up to 75 us longer than the other
(FV-83, `cross_em4100_reader_uneven`). A real card reader makes such a signal.
Negative control: the reader flags a flipped data bit, column bit and stop bit
and drops a frame with a missing edge; sigrok reports the parity errors of a
flipped bit and gives no tag.

ISA features used: `LD` and `ST` for the frame, the column parities and the
parity table, `CALL` two levels deep, the carry as a loop marker, timed waits.

Limits: only the demodulated signal. The field, the load modulation and the
demodulator are outside, and biphase and PSK tags are not covered. The reader
cannot read an inverted signal. Every frame is reported, so the host drops the
repeats. If the host does not read, the reader stops and then searches again.

Source: general knowledge of the EM4100 frame, and the polarity and options of
the sigrok decoder. No EM Microelectronic data sheet was opened in this
session.

**What the host has to do, and by when.** Write the two words of a new tag together. The
program takes the first one at the end of a frame, and the second has to be there 30
ticks later: 0.48 ms at 64 field clocks per bit, 0.24 ms at 32 and 0.12 ms at 16. If it
is late, the line stays high until it comes, and nothing tells the host. With both words
in time there is still one high level of 11 half bits when the tag changes, while the
program computes the new frame. Only the same tag repeats without a gap. Found by
[formal/ontime](../../formal/ontime/README.md#what-it-found).
