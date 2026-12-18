# spi_target

Receives and transmits one 8-bit, MSB-first SPI mode 0 word per chip-select
assertion. Engine input pin 0 is SCK, input pin 1 is MOSI, output pin 2 is
MISO, and input pin 3 is active-low chip select. The host supplies the reply
in the TX FIFO before the controller asserts chip select. The received byte
appears in bits 7:0 of an RX FIFO word.

Set `DIV = 0x100`, `OUT_BASE = 2`, `IN_BASE = 1`, `OUT_RIGHT = 0`,
`IN_RIGHT = 0`, `PULL_BITS = 8`, `AUTOPUSH = 1`, and `PUSH_BITS = 8`.
The controller must leave enough time between asserting chip select and the
first rising clock edge, and between edges, for the input synchronizer and
engine instructions. The included tests use at least 64 chip clocks for
each high and low half-cycle and 80 clocks of setup and deselection time.
Higher rates and timing margins have not been characterized.

MISO is released while idle and enabled after the engine detects selection.
It is released after the engine detects deselection, not immediately at the
chip-select edge. A shared bus needs enough guard time for that delay; the
tests use 80 chip clocks, but no worst-case timing has been characterized.
The program expects exactly eight clock cycles per selection and does not
recover from an aborted transfer. A full RX FIFO stalls the program. The host
must drain the FIFO and preload each reply before the next selection.
