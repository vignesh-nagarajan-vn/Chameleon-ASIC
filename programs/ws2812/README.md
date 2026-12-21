# ws2812

WS2812 / WS2812B ("NeoPixel") LED data at 800 kbit/s, with no lane: the
engine shapes every bit with side-set and delays, the way a PIO program
would. Added after the RTL freeze, as part of the blind protocol challenge.

Bit timing at a 125 ns tick: a 0 is 375 ns high and 875 ns low, a 1 is
875 ns high and 375 ns low. Both are inside the WS2812B windows
(T0H 400 ns, T1H 800 ns, each +-150 ns). The fractional divider gives ticks
of 7 or 8 clocks, so each edge moves by at most one 16.7 ns clock.

The chip test `test/test_ws2812_chip.py` sends four LEDs, decodes the line by
pulse width, and checks every high time and bit period against the
datasheet windows.
