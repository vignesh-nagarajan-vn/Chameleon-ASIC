# Slow protocols at their real rate

The chip tests of slow protocols run faster than the standard. One Morse
character takes a tenth of a second or more, and the simulation of the chip
tests (Icarus Verilog with cocotb) needs about 10 s for a millisecond. The
tests therefore use a smaller divider and tell sigrok a lower sample rate. This
leaves a question: does the program also work with the divider that a user would
set?

This page answers it for every protocol of the [sealed list](prereg.md) whose
chip test runs faster than life, in part or as a whole. That is 23 of 37. All
of this is simulation.

- The Verilog is the same `src/chameleon.v`. Verilator compiles it, which is
  much faster, with the memory model of `demos/jtag-gdb`. The harness is
  [test/realrate/board.py](../test/realrate/board.py). It drives the Tiny
  Tapeout pins only.
- One program sends one real message, at the divider for the nominal rate.
- A sigrok decoder reads the pin at the true sample rate.
- The chip's own receiver runs on another engine and hears the same line. For
  `dali` and `am230x` both sides of the bus are programs of the chip. For `lin`
  the last column is the node's own report after it read its frame back.
- `sda2506`, `sle44xx` and `swim` talk to a device that answers. A model of the
  device answers, written from its data sheet, and the chip has to get the
  answer.

```bash
python3 test/realrate/run.py --page
```

<!-- table -->
| Protocol | Rate | `DIV` | Its chip test is faster by | Message | Simulated time | Computer time | sigrok | The chip itself |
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
| [sda2506](../programs/sda2506/README.md) | 12.8 ms for a write | `0x002800` | 10 times | cell 71 becomes 39 | 27 ms | 15 s | reads it | reads it |
| [cec](../programs/cec/README.md) | bits of 2.4 ms | `0x08CA00`, `0x02EE00` | 250 times | key 9a pressed, from 0 to 4 | 111 ms | 7 s | reads it | reads it |
| [qi](../programs/qi/README.md) | 2 kbit/s | `0x017700`, `0x005DC0` | 46.875 times | signal strength 57 | 28 ms | 2 s | reads it | reads it |
| [em4100](../programs/em4100/README.md) | bits of 512 us | `0x00F000`, `0x007800` | 240 times | tag cadf7e6fe9 | 89 ms | 6 s | reads it | reads it |
| [em4305](../programs/em4305/README.md) | 125 kHz field | `0x007800`, `0x003C00` | 60 times | word 9 becomes 0x7e8214a3 | 27 ms | 2 s | reads it | reads it |
| [t55xx](../programs/t55xx/README.md) | 125 kHz field | `0x003C00`, `0x001E00` | 60 times | block 2 becomes 0xd07c4493 | 18 ms | 1 s | reads it | reads it |
| [caliper](../programs/caliper/README.md) | 24 bits in 8.5 ms | `0x00FF00` | 200 times | -56.96mm | 129 ms | 7 s | reads it | reads it |
| [dsi](../programs/dsi/README.md) | 1200 bit/s | `0x061A80`, `0x030D40` | 100 times | levels 179 and 44 | 53 ms | 3 s | reads it | reads it |
| [sae_j1850_vpw](../programs/sae_j1850_vpw/README.md) | 10.4 kbit/s | `0x001E00` | 15 times | request 68 6a f1 01 32 | 7 ms | 1 s | reads it | reads it |
| [sle44xx](../programs/sle44xx/README.md) | 50 kHz clock | `0x002580` | 8 times | unlocked, byte 0x81 becomes 0x4d | 7 ms | 7 s | reads it | reads it |
| [swim](../programs/swim/README.md) | activation at 1 and 2 kHz | `0x000100` | 6.25 times | activation at 1 and 2 kHz, 2 bytes written and read | 8 ms | 42 s | reads it | reads it |
| [morse](../programs/morse/README.md) | units of 60 ms | `0x927C00` | 33333 times | "CQ TE", 20 words a minute | 3366 ms | 216 s | reads it | reads it |
| [dcf77](../programs/dcf77/README.md) | one bit a second | `0xEA6000` | 60000 times | 2079-12-31 02:04, after the end of another minute | 119619 ms | 6092 s | reads it | reads it |
<!-- end -->

The computer times come from different machines, with 3 runs at a time. All of
them also run in [CI](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/real-rate.yaml).

The `DIV` column holds the values that the harness wrote to the chip, computed
from the rate. For `modbus` and `ir_nec` they agree with the corrected values
in [standards.md](standards.md), `0x30D4` and `0x020F58`. The READMEs of those
two programs gave other values before that correction. The chip tests could not
notice, because they set their own dividers.

## What it found

FV-52, in `modbus`. The receiver gives the host the request 3.3 character times
after its end. A host that answered at once started the reply after 3.46
character times at 19200 bit/s. The Modbus serial line guide asks for 3.5.
`modbus_tx` keeps the silence after its own frames but does not look at the
receive line. The chip tests run 49 times faster, where the SPI transfers of the
host hide it. The sender now waits 2 bits more, and the reply starts after 3.64.
[test_cross_modbus_reply_chip.py](../test/test_cross_modbus_reply_chip.py) measures
it.

The other 12 came later, on 2026-12-27, after a reader asked why the speed of the
tests was not on the first page. They found nothing new.

**The DCF77 run failed first, through my script.** The script sends two minutes
and expected the chip to hear both. But the receiver first has to hear the end of
a minute, a line without a pulse for 1.35 s, and so does sigrok. In the fast chip
test that time passes while the host still loads the programs. At the real rate
the first pulse came at once. Both heard the second minute
([run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52082866371)).
The script now expects that, and the program is unchanged. The table shows the
second run ([run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52103768463)).

## The other 14

Their chip tests already run at a rate that the standard allows. `dmx512`, for
example, runs at its 250 kbit/s, and `sdq` and `pjdl` have a test at the real
rate and a faster one. For a bus with a clock of its own, such as `microwire`
or `mdio`, the standard gives only the highest rate, or none.

## What it does not show

- One message for each protocol, with a perfect line and one clock for both
  sides. Clock error, noise and jitter are in the chip tests, at their higher
  rate.
- The receivers were written together with the senders. sigrok is the judge
  from outside.
- sigrok's decoder for NEC infrared sets a value that the Python package makes
  read-only and the C library does not. The run makes it settable ([why](../programs/ir_nec/README.md)).
