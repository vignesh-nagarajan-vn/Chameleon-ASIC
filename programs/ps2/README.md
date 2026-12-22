# ps2

PS/2 device to host: the chip acts as a keyboard or mouse and sends bytes
such as scan codes. Added after the RTL freeze as part of the blind
protocol challenge. Engine only.

Both lines are open drain. The program keeps the output latches at 0 and
drives a line low by turning its output enable on, so the bus pull-ups give
the 1s. The engine computes the odd parity bit itself with the ALU (a
three-step XOR fold), and before each frame it waits for CLK to be high, so
a host that holds CLK low (inhibit) delays the frame. The program then waits
until CLK has been high for 50 us.

Clock: 16.7 kHz, 30 us high and 30 us low, the fast end of the PS/2 range
(10 to 16.7 kHz). The CLK high time before the parity bit is
33.8 us. DATA changes 11 us into the high half of CLK. A larger
`DIV` gives a slower clock with the same program.

Setup: CLK on engine pin 0 and input 0, DATA on engine pin 1. Set `OUT_BASE`
1, `IN_BASE` 0 and `DIV` 0x3840.

Limits: the inhibit check is only at the start of a frame, and the
host-to-device direction (commands such as set LEDs) is not written yet.

The chip test `test/test_ps2_chip.py` models the open-drain bus, holds CLK
low for 200 us before the first frame, and checks every frame with its own
decoder and with sigrok's `ps2` decoder, including the parity verdict.
