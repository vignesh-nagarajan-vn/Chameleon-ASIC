# What the first power-up tells us

A working SPI read is the first useful result. To read the ID, the board
must select the chip, send the command and address on MOSI, clock a spare
byte, then collect the answer on MISO. A bad ID stops the test before it
changes any pin routes. Both versions use the same frame.

## Separate a bad wire from a bad program

The [self-test](../../bringup/selftest/selftest.py) starts with routes
that need no engine. It sends low, high and low again through the
crossbar. A stuck pin cannot pass all three samples. The board releases
each bidirectional pin before the chip drives it. The board can then
read the pin directly. The chip also samples its own pad and sends that
sample out on a second pin. A good direct reading with a bad return
reading points to the input path or its route.

Next the board loads a short program. Every engine receives a different
word, flips its bits, returns it through a FIFO and raises an interrupt.
Clearing the interrupt checks the other transition on the IRQ pin.
This separates a missing interrupt from a missing result.

Finally engine 0 sends a byte through each lane. Loop mode feeds the
transmitted line back into the receiver. A matching byte tests both
directions without a second board. An error shared by the sender and
receiver could still cancel out. This is why the protocol tests also
use independent decoders.

## What simulation substitutes

[The cocotb test](../../test/test_bringup.py) uses the same program
images and checks as the board. It models the pad return by copying
driven bits back to the input pins. That tests the digital routes.
Only the board can check the package connections. Follow the
[board guide](../../bringup/README.md) after every project selection.
Selection can erase the previous state.
