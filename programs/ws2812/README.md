# ws2812

WS2812 / WS2812B ("NeoPixel") LED data at 800 kbit/s, with no lane: the
engine shapes every bit with side-set and delays, the way a PIO program
would. Added after the RTL freeze, as part of the blind protocol challenge.

Bit timing at a 125 ns tick: a 0 is 375 ns high and 875 ns low, a 1 is
875 ns high and 375 ns low. Both are inside the WS2812B windows
(T0H 400 ns, T1H 800 ns, each +-150 ns). The fractional divider gives ticks
of 7 or 8 clocks, so each edge moves by at most one 16.7 ns clock.

Setup of `ws2812.cham`: `DIV = 0x1E0`, `OUT_RIGHT = 0`, `AUTOPULL = 1`,
`PULL_BITS = 32` and `SIDE_BASE` at the data pin. Each TX word holds 4 bytes in
GRB order, first byte in 31:24, so 3 words are 4 LEDs. The line rests low while
the TX FIFO is empty, which ends the frame after the reset time.

The chip test `test/test_ws2812_chip.py` sends four LEDs, decodes the line by
pulse width, and checks every high time and bit period against the
datasheet windows.

## ws2812_framebuffer.cham (v1.4)

The same bit shapes, played from a table in program memory with `LD`
instead of from the TX FIFO. The engine refreshes the LEDs forever: one frame
from the `pixels` table, then 300 us low (the WS2812B reset time), then the
next frame. The host never writes the TX FIFO; to change a color it writes a
table word through the program memory window, and the next frame shows it.
This turns the program memory into a frame buffer.

The table holds GRB bytes, 4 per word, first byte in 31:24. The number of
words is the literal in the `cmp x, 3` line (3 words for 4 LEDs). Configure
`DIV = 0x1E0`, `OUT_RIGHT = 0`, and `SIDE_BASE` to the data pin. Between
table words the low part of a bit grows by 2 or 3 ticks for the `LD`, so
those bit periods reach about 1.67 us instead of 1.25 us; every high time
stays inside the datasheet windows.

`test/test_ws2812_chip.py::chip_ws2812_framebuffer` decodes three frames,
checks that the first two match the table, rewrites one table word, and
checks that the last frame shows it. It also checks every high time against
the datasheet, every bit period, and the reset gap.
