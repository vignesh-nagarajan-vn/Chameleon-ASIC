# Zilog Z80 bus

Public draw #56, group (a). New words: `z80_control.cham` and `z80_data.cham`.

The chip runs the bus cycles of a CPU: opcode fetch, memory read and write, port read and
write. One engine moves M1_N, RD_N, WR_N, MREQ_N and IORQ_N, one engine the data bus. In
the test the cycles are those of a program of eight instructions, and a model has the
memory and the ports.

Source: Zilog Z80 CPU user manual, timing diagrams, known from general use. Not opened in
this session.

Limits: the 16 address lines are not driven, because the chip has 24 pins for its user
and 8 of them are the data bus. A latch outside would be needed. The timing is about that
of a 2.5 MHz CPU, in steps of our own clock: there is no CLK, WAIT_N or refresh cycle.
The host software knows the program; it does not execute it.

Under pysigrok the decoder writes a read-only attribute when it starts, and does not
accept that the address lines are absent. The test ignores the write and gives it lines
that are always 0. The decoder file is unchanged.
