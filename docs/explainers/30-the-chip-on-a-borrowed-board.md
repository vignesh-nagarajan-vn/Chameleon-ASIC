# 30. The Chip on a Borrowed Board

**The doubt.** For weeks everything was simulation. A simulated wire is perfect,
and a simulator does exactly what it is told. Readers said the same each time: has this
ever run on anything?

**The idea.** An FPGA is a chip whose wiring can be loaded like a file. The frozen
design can go in as it is. I do not own one, but [fpgas.online](https://fpgas.online/)
lends them over the internet. Each sits in a small Linux computer, a Raspberry Pi, and
four wires go from one to the other.

**Two questions, two tests.** First: does it work with somebody else's software on a
real wire? The Pi uses the drivers that come with Linux, for a clock, a memory, a
thermometer and six more. My chip plays the device. Second: does the hardware do what
the simulation did? A recording of a simulated test goes into the real chip, clock by
clock, and a circuit next to it compares every output pin. One wrong pin on one clock
would show. To be sure of that, I also sent recordings with one planted error, and the
boards had to find each of them.

**The hardest one.** Programs run on the Pi, and three processes share one bus. GDB
stops the bus at a byte. The process that sent it is stuck, because the chip holds the
clock line. So Linux can be asked who is waiting, and a second GDB reads that process.
For 942 of 1,000 random bytes this gave the right line of C. The other 58 came from one
known limit: the program in the chip remembered the address for one device, not for two. The
hardware is frozen, but the program is not. I had it keep a table, and in a second run with
200 new programs it got all 1,000 bytes. That is what a programmable chip is for.

**The first real part.** Each board has a flash memory from which the FPGA starts. In every other
test my chip plays the device, but here it is the reader, and the memory was made by a company
that has never heard of it. The chip read it right on the first try, on all five boards. I borrowed
them, so a small circuit stops any command that could write.

**What a real wire taught me.** One wire goes up slowly, in 0.4 millionths of a second.
A program of mine let the clock go 0.13 millionths after the data, and Linux read 255.
In simulation the line rose at once, so no test had seen it.

**What it does not show.** An FPGA is not my chip: other transistors, other wires, and
a memory of its own kind. No real sensor was connected, only that one memory. And the repeated recordings
say nothing new about a protocol. They only say that the simulation told the truth.

**If somebody asks.** Why five boards? One good board can be luck. Why 60 MHz? It is the
clock of the chip, and the tools promise 61.4 for this build. Did the clock ever stop?
Yes, in the second test, while the next part of a recording was loaded. The chip cannot
see that, and each clock that did run was compared.

More: [fpga/acorn/](../../fpga/acorn/README.md).
