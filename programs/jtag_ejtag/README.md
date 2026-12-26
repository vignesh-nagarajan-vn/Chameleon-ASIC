# MIPS EJTAG

Public draw #58, group (b), on JTAG. No new program words, the probe is
`programs/jtag/jtag.cham` at 2.5 MHz.

The probe reads IDCODE and IMPCODE and serves two accesses of a core in debug mode: it
reads the address, hands over an instruction for a fetch or takes the data of a store,
and clears PrAcc.

Source: [MIPS 74K user's manual
MD00519](https://people.freebsd.org/~adrian/mips/MD00519-2B-74K-SUM-01.05.pdf), 11.3 and
11.4, tables 11.22 and 11.25. Opened and compared on 2026-12-25. Could not be opened:
the EJTAG specification MD00047 (no reachable copy found). The instructions and the
control register agree with it.

Limits: probe role only. The core is a model in the test. FASTDATA is not tested.

The sigrok decoder handles a data scan only when the next one ends, under the register
name of that next one. So the test ends each access with one more read of CONTROL, as a
probe that polls does.
