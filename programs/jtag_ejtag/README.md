# MIPS EJTAG

Public draw #58, group (b), on JTAG. No new program words, the probe is
`programs/jtag/jtag.cham` at 2.5 MHz.

The probe reads IDCODE and IMPCODE and serves two accesses of a core in debug mode: it
reads the address, hands over an instruction for a fetch or takes the data of a store,
and clears PrAcc.

Source: MIPS EJTAG specification, known from general use. Not opened in this session.

Limits: probe role only. The core is a model in the test. FASTDATA is not tested.

The sigrok decoder handles a data scan only when the next one ends, under the register
name of that next one. So the test ends each access with one more read of CONTROL, as a
probe that polls does.
