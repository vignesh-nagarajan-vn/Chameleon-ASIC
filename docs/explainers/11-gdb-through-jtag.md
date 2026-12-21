# 11. GDB through Chameleon's JTAG (H2)

**What it shows.** A debugger nobody wrote for Chameleon (GDB, with OpenOCD)
stops a RISC-V CPU at a breakpoint, reads its variables and steps it. Every
JTAG clock on the way comes out of Chameleon's pins, made by the 2-instruction
`programs/jtag` on engine 0. The demo is in `demos/jtag-gdb/`.

**The chain.** GDB talks to OpenOCD over TCP. OpenOCD's `remote_bitbang`
driver sends one character per JTAG pin change to a small C++ program, the
harness. The harness plays the host board: it only uses Chameleon's host SPI
pins. It packs 16 JTAG clocks into each 32-bit word, writes the words into
engine 0's TX FIFO, and reads TDO bits back from the RX FIFO. The engine
drives TCK, TMS and TDI on its pins and samples TDO. A Hazard3 core with its
standard RISC-V debug module sits on those pins.

**Why it matters.** It is the strongest form of "judged by software we did
not write" (goal C in PLAN section 4): OpenOCD checks the JTAG timing, the TAP
state machine and the RISC-V debug protocol, and GDB checks the result. A
mistake anywhere would show up as a wrong IDCODE, a busy debug module or a
wrong variable.

**The one awkward part.** The engine moves whole words of 16 clocks, but
OpenOCD often stops mid-word to wait for a TDO bit. The harness then fills the
word with clocks that do nothing: it moves the JTAG state machine into a Pause
state, where extra clocks change no register, and later walks back to where
OpenOCD expects to be. This is a host driver detail. The chip and the program
are unchanged.

**Numbers to quote.** One session: 577,216 JTAG clocks, 36,076 words, 68 s of
wall time in simulation, 0.95 s of chip time at 60 MHz with a 5 MHz host SPI.

**Questions a judge may ask.**

- *Does the harness cheat by driving the CPU's JTAG pins?* No. It drives only
  the host SPI pins. The JTAG wires connect Chameleon's output pins to the
  CPU, and the harness only counts TCK edges on them.
- *Why was Hazard3's idle hint changed?* Its debug transport crosses clock
  domains using TCK itself, about 9 TCK edges per access. The hint tells
  OpenOCD to wait that long. It is a parameter of Hazard3, not a change to it.
- *Would it work on silicon?* The program and pins would be the same. A real
  host (the demo board's RP2040) would run the same packing and padding.
  Nothing has been tested on hardware.
