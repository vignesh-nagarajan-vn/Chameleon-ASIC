# Slow protocols at their real rate

The chip tests of slow protocols run faster than the standard. One Morse
character takes a tenth of a second or more, and the simulation of the chip
tests (Icarus Verilog with cocotb) needs about 10 s for a millisecond. The
tests therefore use a smaller divider and tell sigrok a lower sample rate. This
leaves a question: does the program also work with the divider that a user would
set?

This page answers it for 11 protocols, in simulation. Nothing here ran on a
chip.

- The Verilog is the same `src/chameleon.v`. Verilator compiles it, which is
  much faster, with the memory model of `demos/jtag-gdb`. The harness is
  [test/realrate/board.py](../test/realrate/board.py). It drives the Tiny
  Tapeout pins only.
- One program sends one real message, at the divider for the nominal rate.
- A sigrok decoder reads the pin at the true sample rate.
- The chip's own receiver runs on another engine and hears the same line. For
  `dali` and `am230x` both sides of the bus are programs of the chip. For `lin`
  the last column is the node's own report after it read its frame back.

```bash
python3 test/realrate/run.py --page
```

<!-- table -->
<!-- end -->

The computer times are for a cloud machine with 4 cores, with 3 runs at a time
and other tests beside them.

The `DIV` column holds the values that the harness wrote to the chip, computed
from the rate. For `modbus` and `ir_nec` they agree with the corrected values
in [standards.md](standards.md), `0x30D4` and `0x020F58`. The READMEs of those
two programs gave other values before that correction. The chip tests could not
notice, because they set their own dividers.

## What it found

CF-1, in `modbus`. The receiver gives the host the request 3.3 character times
after its end. A host that answers at once starts the reply after 3.46
character times at 19200 bit/s. The Modbus serial line guide asks for 3.5.
`modbus_tx` keeps the silence after its own frames but does not look at the
receive line. The chip tests run 49 times faster, where the SPI transfers of the
host hide it. The host can wait half a character more.
[test_cross_modbus_reply_chip.py](../test/test_cross_modbus_reply_chip.py) shows
the fault, marked `expect_fail`, and the way around it.

## Left out

| Protocol | Why |
|---|---|
| `dcf77` | One telegram is a minute of chip time. At the speed measured here that is more than 20 minutes on one core |
| `dmx512` | Its chip tests already run at the real 250 kbit/s |
| the other sealed protocols | Not looked at for this page |

## What it does not show

- One message for each protocol, with a perfect line and one clock for both
  sides. Clock error, noise and jitter are in the chip tests, at their higher
  rate.
- The receivers were written together with the senders. sigrok is the judge
  from outside.
