# Zilog Z80 bus

Public draw #56, group (a). New words: `z80_control.cham` and `z80_data.cham`.

The chip runs the bus cycles of a CPU: opcode fetch, memory read and write, port read and
write. One engine moves M1_N, RD_N, WR_N, MREQ_N and IORQ_N, one engine the data bus. In
the test the cycles are those of a program of eight instructions, and a model has the
memory and the ports.

Source: [Zilog Z80 CPU user manual](http://www.z80.info/zip/z80cpu_um.pdf), instruction
fetch, memory and I/O cycles, figures 5 to 7. Opened and compared on 2026-12-25. RD_N
fell later than MREQ_N in a memory read. In figure 6 both fall together. The test now
sends that.

Limits: the 16 address lines are not driven, because the chip has 24 pins for its user
and 8 of them are the data bus. A latch outside would be needed. The timing is about that
of a 2.5 MHz CPU, in steps of our own clock: there is no CLK, WAIT_N or refresh cycle.
The host software knows the program; it does not execute it.

Under pysigrok the decoder writes a read-only attribute when it starts, and does not
accept that the address lines are absent. The test ignores the write and gives it lines
that are always 0. The decoder file is unchanged.

**What the host has to do, and by when.** Write the word for `z80_data` first, and then
the word for `z80_control`. A cycle starts with its control word, and if its data word
is not there by then, it runs without it: a write puts nothing on the bus, and a read
gives the byte of a later cycle, or of none. When cycles follow each other, one takes 27
ticks (1.8 us), and the next data word has to be there before that. Do not write the
control word of a fourth read before one of the three replies has been read. The FIFO
holds two replies, and with a third one waiting the program misses the next cycle. The
reply to that read is then what is on the bus after it. In both cases the replies look
like any others. Found by [formal/ontime](../../formal/ontime/README.md#what-it-found).
