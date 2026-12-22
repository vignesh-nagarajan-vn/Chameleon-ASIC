# Testing the board before the chip exists

The first day with silicon is a bad day to debug a driver. If the ID does not
come back, the fault could be the chip, the board, the wiring or our own
Python. This note is about removing the last one from the list.

## The same files, a different floor

On the bench, our driver runs in MicroPython on the demo board's RP2350. It
calls the Tiny Tapeout SDK, which writes GPIO registers, which move pads.
In simulation we keep the driver and replace the floor under it.
[demoboard.py](../../test/demoboard.py) has the GPIO registers, the pads, the
project multiplexer and the clock. The driver above it is the file that
gets copied to the board. The test even reads the copy commands and the
Python to run from the [board guide](../../bringup/README.md). If the guide is
wrong, the test fails.

The chip side is the real RTL. Each SPI bit is a level on `ui_in[5]` and an
edge on `ui_in[6]`. The answer comes back on `uo_out[7]`. sigrok reads those
pads and finds the ID frame.

## Is the stand-in honest?

A stand-in can be wrong in the same way as the driver. Two things guard
against that. The SDK's behavior was read from its source, and the version is
written down in [host-interface.md](../host-interface.md) section 5. Then the
SDK's own source was run on our GPIO registers, with the same driver on top.
The self-test and the UART example passed there too.

## A test that can fail

A self-test that always says PASS is worth nothing. So we break pads on
purpose. With MISO stuck, the test stops at the ID and writes nothing. With
`uio[3]` stuck low, the three UIO3 rows fail and every other row passes. The
table points at the broken pin, which is its whole job.

## What is still unknown

The simulated board has perfect wires. It cannot show slow edges, noise, a bad
socket or a wrong supply. It also runs at 10 MHz, not 60 MHz. Those answers
need the chip.
