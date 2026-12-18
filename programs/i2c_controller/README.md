# i2c_controller

Writes two I2C bytes per transaction: an address byte followed by one data
byte, with START, an ACK sample after each byte, and STOP. Both lines require
external pull-up resistors. Engine pin 0 is SCL and pin 1 is SDA. The program
sets output latches low and uses output enable to pull a line low or release
it; it never drives a line high.

Configure `DIV = 0x100`, `OUT_BASE = 1`, `IN_BASE = 1`, `OUT_RIGHT = 0`,
`IN_RIGHT = 1`, `PULL_BITS = 16`, `AUTOPUSH = 1`, and `PUSH_BITS = 32`.
For address byte `a` and data byte `d`, write `(~((a << 8) | d)) & 0xffff`
to the TX FIFO. Each RX FIFO word contains two sampled ACK bits: bit 0 is the
first byte's ACK, bit 1 is the second byte's ACK; zero means ACK.

The program waits for SCL high after releasing it, so a target can stretch the
clock. It assumes a single controller, does not detect arbitration loss, and
does not abort on NACK or support repeated START, reads, or variable-length
messages. Ensure the RX FIFO is drained and the external bus is idle before
starting. Protocol timing is tested in simulation but has not been measured on
silicon or characterized against all I2C timing modes.
