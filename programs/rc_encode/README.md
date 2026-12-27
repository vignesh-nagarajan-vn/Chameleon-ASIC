# rc_encode

PT2262-style remote control encoder and decoder. Sealed list #4; decoder
`rc_encode`.

| Program | Pins | Tick | `DIV` for a 350 us short pulse |
|---|---|---|---|
| `rc_encode_tx` | output 0: data | one short pulse | 5250 slots, `0x148200` |
| `rc_encode_rx` | input 0: demodulated signal | 1/8 of a short pulse | 656.25 slots, `0x29040` |

Other settings are at their reset values. The short pulse is 4 oscillator
periods of the original part; its resistor sets the rate.

Host word, both directions: 24 pulses, bit 0 first, 0 short and 1 long. A
tri-state code bit is two pulses: "0" is `00`, "1" is `11`, "f" is `10`
(short first). Example: twelve times "f" is `0xAAAAAA`. A word of 24 plain
bits is an xx1527-style code.

The encoder sends every word four times, as one code frame of a PT2262. The
decoder gives a word only when a gap came before it, 24 pulses followed and
its sync bit was complete. It gives every repetition.

Tested in [test_rc_encode_chip.py](../../test/test_rc_encode_chip.py): a
tri-state and a plain code queued together, with the width of every pulse
checked; reception from an encoder 15% fast and 15% slow; a word with one
pulse missing and one cut off, which must give nothing. The negative control
makes one pulse long. The tests run 656 times faster than real time.

ISA features used: `mov osr, isr` to repeat a word, timed waits for the gap.

Limits: a PT2272 acts only on two equal words in a row. The host does that
comparison. One code word also ran
[at the real rate](../../docs/real-rate.md), outside the chip tests.

Sources: the Princeton PT2262 datasheet, V4.0, 07.2011. In the copy that was
read the waveform page is a picture, so the pulse widths (4 and 12 oscillator
periods, bit 32, sync bit 128, four words per frame) come from a search
extract of it and from the sigrok decoder.
