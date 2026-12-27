# sda2506

Siemens SDA 2506-5 EEPROM, controller. Sealed list #1; decoder `sda2506`.

Pins and configuration: engine pin 0 is the clock, pin 1 is D, pin 2 is CE.
D goes to a bidirectional pin with a pull-up, because the memory's output is
open drain. `SIDE_BASE` 0, `OUT_BASE` 1, `IN_BASE` 1, the other settings at
their reset values. One tick is 2.67 us: `DIV` 40 slots (`0x2800`).

Host words, bit 0 first:

| Bits | TX word |
|---|---|
| 1:0 | 0 read, 1 write, 2 erase, 3 write what the last erase entered |
| 9:2 | data |
| 16:10 | address |
| 17 | the control bit CB: 0 for a read, 1 otherwise |

Example: read address `0x35` is `0x35 << 10`. Each TX word gives one RX
word: the byte that was read, or `0x100` when an erase or write has ended.
A cell is erased to `0xFF` first; a write only clears bits.

Timing, all inside the datasheet limits: clock high 5.3 us, low 8 us or more,
CE to clock 8 us or more, D held for 2.67 us after the clock falls (2.5 us
asked), erase and write 12.8 ms (10 to 20 ms allowed). The first version used
`DIV` 37.5, which made some ticks 2.47 us and the hold time too short (FV-26).

Tested in [test_sda2506_chip.py](../../test/test_sda2506_chip.py): eight
queued operations on a memory model written from the datasheet, which checks
the minimum times and the length of each programming cycle. sigrok has to
read the same operations, addresses and bytes. The negative control inverts
one address bit and one data bit on the wire. The test runs 10 times faster
than real time (`DIV` 4), and the recording is stretched 10 times for
sigrok.

Tested a second time by a session that had not read the program, in
[test_cross_sda2506_chip.py](../../test/test_cross_sda2506_chip.py), against the
data sheet's table: all of the times above, a read and the start of an erase at
the real rate.

ISA features used: `wait ticks` for the programming time, side-set clock.

Limits: total erase needs a level on the memory's test pin and is not
built. One erase, write and read also ran [at the real rate](../../docs/real-rate.md),
outside the chip tests.

Source: Siemens Semiconductor Group, "Nonvolatile Memory 1-Kbit E2PROM SDA
2506-5", 06.94.
