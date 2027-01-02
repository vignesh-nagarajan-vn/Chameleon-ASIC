# Results: The Line of C on a Bus of the Pi's Own I2C Controller

**It works.** The bus is made by the I2C controller in the I/O chip of a Raspberry Pi 5, and driven by Linux's own driver. My chip holds the clock line at one byte, the controller waits, and the debugger names the process and the line of C that sent it.

The chip is in an FPGA, not made, and it plays the two devices itself. The Pi, its controller, its driver and the wires between are real. The [rules](rules.md) and the expected numbers were pushed before the run. None of these numbers is added to the [earlier ones](../README.md#results). On the bus that Linux makes in software, the first exam had 942 of 1,000 lines right, and the next one, after a repair, 1,000 of 1,000.

The [first start](rules.md#a-first-start-that-did-not-get-the-pins) stopped before it measured anything, by a mistake in my script.

<!-- from here on: results.py -->

## The Kit: One Board, 1,000 Bytes

Board `pi-sw2-p47`, 2027-01-02 19:21 to 19:40 UTC, kernel 6.12.119+rpt-rpi-v8.

|  | Expected | Result |
| --- | --- | --- |
| The right process | 1,000 of 1,000 | **1,000 of 1,000** |
| The right line of C | 990 to 1,000 | **1,000 of 1,000** |
| The whole call stack | 970 to 995 | **989 of 1,000** |
| Control, the chip does not hold the wire: the right line | at most 10 of 200 | **0 of 200** |
| The story of the thermostat | pass | pass |

The bytes whose stack is not whole: 11, a call is missing in the stack.

## How Long the Controller Waits

The chip held the clock line at one byte. The driver is `i2c_designware`, as it comes with Linux.

| Timeout | Holds | Longest hold that it waited for | It gave up after | The next transfer was right |
| --- | --- | --- | --- | --- |
| as the driver sets it, 1 s | 12 | 0.9 s | 1.02 to 1.05 s | 4 of 4 |
| 0.1 s | 4 | 0.05 s | 0.12 to 0.13 s | 2 of 2 |
| 10 s | 16 | 9 s | 10.12 to 10.16 s | 2 of 2 |

So the hardware waits for a held clock, and the driver ends the wait. When it does, the program gets `ETIMEDOUT`.
The wires need 333 ns (SDA) and 333 ns (SCL) to get high, with the pull-ups inside the two chips only.
