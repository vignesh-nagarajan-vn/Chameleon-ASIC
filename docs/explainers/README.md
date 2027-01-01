# Explainers

Each page explains one part of Chameleon in plain words, from the question to the limits. They can be read in any order. The whole story is in the [write-up](../writeup.md).

| | About |
|---|---|
| [Engines, lanes and time-slicing](01-engines-and-lanes.md) | Why four engines take turns, and what a lane does |
| [The golden model and the assembler](02-golden-model.md) | The Python model that the chip is checked against |
| [Lockstep: the chip and the model, clock by clock](03-lockstep.md) | The two run side by side, every clock |
| [The host interface: how a computer talks to the chip](04-host-interface.md) | How a computer loads programs and moves data |
| [The crossbar: any signal to any pin](05-crossbar.md) | How any signal reaches any pin |
| [Making the layout route](06-making-it-route.md) | Why the first layouts did not route, and what fixed it |
| [After the freeze: new protocols in firmware, and how strong the tests are](07-after-the-freeze.md) | New protocols without new hardware, and how strong the tests are |
| [Loads, stores and the second CRC preset (ISA v1.4)](08-loads-and-stores.md) | The small change of the instruction set before the second freeze |
| [What the first power-up tells us](09-first-power-up.md) | The first command to a new board, and what a wrong answer means |
| [Three questions about the layout](10-netlist-checks.md) | Is the logic the same, do signals arrive in time, and what did the tests try |
| [GDB through Chameleon's JTAG (H2)](11-gdb-through-jtag.md) | A debugger talks to a RISC-V core through the chip |
| [Testing the board before the chip exists](12-the-board-before-the-chip.md) | The self-test for a board that does not exist yet |
| [The last layout change](13-the-last-layout-change.md) | 206 warnings about slow edges, and how they were removed |
| [CAN on a Shared Bus](14-can-arbitration.md) | Who speaks when two nodes start together |
| [Answering a Ping](15-answering-a-ping.md) | Linux gets an answer over 10BASE-T |
| [The Shell Proof](16-the-shell-proof.md) | Everything around the engines, proved against the specification |
| [The Second Reader](17-the-second-reader.md) | Tests written by somebody who has not seen the program |
| [Breakpoints for Wires](18-breakpoints-for-wires.md) | Stopping an I2C bus on a byte |
| [The Chip in a Web Page](19-the-chip-in-a-web-page.md) | The hardware source compiled to JavaScript |
| [Going Back on a Wire](20-going-back-on-a-wire.md) | Stepping back to an earlier byte |
| [Proving the Breakpoints](21-proving-the-breakpoints.md) | Why the breakpoints do no harm to a bus |
| [From Byte to Code](22-from-the-wire-to-the-code.md) | From a wrong byte to the line that wrote it |
| [Code We Did Not Write](23-code-we-did-not-write.md) | The same on drivers from Zephyr |
| [Random Protocols](24-random-protocols.md) | A thousand protocols from a random number |
| [The Engine Proof](25-the-engine-proof.md) | Every instruction, from every state |
| [A Judge Made of Circuits](26-a-judge-made-of-circuits.md) | A second judge that shares no code with the first |
| [Recordings of Real Devices](27-recordings-of-real-devices.md) | Signals of real devices, played into the pins |
| [The First Day, Rehearsed](28-the-first-day-rehearsed.md) | The board test, run before there is a board |
| [Speed, Read From the Code](29-speed-read-from-the-code.md) | The highest bit rate, computed from the program |
| [The Chip on a Borrowed Board](30-the-chip-on-a-borrowed-board.md) | The frozen design on real FPGA boards, with Linux at the other end |
| [Who Can Make It Late?](31-who-can-make-it-late.md) | Which edges of a program can come late, and how quickly the host must answer |
