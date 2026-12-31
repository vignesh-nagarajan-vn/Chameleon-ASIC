# 29. Speed, Read From the Code

**The doubt.** How fast can a program go? The usual answer is to run its test faster
and faster until it fails ([rates.md](../rates.md)). But a test only notices what it
looks at. sigrok reads the bits of an I2C bus and not its times, so a bus that is too
quick for the standard still passes.

**The idea.** Every instruction of an engine takes a known time. So the time between
two edges can be computed from the program alone. Do that for every path
through the program, and compare each time with the rules in the data sheet of the bus.

**An example.** `i2c_transfer` passes its chip test at 1.67 MHz. The rules of the
standard allow less. In Fast-mode the program is legal up to 312 kHz, and in Fast-mode
Plus up to 625 kHz. The tool also names the reason: the data line lets go
only one tick before the clock does, and with a slow data line that is too short. It
points at the line of the program.

**How do we know that the tool is right?** Three ways:

1. It predicted where the chip tests of ten programs would stop passing. The
   predictions were pushed before the results were opened, and all 26 values agreed.
   Later the PS/2 program was repaired, and its test changed. Now the slow end of that
   test is no limit of the program: the test stops listening too early. So 24 agree today.
   For 14 of them the answer was only "nothing breaks", which is weaker.
2. A script changed the timing of the programs at random places. The model of the chip
   then ran each changed program, and a separate check looked at the wires. The tool
   never called a program fine that broke a rule, in 328 cases.
3. For programs that follow a clock from outside, it tries every timing that the bus
   allows. Two rates in our own table were one clock too good, because the
   measurement always started at the same moment. The table says so now.

**What it found here.** Nine I2C programs of the second round are set to 400 kHz and
hold the clock low for 1.20 us. The standard asks for 1.30. No test could notice. The
chip is not at fault, and the setting is written down as a limit.

**What it does not show.** It is about time and not about data: a wrong byte at the
right speed passes. And it only checks rules that somebody wrote into its files.

More: [the page of the tool](../../tools/chameleon/speed/README.md).
