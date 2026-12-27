# caliper

The 24-bit data port of cheap digital calipers, dial indicators and
micrometers, both sides: the instrument (`caliper.cham`) and a reader
(`caliper_reader.cham`). Sealed list #17; decoder `caliper`. Engine only.

There is no maker's standard for this port. The format and the times come from
published measurements of real instruments: 24 clocks in six groups of four,
about 8.5 ms per packet, at most 605 us between bits, about 108 ms of quiet
time, CLK high when idle, data read at the rising edge of CLK, LSB first.

| Bits | Meaning |
|---|---|
| 19:0 | Magnitude in 1/100 mm, or in 1/2000 inch |
| 20 | Sign, 1 = negative |
| 22:21 | Not used |
| 23 | Unit, 1 = inch |

## Caliper

CLK on engine pin 0 and DATA on engine pin 1 (`uo_out[1:0]` on engine 0).
`OUT_RIGHT` 1, `PULL_BITS` 32, `SIDE_BASE` 0, `OUT_BASE` 1, `DIV` 0xFF00 (one
tick is 17 us).

Host word: bits 23:0 are the packet. Bits 31:24 are the quiet time after it in
units of 256 ticks (4.35 ms); 25 gives 109 ms. The last word repeats until the
host queues a new one, as a caliper repeats its reading. Every queued word is
sent at least once. Example: -12.34 mm is `25 << 24 | 1 << 20 | 1234`.

## Reader

CLK on engine input 0 and DATA on engine input 1 (`ui_in[1:0]`). `IN_RIGHT` 1,
`IN_BASE` 1, `DIV` 0xFF00. A packet must have quiet time of 2 ms before and
after it.

| RX word | Meaning |
|---|---|
| `0x00pppppp` | The 24 bits |
| `0xFFFFFFrr` | CLK stopped after n bits: n = 23 - (`~word` & 0xFFFF) |
| `0xFFFF0000` | More than 24 clocks |

## Tested

At 200 times the nominal rate: `DIV` is 200 times smaller (0x146), and the
sample rate given to sigrok is 200 times lower. At the real rate a packet and
its quiet time take 116 ms, so only one ran
[at the real rate](../../docs/real-rate.md), outside the chip tests. In
[test_caliper_chip.py](../../test/test_caliper_chip.py):

- caliper: random readings in mm and inch, one negative, a repeat, clock and
  data times, and one full quiet time of 109 ms. Sigrok reads the values;
- reader: a start in the middle of a packet, five packets with four different
  clock speeds, DATA wrong between the bits. Sigrok reads the same waveform;
- negative: a flipped sign bit, a lost clock (both directions), 25 clocks, and
  a good packet after each error.

ISA features used: `wait ticks`, timed waits, `pull noblock` with a copy of
the word in `ISR`.

## Limits

- Real instruments have 1.5 V levels. The chip needs a level shifter. If it
  inverts, set the `inv` bit of the route for the caliper side. The reader
  needs lines that are not inverted.
- The other caliper format (two groups of 23 bits at 77 kHz) is not covered.
- The reader takes a sample every 17 us. For a faster instrument, use a
  smaller `DIV`; the 2 ms limit becomes shorter with it.

Source: no specification exists that we know of. The format comes from the pages
of two GitHub projects, dave-herbert/DialIndicator and
thisisdibbo/DialIndicatorReader. The packet and quiet times also come from a
NerdKits forum thread. All were opened in this session. The time of a single bit
(272 us) is our own choice: it fits 605 us between groups and 8.5 ms per packet.
