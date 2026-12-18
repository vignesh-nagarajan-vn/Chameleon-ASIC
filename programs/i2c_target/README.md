# i2c_target

Accepts one-byte I2C writes addressed to 7-bit address `0x50`. The program
ACKs a matching write address and the data byte, then pushes the byte in bits
7:0 of an RX FIFO word. Other address bytes, including reads, are ignored
until a STOP. Both lines require external pull-ups. Engine pin 0 is SCL and
pin 1 is SDA. SDA is only pulled low or released; the program never drives
it high. It never drives SCL.

Configure `DIV = 0x100`, `IN_BASE = 1`, `IN_RIGHT = 0`, and `AUTOPUSH = 0`.
The address is a literal in the program and can be changed by assembling a
modified copy. The controller must provide enough time for input synchronizers
and engine instructions; the tests use at least 80 chip clocks for each high
and low half-cycle. Higher rates and timing margins are not characterized.

This is a minimal example. It expects one data byte and a STOP, does not
support reads, repeated START, or multiple data bytes, and does not detect
an aborted transfer. It ACKs before pushing to the RX FIFO; a full FIFO can
stall the target and cause it to miss the STOP. The host must drain it in time.
