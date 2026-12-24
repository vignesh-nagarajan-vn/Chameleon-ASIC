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
| Protocol | Rate | `DIV` | Its chip test is faster by | Message | Simulated time | Computer time | sigrok | Receiver on the chip |
|---|---|---|---|---|---|---|---|---|
| [ir_nec](../programs/ir_nec/README.md) | bursts of 562.5 us | `0x020F58` | 500 times | address 0x3e, command 0x1e | 111 ms | 5 s | reads it | reads it |
| [ir_rc5](../programs/ir_rc5/README.md) | half bits of 889 us | `0x034170` | 784 times | address 21, command 19 | 71 ms | 3 s | reads it | reads it |
| [ir_rc6](../programs/ir_rc6/README.md) | half bits of 444 us | `0x034140` | 400 times | mode 0, address 0x45, command 0xdc | 71 ms | 3 s | reads it | reads it |
| [ir_sirc](../programs/ir_sirc/README.md) | units of 600 us | `0x023280` | 200 times | 12 bits, command 0x71, device 0x0c | 56 ms | 2 s | reads it | reads it |
| [modbus](../programs/modbus/README.md) | 19200 bit/s, 8E1 | `0x0030D4` | 49 times | read 2 registers, reply 0x0a98 0x959b | 20 ms | 1 s | reads it | reads it |
| [lin](../programs/lin/README.md) | 19200 bit/s | `0x000C35` | 12 times | ID 0x02, 8 bytes | 11 ms | 1 s | reads it | reads it |
| [wiegand](../programs/wiegand/README.md) | one bit in 1 ms | `0x012C00`, `0x009600` | 100 times | 26 bits, site 197, card 419 | 92 ms | 4 s | reads it | reads it |
| [dali](../programs/dali/README.md) | 1200 bit/s | `0x0186A0` | 64 times | query the level of address 62, answer 13 | 51 ms | 2 s | reads it | reads it |
| [rc_encode](../programs/rc_encode/README.md) | short pulse 375 us | `0x15F900`, `0x02BF20` | 656 times | code 01001f10101f, 4 times | 197 ms | 11 s | reads it | reads it |
| [am230x](../programs/am230x/README.md) | bits of 76 and 120 us | `0x000F00` | 7.5 times | 76.7 %, -0.6 C | 7 ms | 1 s | reads it | reads it |
| [morse](../programs/morse/README.md) | units of 60 ms | `0x927C00` | 33333 times | "CQ TE", 20 words a minute | 3366 ms | 216 s | reads it | reads it |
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
