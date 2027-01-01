# A New Program in the Middle of a Byte

The chip sits in an I2C bus, and Linux talks to a sensor through it. Now its engine gets another program. Linux notices nothing: no transfer is lost, also if the change comes between two bits of a byte.

Everything on this page is simulation. Linux runs in QEMU, and a model of a controller makes its transfers on the wires. The [rules](rules.md) were on `main` before the run.

## Result

<!-- written by page.py -->

Not run yet.

<!-- end -->

## How

An engine is only a program counter, a few registers and words in the shared memory. And I2C lets a device hold the clock line SCL low for a while.

1. The new program is already in a free part of the memory. The old one runs.
2. The host changes one instruction at each of four places where the old program is about to let SCL go. At the next of them the engine waits with SCL low.
3. The host stops the engine, and reads the place, the bit counter and the bits so far. It copies nine words: the device, the register and so on.
4. A few instructions bring this back in the new program. It lets SCL go and passes on the next bit.

The pins keep their level while an engine is stopped, so the line stays low. [`swap.py`](swap.py) is the host's side, and the hardware has no special part for this.

## Limits

- It works for this program, because I know its four places. Another program needs its own list.
- It needs a bus that can wait. SPI with a fast controller, UART and CAN cannot, and there one has to wait for a pause.
- Both programs keep their state in the same nine words.
- The line is held for a part of a millisecond, mostly for the host's SPI. SMBus allows 25 ms, and I2C has no limit.

## Run It

```bash
python3 demos/live-swap/talk.py try 100         # a minute, after: bash demos/breakpoints/setup.sh
bash demos/live-swap/linux.sh 900               # needs QEMU 9 or newer
```
