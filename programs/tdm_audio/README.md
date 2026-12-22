# tdm_audio

Time-division multiplexed (TDM) audio, two roles: the controller, which makes
BCLK and FS, and the target, which follows them. Both send and receive at the
same time. Sealed list #15; decoder `tdm_audio`. Engine only, no lane.

TDM has no single standard. The programs use the framing that is often
called DSP mode A: MSB first, data and FS change when BCLK falls and are sampled
when it rises, and FS is high for one bit clock, the one before the first bit
of slot 0.

Pins and configuration (`OUT_RIGHT` 0 and `IN_RIGHT` 0 for both):

| Program | Pins | Registers |
|---|---|---|
| `tdm_controller.cham` | BCLK 0, FS 1, DOUT 2, DIN input 3 | `OUT_BASE` 2, `IN_BASE` 3, `SIDE_BASE` 0, `DIV` = 60 MHz / (16 x BCLK) |
| `tdm_target.cham` | BCLK input 0, FS input 1, DIN input 2, DOUT 3 | `OUT_BASE` 3, `IN_BASE` 2, `DIV` 0x100 |

Host words: 32 bits of the frame, first bit in bit 31, in both directions. For
16-bit slots, 0x12345678 is 0x1234 in slot 0 and 0x5678 in slot 1. The slot
width is up to the host: 8, 16 and 32 bits all fit.

Frame length: 1 to 65536 words. The host writes the number of words minus 1
into bits 15:0 of the `set y` instruction at label `frame` before the start.
The file has 3 there: a 128-bit frame, eight slots of 16 bits.

BCLK never stops. A TX word that is not there in time is sent as 0. An RX word
that finds the FIFO full is dropped, and the engine's RX_OVERFLOW bit is set.
Queue two TX words before the start. Then the host moves one word each way per
32 bit clocks. The FIFOs hold two words, so an interrupt on FS is a good pace.

The target checks FS at the last bit of each frame. If FS is not there, it
waits for the next FS and starts again.

Tested, in [test_tdm_audio_chip.py](../../test/test_tdm_audio_chip.py):

- controller, eight 16-bit slots at 8 kHz (BCLK 1.024 MHz): three random
  frames each way without a gap;
- controller, two 32-bit slots at 48 kHz (BCLK 3.072 MHz), with a host that
  stops feeding: the clock goes on and later words start in a new slot;
- BCLK period, duty cycle, FS length and spacing, and that data moves only at
  the falling edge;
- target, eight 16-bit slots at 8 kHz each way, and 32-bit frames at 48 kHz
  (BCLK 1.536 MHz) with a bit clock lost on purpose;
- sigrok reads the values of every slot;
- negative control: a flipped bit changes one slot, and FS one bit late
  changes the frame.

ISA features used: two side-set pins, non-blocking `PULL` and `PUSH`, `WAIT`.

Limits:

- The controller goes up to BCLK 3.75 MHz (4 ticks for each bit). Eight 16-bit
  slots at 48 kHz need 6.144 MHz and do not fit.
- The target drives DOUT 150 to 220 ns after BCLK falls. It is tested up to
  1.536 MHz.
- A missing TX word shifts the host's later words to later slots. After an
  underrun, the host stops and starts the program to get back to slot 0.
- Not built: left-justified framing without the one-bit delay, and FS that
  stays high for a whole slot.
- `DIV` is fractional, so BCLK has up to 67 ns of jitter unless `DIV` is a
  whole number.

Source: general knowledge of the DSP mode A framing of audio codecs. No datasheet
was opened. The decoder was read for its options and output, and it starts slot
0 at the bit after FS, which is this framing.
