# 20. Going Back on a Wire

**What it shows.** Linux reads a limit from a memory chip and gets 21. It
should be 80. The write that did it is long over, and Linux noticed nothing. GDB
stops the read on the wire. You type `reverse-continue`, and GDB lands on the
write. The bytes before it show who sent it: a program that logs temperatures,
one entry too far.

**The bus does not run backwards.** That is the first thing to say. What was
sent cannot be unsent. The chip reports every byte that passes, the host writes
them down, and GDB walks through that list. The real bus stands still meanwhile.

**Why GDB can do this.** GDB has two messages for going back, "continue
backwards" and "step backwards". Debuggers that record a program answer them.
Ours answers them for a wire. GDB is not changed and does not know the
difference.

**What the past looks like.** Going back undoes writes. If a write changed 80 to
21, then before it the value is 80. So GDB says "Old value 21, New value 80".
That reads oddly at first, and every reversible debugger does it. It also matters:
GDB ignores a watchpoint if the value has not changed since it last looked. If
the stub showed 21 at the write, GDB would pass it without a word and stop at an
older one. That would be a wrong answer that looks right.

**Why the list can be trusted.** The chip can hold two words for the host. The
usual trace drops a word when the host is too slow. For a history that is not
good enough, because the missing byte could be the one you are looking for. So
here the chip makes the bus wait until the host has taken the word. I2C allows
that. If a word is lost all the same, the list shows a gap, and nothing from
before the gap is taken as known after it.

**The bug worth knowing.** A memory chip counts: read register 5, then read
again without saying where, and you get register 6. The old trace gave the last
register that was named, so the second read looked like register 5. In a list
that you search later, that is a wrong entry. Now each byte comes with a second
word that says where the device really is.

**Who judges.** GDB says "I am at byte 44". sigrok reads the recording of the
wire, and the judge counts to 44 there. It must be the last write to that place
before the wrong read. The first time the demo ran, it failed. A watchpoint was
still set, and GDB had stopped at an earlier read.

**What is new and what is not.** Going back in a program is old. So is searching
a recording for the last write, and changing bytes on a bus. We searched on
2026-12-23 and found nobody who does this with GDB on a bus between two devices.
That is what we can say. "First" we cannot.

**What it does not show.** It is a simulation. The history has only what was on
the wire: if a device changes a value by itself, nobody sees when.

Files: [demos/breakpoints](../../demos/breakpoints/README.md#who-wrote-this-value)
(`gdbstub.py`, `history.py`, `SCENE=reverse`),
[test_reverse.py](../../tools/tests/test_reverse.py). Try it with
`bash demos/breakpoints/play.sh`.
