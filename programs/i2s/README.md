# i2s

Philips I2S audio bus, controller and target, both full duplex. Sealed list
#11; decoder `i2s`. Engine only, no lane.

| Program | Role |
| --- | --- |
| `i2s_controller.cham` | Drives SCK, WS and SD, and samples a second data line |
| `i2s_target.cham` | Takes SCK and WS from outside, receives SD and sends its own data line |

Pins and configuration:

- Controller: SCK on engine pin 0, WS on 1, SD out on 2, SD in on the input
  at `IN_BASE`. `SIDE_BASE` 0, `OUT_BASE` 2, both shift directions left. One
  tick is a quarter of an SCK period, so `DIV` = 60 MHz / (16 x SCK).
- Target: SCK on input 0, WS on 1, SD in on 2, SD out on engine pin 0.
  `OUT_BASE` 0, `IN_BASE` 2, both shift directions left, `DIV` 1.0.

Host words: the controller's first word is the bits per channel minus 3 (0 to
29, so 3 to 32 bits). After it, and always for the target, there is one word
per channel, left first, MSB in bit 31. The unused low bits must be 0.
Example for 16 bits: `13, 0x80010000, 0x7FFE0000`. RX words are one per
channel, left first, right aligned. The target finds the word length from WS.

The bus never waits for the host. SCK starts with the first left word and then
runs without a gap. If the left word of a frame is missing, the whole frame is
sent as zeros, and no right word is taken. A late right word swaps the channels.

Tested, in [test_i2s_chip.py](../../test/test_i2s_chip.py):

- controller at 48 kHz with 16 bits (SCK 1.536 MHz), with a host pause of two
  frames, and at 12 kHz with 24 bits in both directions;
- target in both directions at SCK 384 kHz with 16 bits and one missing frame,
  and at 1.024 MHz with 32 bits; receive only at 1.536 MHz;
- sigrok's `i2s` decoder reads every word the chip sends. The test also checks
  the SCK period, high and low times of at least 0.35 T, that WS and SD move
  only when SCK falls, and that the target's data is valid within 0.3 T of
  that edge;
- negative control: a flipped bit changes that word only, and a missing SCK
  pulse gives the decoder's word length warning.

ISA features used: side-set for SCK and WS, `pull noblock` with `jmp osre` for
silence, `WAIT pin`.

Limits:

- The FIFO holds one stereo frame. At 48 kHz a 5 MHz SPI host has time to
  write the frames, or to read them, but not both.
- If the host does not read, received words are dropped and `RX_OVERFLOW` is
  set. Left and right must then be found again by restarting the engine.
- The right word must reach the FIFO within half a frame of the left one.
- The target's data moves up to 13 clocks (217 ns) after SCK falls. That meets
  the 0.8 T output delay of the specification up to an SCK of 1.38 MHz.
- The target samples SD and then WS after SCK rises. A sender whose data moves on
  the falling edge gives them enough time. The specification also allows a sender
  that works from the rising edge. Then WS and SD must hold for 200 ns after it,
  or for 67 ns with a glitch filter of 8 clocks on both
  (`chip_i2s_target_leading_edge`).
- With slots longer than 32 bits the target keeps the last 32 bits, not the
  first.

Source: the Philips I2S bus specification. The framing and the timing limits
(0.35 T, 0.8 T) are from general knowledge of it. A second reader compared this
README with [NXP UM11732](https://www.nxp.com/docs/en/user-manual/UM11732.pdf) on
2026-12-23. On 2026-12-26 that link was dead and no other copy could be opened,
so the programs themselves were not compared with it.

**What the host has to do, and by when.** Write the left and the right word of a frame
together. The right word has to be in the FIFO half a frame after the left one was
taken: 10.4 us for 16 bits at 48 kHz, and 31 us for the target at 1.024 MHz with 32
bits. If it is late, zeros go out in its place, and it is then sent as the left word of
the next frame. Left and right stay swapped from then on, and nothing tells the host. To
repair it, stop the engine, clear its FIFO and start it again. This holds for both
programs. Found by [formal/ontime](../../formal/ontime/README.md#what-it-found).
