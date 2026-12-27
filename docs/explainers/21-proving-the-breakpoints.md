# 21. Proving the Breakpoints

**The question.** The breakpoint program sits in the middle of someone else's
I2C bus. Tests show that it does no harm in the cases that were tried. Can it do
harm in a case that nobody tried?

**The idea.** The program is small and the chip is simple, so a computer can
visit every situation the two can get into. A situation is the program's place,
its registers, the four wires and what the two devices are doing. Start from an
idle bus. From each situation, let the controller and the device do everything
that the I2C standard allows, and write down each new situation. When no new one
turns up, all of them have been seen. There are about 13 million. In none of them
is a byte lost, added or changed, and in none does the chip hold a clock for good.

**Why data does not make it endless.** Eight bits of data have 256 values, and a
search over all of them would never end. So one bit is followed with its value,
and the others are "unknown". Where the program asks about an unknown bit, the
search goes both ways. It is done once for each of the eight bits.

**The second question** is whether the right byte stops. Here the numbers matter:
address, register, index. This proof does not try values. It runs the program on
formulas and asks a solver whether any number could make the stop come at a wrong
byte. It goes from one byte to the next, so the transfer can have any length.
That proof uses one bus speed. A third one shows that the speed does not change
which byte the program looks at, so the right byte stops at every speed.

**Why believe a proof.** A proof that cannot fail says nothing. Tests had found
seven faults in this program over time. The old versions are kept, and the proofs
fail on all seven. The bus rules were written down before the program was
opened. The search engine is also compared with the reference model of the chip,
step by step, on random traffic.

**What it found.** One thing that no test had: a breakpoint on a read of device 0
at register 0 also stops other devices. I2C has no device there, so nobody is
hurt. The GDB bridge now refuses that breakpoint.

**What it does not show.**

- It assumes clean wires that change at once. Noise is measured, not proved
  ([bad wires](../bad-wires.md)).
- It is about the program on a C++ copy of one engine. Another proof shows that
  the RTL's engine does nothing that this copy does not try
  ([explainer 25](25-the-engine-proof.md)). The bus is a model.

**The serial program** has two halves, and each has a proof. The receiving half
gets every byte if the sender's clock is close enough. The sending half gives
every byte out once and in order, and its buffer never overflows if the sender
stops within 16 bytes. We flipped 924 random bits of the program to test that proof.
Twelve harmful changes got through at first. They showed six gaps in the proof,
and all six are closed.

**The USB program** has a different question: a device can have two report
endpoints, such as a keyboard and a mouse in one. Can one of them be shut out for
ever? The search looks for a circle, a run that comes back to the same situation
while one endpoint keeps waiting. It found one. If the mouse was asked twice as
often as the keyboard, and always had news, no key arrived. Every test had missed
it. The program is repaired (FV-59), and now no such circle exists. Damaged
packets, bus resets and whole control transfers with data are not in this search.
Tests cover those.

**The other three receivers.** The same kind of search gives the exact limit for
USB low speed, CAN and the UARTs: how far may the sender's clock and its edges be
off before a bit is lost? It corrected two of our pages. `uart_rx` takes only a
0.24% clock error at one of its dividers, where the page suggested 1%. And
`can_rx` can lose a bit at a rate that had passed its test.

Files: [formal/proofs.md](../../formal/proofs.md) has every command. The details
are in [breakpoints.md](../../formal/breakpoints/breakpoints.md),
[serial](../../formal/serial/README.md), [usb](../../formal/usb/README.md) and
[receivers.md](../../formal/timing/receivers.md).
