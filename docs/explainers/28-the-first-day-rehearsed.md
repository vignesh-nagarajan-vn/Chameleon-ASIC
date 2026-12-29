# 28. The First Day, Rehearsed

**The doubt.** If the chip is made, it comes back on a small board next to a
microcontroller, and somebody has to wake it up. The scripts for that day are in
[bringup/](../../bringup/README.md). A script that nobody has run is a guess, and on
that day it is hard to tell a wrong script from a dead chip.

**The idea.** Build the board in software, and run the scripts there now. As much of
it as possible should be the real thing, because a copy that I write myself would
agree with my own mistakes.

**What is real and what is not.** The microcontroller is an emulator that others
wrote. It runs the published MicroPython with Tiny Tapeout's own board software, byte
for byte. The files go onto it with the real copying tool. My part is the chip, which
is the Hardcaml design compiled to JavaScript, and the part between the two that
selects one project of the shuttle.

**What happens.** The board starts, finds the chip by its name, loads a program and
runs the self-test. All 38 rows pass. Then the check breaks one wire or pin after
another. Each time, the rows that need this wire must fail, and no others.

**What it found.** No fault in the scripts, but one gap in the instructions. If a pin
of the board itself is stuck, the self-test does not start at all. The board cannot
read the name of the shuttle, and Python ends with an error that mentions no pin.
Now the table of failures says so. It also showed how slow this way of loading is:
filling the whole program memory would take about three minutes.

**The other rehearsal.** [fpga/](../../fpga/README.md) builds the same design for an
FPGA board. There it runs at 30 MHz, half the speed of the chip, because the wires in
an FPGA are slower. Nobody has loaded it, because I do not own such a board. Later the
design ran on [boards that I could borrow](30-the-chip-on-a-borrowed-board.md).

**What it does not show.** Nothing about voltages, contacts or real silicon. The board
is the older one with an RP2040. A new chip would get an RP2350, and I found no
emulator that runs its software.

More: [board/](../../board/README.md), and
[the board in a browser](https://vigneshnagarajan.me/Chameleon-ASIC/board/).
