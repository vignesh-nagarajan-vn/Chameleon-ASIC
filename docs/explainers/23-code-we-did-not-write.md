# 23. Code We Did Not Write

**The doubt.** The first demo from a byte to a line of C debugged a program and
a driver that were both ours. A fair question is whether it works only because
we wrote what it debugs. Three answers follow.

**1. Zephyr's driver.** The new scenes use `drivers/i2c/i2c_bitbang.c` of the
Zephyr project, as it is. The build downloads one fixed commit and stops if a
file differs from it. Zephyr's own `i2c_burst_write` calls it. Ours are the
thermostat program on top, a shim of 102 lines below (two pins, a cycle
counter) and the memory on the bus. GDB shows the call stack through Zephyr's
functions.

**The one setting that matters.** This driver waits for a held clock, as Zephyr
sets it up, but only for 0.1 s. Then it goes on. The longest stop in the demo is
0.42 s, so the build sets the limit to 2 s. This core would pass with 0.1 s too,
because its cycle counter stands still while the debugger holds it. Others count
on. That is a real limit of the method: the program under test must be patient.

**The bug is one that people make.** An EEPROM writes in pages. If a write goes
past the end of a page, the address wraps to its start. The program saves four
bytes at 0x1D. The last one belongs at 0x20 and lands on 0x18, where the alarm
limit is. Every byte on the bus is right, and so is every acknowledge. Only the
memory knows, and it says nothing.

**2. Random programs.** A script makes C programs from a seed: functions,
loops, tables, pointers, recursion, writes and reads of several devices. Each
program is built twice. Once for this computer, where each bus call notes the
line that it is on and the lines of all its callers. That is the truth, and our
debugger has no part in it. Once for the RISC-V core, with Zephyr's driver. GDB
then goes back through every byte and names a line. The two lists must be equal.

**What it found.** First, two faults that are not in the chip. The memory of the
simulated microcontroller gave an old value to a load right after a store. Only
code built with `-O0` does that all the time, and no such program ran to its end.
The second is in what GCC writes about lines. It marks some entries as "no
statement", GDB skips them and takes the line before. A build flag changes that
and leaves the machine code as it was. After both fixes the count began again at
the first seed.

**Why it is not all of them.** One kind of miss stays. If the last act of a
function is a call, an optimizing compiler jumps there instead. The function has
left no trace: no register and no memory holds its line. GDB then names the line
that called the function, one level too high. All six wrong lines of 3364 are of
this kind.

**Why two numbers.** The line of the bus call is the first. The whole call stack is
the second, and it is harder. With `-O2` a function that calls itself last becomes
a loop. With `-Os` GCC may cut a function in two, and GDB shows it twice. With
these compiler passes switched off (`--plain`), both numbers are complete. So the
difference comes from the compiler and not from the chip.

**3. The website.** The first screen shows the recorded run on Zephyr's driver.
A visitor clicks a byte and sees its line, the call stack and the variables. A
script exports all of it from the run. A test clicks every byte and compares the
page with the export. The page says that it is a recording.

**What is still ours to doubt.** The processor, the chip and the devices are
simulated. The bus programs are ours, random or not. A byte of an address is not
a stop, only bytes of data are. The driver must be software that waits, not a
block that moves bytes by itself.

Files: [demos/wire-to-code](../../demos/wire-to-code/README.md)
(`zephyr/`, `lines/`, `export.py`), [playground](../../playground/README.md).
