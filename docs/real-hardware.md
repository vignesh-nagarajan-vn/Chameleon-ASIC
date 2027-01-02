# Real Hardware

<a id="boards"></a>

**The frozen design has worked with drivers, tools and parts that I did not make, over real wires.** It ran on borrowed FPGA boards. An FPGA is a chip whose wiring is loaded like a file, so the design that I froze can go into one.

That matters because of who judges. When the chip plays a memory or a clock for Linux, the judge is a driver that people use every day. It does not know that my chip exists.

I am a first-year student without a lab. [fpgas.online](https://fpgas.online/) lends its boards over the internet for free, each with a small Linux computer at the other end of the wires. [One script](#do-it-yourself) repeats the tests with Linux and GDB on such a board, and anybody can run it.

## Who Was on the Other Side

### Linux's Own Drivers

**What it is:** nine drivers from the standard Linux kernel, on a Raspberry Pi. They are for a serial port, a memory, a clock, two kinds of thermometer, a humidity sensor, a port expander, an infrared receiver and a flash memory.

**What the chip did:** it played the device for each of them. Linux set the clock and read the time back, stored bytes in the memory and got them back, and decoded the keys of a remote control.

**What I learned:** a real wire is slower than a simulated one. That is [the best story of this page](#the-fault-that-no-simulation-had-shown).

### GDB

**What it is:** the standard debugger, not changed. It ran on the Raspberry Pi, and so did the programs that it looked into.

**What the chip did:** it held the wire in the middle of a byte. The chip sat in the middle of the bus, and played the devices behind it too. Software on the Pi then asked Linux which process was waiting, and GDB named the line of C. No JTAG is needed there. This is [From Byte to Code](../demos/wire-to-code/README.md), on ordinary Linux processes. In a run with random programs, GDB named the right line for **942 of 1,000** bytes.

**What I learned:** the program in the chip remembered one register address, but several devices shared the bus. I gave it one for each device, set the rule for a second run first, and wrote new programs with the script. That time it was **all 1,000**. The 942 stays the number to judge by. That program was repaired once more later. On one board it then got 998 of 1,000 bytes of new programs. The two misses came from the compiler, which had joined two equal calls into one. With 200 other programs, compiled so that every call stays, it was all 1,000 ([the last runs](../fpga/acorn/again/RESULTS.md)). I had written this miss down before the first run, and that run showed what it costs ([both runs](../fpga/acorn/README.md#the-second-run)).

### A Processor, and Bugs That Others Made

**What it is:** a small RISC-V processor, [Hazard3](https://github.com/Wren6991/Hazard3), that runs drivers of the operating system Zephyr, with 20 bugs that others had made and fixed.

**What the chip did:** it stopped the I2C bus at the wrong byte and halted the processor through its JTAG port, and GDB showed the call stack. 18 of the bugs send a wrong byte. The chip stopped at all 18, and in 14 the repaired code was on the call stack. In 6 of these it had sent the byte itself, because a driver sends most bytes through one small function. The simulation had given the same for each bug, and I had pushed that as the prediction ([rules and results](../fpga/debugger/README.md)).

**What was not real:** the processor and the devices were in the same FPGA as the chip, and the devices were models. So the bus and the JTAG port were wires inside that FPGA.

**What I learned:** the chip was right, and my test script was not. It judged each run half a second before the recording of the wires was written, and reported failures that were none. [The notes of the run](../fpga/debugger/results/p43-notes/README.md) say what was repeated, and why.

### `pymodbus` and `ir-ctl`

**What they are:** a Python library that talks to industrial machines, and the tool with which Linux sends the keys of a remote control.

**What the chip did:** it answered every request of the first and read every key of the second. All of its programs for this came from the sealed list, and none was changed for the boards.

**What I learned:** a program that was written for a decoder in a simulation can work with software that has another idea of the same protocol.

### A Real Flash Memory

**What it is:** the memory chip on the board from which the FPGA starts. It was the first real part that the chip met.

**What the chip did:** it read the maker, the type and 1,000 random pieces of the content, and all agreed with what another tool had read. It used a program from before the freeze.

**What I learned:** to be careful with what is not mine. A guard in the FPGA stops every command that is not a read ([details](../fpga/acorn/README.md#the-first-real-part)).

### A Real Ethernet Part, With a Cable

**What it is:** a part from TI, on a board of another kind, that turns bits into the signals on a network cable. At the other end of the cable was a Linux computer.

**What the chip did:** it set the part up with a program from the sealed list, received each ping, and answered it. Linux got an answer to [2,000 of 2,000](../fpga/arty/README.md#results). That part makes the signals on the cable, and not the chip.

**What I learned:** a pin that nobody connects still does something. In rehearsals the part sometimes woke up with a wrong address, because my FPGA build had left one of its pins open. The model in my simulation always had the right address.

### Recordings of Real Devices

**What they are:** 416 public recordings that other people made with a logic analyzer: chargers, remote controls, sensors, the engine computer of a car, a TV. The comparison is a simulation. The signals are real, and the chip is not.

**What the chip did:** it listened, and [the page](recordings.md) compares what it heard with what sigrok hears.

**What I learned:** a standard says what a device should do. Six programs that had passed all of their tests failed here, because a real device did something else. All six are repaired.

## The Fault That No Simulation Had Shown

On the first day, Linux read 255 from a program that had passed every test. The program was for I2C, which has a clock and a data line. Data that rises while the clock is high means "stop".

My program let go of the data line first, and of the clock a moment later. That is the right order. But only a weak resistor pulls these lines up, and the real data line needed longer to rise than that moment. So it was still rising when the clock was high, and my program saw a stop that nobody had sent. In my simulation, a line rose at once.

**The repair was one program. Then I looked for more of the same.** I let every line with such a resistor rise slowly in simulation, and ran the tests again. [Six more programs](slow-wires.md) had a fault. Two of them had already talked to Linux on the boards without showing it. All six are repaired, and the hardware did not change.

So the board did more than confirm the simulation. It showed what the simulation had left out, and now the simulation has it.

## What the Boards Say About the Simulation

The boards also replayed 1,505 recordings, of my tests and of devices. Every output was the same as in the simulation, on every clock, and they noticed every error that I had planted. These replays ran inside the FPGA, not over the wires. So they say that the hardware does what the simulation did. They cannot say that my models of the other side are right. For that, there are the drivers and the parts above.

The chip also learned 859 of 1,000 invented protocols by listening on a real wire, with a learner on the computer next to it. In simulation it was 875 of another thousand ([learning](learning/README.md)).

## What It Does Not Show

- **No chip has been made.** An FPGA is not the finished chip.
- **On these boards the chip plays the devices,** and one kind of computer is the other side. For the bugs that others made, a model in the same FPGA plays them. No sensor was connected.
- **It has met two real parts:** the flash memory, which it only read, and the Ethernet part.
- **The Ethernet part makes the signals on the cable.** So this says nothing about Ethernet from the chip's own pins.
- **Only two of the six repaired programs have met Linux since,** the I2C breakpoint program and the humidity sensor, on one board ([results](../fpga/acorn/again/RESULTS.md)). The 13 recordings that use the six were made again and replayed on one board, without a difference ([results](../fpga/debugger/again/README.md)). A replay says that the hardware does what the simulation did, and not that a repair is right. The older results are those of the programs before the repair ([which ones](../fpga/acorn/README.md#programs-that-changed-after-these-runs)).
- **The bus of the Linux processes was made by software in these runs.** There Linux moved the pins itself (`i2c-gpio`). On 2027-01-02 the same exam ran with the I2C controller in hardware of a Raspberry Pi 5, which works while the process sleeps. It waited for the held clock, and [1,000 of 1,000 lines were right](../fpga/acorn/controller/RESULTS.md). The chip was in an FPGA and played the devices.
- **Not every live run passed.** [The results](../fpga/acorn/README.md#results) list each miss with its cause, where I know it.

## Do It Yourself

On the Raspberry Pi of a borrowed board, two commands run 14 tests in about three minutes:

```bash
git clone --depth 1 https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC
bash Chameleon-ASIC/fpga/acorn/pi/all.sh
```

First look whether somebody else uses that board ([how](../fpga/acorn/README.md#run-it-yourself)). The rules and all results stand in [fpga/acorn](../fpga/acorn/README.md), [fpga/debugger](../fpga/debugger/README.md) and [fpga/arty](../fpga/arty/README.md).
