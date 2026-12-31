# Chameleon: A Chip That Learns New Protocols After It Is Made

<!-- YouTube: the video's link goes here -->
[![YouTube Demo](https://img.shields.io/badge/YouTube_Demo-FF0000?style=for-the-badge&logo=youtube&logoColor=white)](https://vigneshnagarajan.me/Chameleon-ASIC/#minute) [![Live Website](https://img.shields.io/badge/Live_Website-1a5fb4?style=for-the-badge&logo=googlechrome&logoColor=white)](https://vigneshnagarajan.me/Chameleon-ASIC/) [![Frozen Hardware](https://img.shields.io/badge/Frozen_Hardware-24292f?style=for-the-badge&logo=github&logoColor=white)](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/rtl-freeze-2) [![DOI: 10.5281/zenodo.25703352](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.25703352-1682D4?style=for-the-badge&logo=zenodo&logoColor=white)](https://doi.org/10.5281/zenodo.25703352)

**I froze a chip. Then it learned 37 protocols that I had not picked.** Chameleon is a protocol emulator: its pins speak whatever a small program describes. The hardware knows no protocol by name. Four small engines run the programs, and two **lanes** do the work on every bit: checksums, bit stuffing, line codes and clock recovery, all from settings. So an engine that is too slow for Ethernet can still speak it. No chip has been made yet, but the frozen design runs on real FPGA boards, where Linux has talked to it over real wires.

[![The finished layout of the chip runs four programs one after another: UART, USB, a USB charger, and a breakpoint that stops a wire. The wires that switch light up, and the signal on the pins runs below. The hardware changes by 0 lines.](images/die.gif)](https://vigneshnagarajan.me/Chameleon-ASIC/inside.html)

The finished layout runs four programs, in a slowed-down simulation of its netlist. Each light is a wire that switches ([look inside](https://vigneshnagarajan.me/Chameleon-ASIC/inside.html)).

**The best proof is a debugger.** The chip has no breakpoint hardware. This is a program, and nearly all of it was written after the freeze. It stops the wires between two other devices in the middle of a byte, and names the line of code behind it.

Picture a thermostat that keeps its alarm limit, 80 degrees, in a memory chip. One day the memory answers 21. Which line of code wrote that?

A logic analyzer shows the byte, but not the code. A debugger shows the code, but not the wire. Chameleon sits on both. It holds the wires with the byte on them, and halts the processor through its debug port. Then GDB, the standard debugger, goes back to the write that caused it. The program has room for two old temperatures right in front of the limit, and the 21 was a third one:

![The memory answers 21, not 80. Line 37 of thermostat.c reads it, and line 30 wrote it](images/wire-to-code.svg)

This bug is my own, and section 3 has others. **The hardware never changed, and it kept learning** ([longer version](writeup-full.md)).

## 1. Four Decisions That Made the Chip

**I designed Chameleon and directed its construction.** AI coding agents, mostly Claude Code and some Codex, wrote the code, tests and documents ([every session](ai-log.md)). They worked out the options, and I had to choose. Four choices shaped the chip most.

A **protocol** is the grammar of the talk between chips: who speaks when, how long a bit lasts. Usually it is fixed hardware. Here it is a program.

![Block diagram: four engines, two lanes, one memory, and a crossbar to 19 pins](images/chameleon-block.svg)

### One memory, and engines that take turns

A dense block of memory gives one word per clock. Four engines that each want an instruction in every clock need four blocks, and those take 41% more memory area. **I chose one block for all four engines, and they take turns at using it.**

The price is speed: 15 million instructions a second for each. But a turn comes every four clocks, whatever the others do, so a program knows exactly when a pin moves. This is the whole program with which a UART sends a byte, after one word of setup:

```
    pull block      side 1     ; the line rests high until a byte arrives
    set x, 7        side 0 [1] ; start bit: low for two ticks
bitloop:
    out pins, 1                ; one data bit
    jmp x--, bitloop           ; eight times
    nop             side 1     ; stop bit: high again
```

### Lanes that know no protocol

At Ethernet's 10 Mbit/s, an engine has 1.5 instructions a bit, too few for a checksum. The usual answer is a block that speaks only Ethernet.

But fast protocols do much the same things to a bit. Take **bit stuffing**. A receiver keeps time by the edges on the wire, so it can get lost in a long run without one. USB sends an extra 0 after six ones, and CAN an opposite bit after five equal ones. That is one circuit with two settings. Checksums and line codes work the same way, and a lane is a row of such circuits, each with its settings:

| Settings of the same lane | Extra bit after | Checksum | A bit on the wire is | Speed |
|---|---|---|---|---|
| USB low speed | Six ones | CRC-5 and CRC-16 | A change for 0, no change for 1 | 1.5 Mbit/s |
| CAN | Five equal bits | CRC-15 | A level | 1 Mbit/s |
| 10BASE-T Ethernet | Never | CRC-32 | An edge in the middle | 10 Mbit/s |

So Linux takes the simulated chip for a [USB keyboard](../demos/usb/README.md), and pings it over [10BASE-T](../demos/ping/README.md). Most programs need no lane ([uses](lane-matrix.md), [rates](rates.md)), and UART, SPI and I2C run [all at once](../testbench/README.md). **I chose two identical lanes over a pool of parts,** which bends further but is harder to wire.

The best-known answer, the PIO of the RP2040 microcontroller, chose speed. Its state machines are up to 13 times as fast, but four of them share 32 words, and leave addition, tables and checksums to the processors. My engines share 1,024 words and do it all on the chip.

### Shorter queues, not fewer engines

When the engines were first measured, they were 50% larger than planned. Something had to go, and one engine was a candidate. **I kept all four engines, and halved the queues between them and the host, from four words to only two.**

A protocol can live with a short queue, because the host just comes by more often. It cannot live without an engine to run on. This paid off later: the debugger needs two engines at the same time, and the translator in section 2 needs three.

### A second freeze

The first frozen chip had no room for tables, so a USB device needed the host to answer for it. But every engine has a fixed moment to fetch an instruction, and a load or store can [borrow it](explainers/08-loads-and-stores.md) without delaying the others. **I opened the design once more for this, then froze it for good.**

The chip is written in [Hardcaml](https://github.com/janestreet/hardcaml), and one source gives the layout and the chip on the website ([architecture](architecture.md), [instruction set](isa.md)).

## 2. An Exam I Could Not Pick

If I choose the protocols, I will choose the ones that work. **So I used a sealed list.** The logic analyzer software sigrok has over a hundred decoders. Written rules took out what I had already built, what is too fast, and what only adds meaning on top of another protocol. I published the SHA-256 hash of the rest, froze the chip for good, and opened the list only after I had done that.

![The sealed list: 37 of 37 protocols passed, in list order](images/sealed.svg)

<!-- interactive: sealed-list -->

**All 37 pass**, from infrared remotes and RFID tags to LIN, HDMI-CEC and USB Power Delivery. A pass needs a test on the design and on the finished layout, a sigrok decode of the chip's own pins, and a check that must fail ([rules and results](prereg.md)).

**The list has two weak spots.** Slow protocols were tested faster than in life, with one message each [at the real rate](real-rate.md). About half of the programs use loads and stores, specified [before the hash](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/commit/013606a). Sessions without the list committed their hardware [48 seconds after it](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/commit/d921a96), and a fix later.

**So I let a random number choose.** I published a compiler, and only then was the number drawn in public. It invented 1,000 protocols, and the compiler wrote a program for each. **927 pass, none fails, and the rest are refused as too fast** ([results](random-protocols/README.md)). A [public draw](draw/README.md) from the rest of sigrok's list passed too, all but two signal formats and one command set, and most of these sets use a known bus.

**Then I took the data sheet away.** The chip records some frames of an invented protocol, and a learner, software on the host, writes the data sheet. To pass, the chip has to send four new messages, and the inventor's own receiver must accept each:

![The chip hears edges, the learner finds the fields, and the chip sends a new message](learning/figure.svg)

On FPGA boards, over real wires, it learned [**859 of 1,000**](../fpga/acorn/README.md#learning-from-a-real-wire). In simulation it was [875](learning/README.md) of another thousand. The learner knows only one family, with one wire and one direction. When it fails, it has mostly given up or met a protocol that is too fast, but sometimes it is wrong.

**The chip can also translate.** It hears one invented protocol, and says the same bits in another on a second pin, without any help from the host. In simulation, none of 500 random pairs failed, and 29 were refused before they even ran ([translator](translator/README.md)).

**And it works without me.** With [the guide](adding-a-protocol.md), an AI agent new to the project added a display bus in 12 minutes ([notes](first-look.md#a-stranger-with-the-guide)).

## 3. The Debugger, Made of Programs

Programs have **breakpoints**: stop, look, change a value, go on. I wanted that for a wire. But if one side stops, the other talks on. I2C has a way out: a slow device may hold the clock line low, and the controller should wait. Chameleon goes in between, passes every byte on, and at a breakpoint holds both sides. GDB sees the bus as memory, so it can stop on a byte and change it.

In the simulation I trust most, Linux asks a monitor for its name. The monitor is part of QEMU, an emulator, and only the bridge between the two is mine. GDB stops the bus at each letter of the name, changes it, and then lets it go on to Linux:

![GDB changes each of twelve letters on the bus, and Linux reads GDB was here](images/monitor.gif)

Other buses can wait too. In simulation, GDB turns `rm -rf` into `ls -rl` on a [serial line](../demos/serial-break/README.md) with flow control, and Enter into Ctrl+C in a [USB cable](../demos/usb-break/README.md).

But a byte does not name its sender. So one program holds the bus, and another drives JTAG, the debug port of the processor behind it:

1. The byte arrives, and the chip holds the clock line low.
2. The processor waits for that clock, still inside the call that moves the byte.
3. The chip halts the processor over JTAG, and GDB reads the call stack.
4. Only then does the chip let go of both.

The chip does this at every byte written, so GDB can go back to each call stack. The price is time: a byte takes about 400 times as long.

**Does it work on code that I did not write?**

- **Linux, on a real wire.** Random C programs ran on a Raspberry Pi, with an FPGA board on its bus. GDB named the right line for **942 of 1,000** bytes. I changed the program in the chip, set the rule for a second run, and with new C programs it was **all 1,000** ([results](../fpga/acorn/README.md)).
- **Bugs that others made.** A rule, set before the first run, chose 20 that the small operating system [Zephyr](https://github.com/zephyrproject-rtos/zephyr) had fixed. 18 send a wrong byte, and in simulation the chip stopped at each. In 14, the repaired code was on the call stack, 6 times where the byte was sent ([each one](../demos/real-bugs/README.md)).

**What it needs.** The bus must be able to wait, so not CAN or Ethernet, and the processor must drive it itself. You must know which byte is wrong. The history and GDB's answers are host software. For nine of the bugs, an AI with the source and the symptom found the line [too](../demos/real-bugs/blind.md).

**What is new.** [Trace tools](https://repo.lauterbach.com/publications/advanced_debug_with_powerintegrator.pdf) line up pins and code if the processor records its steps. Chameleon stops a talk between two other devices, and needs only an ordinary debug port to find the code. I have looked, and found no other tool that does this.

## 4. What Real Hardware Taught Me

I am a first-year college student, and I could not pay for a lab. So I borrowed five boards over the internet from [fpgas.online](https://fpgas.online/). Each has an FPGA, a chip that takes on any circuit, and a small computer, a Raspberry Pi, at the other end of the wires.

**A real wire found a fault that every test had missed.** Linux read 255 from an I2C program that had passed them all. I2C has a clock and a data line, and data that rises while the clock is high means "stop". My program let go of the data line first, and of the clock 0.13 µs later. That is the right order, but too soon. Only a weak resistor pulls these lines up, and the real data line needed 0.4 µs. So it was still rising when the clock was high, and my program saw a stop that nobody had sent. In the simulation, the line had risen at once.

**So I went looking for more of the same.** I let every line with such a resistor rise slowly in simulation, and ran the tests again. [Six more programs](slow-wires.md) had a fault. All are repaired, and the hardware needed no change. So give a simulated bus slow edges from the first day.

**The boards also make the simulation worth more.** They replayed 1,505 recordings of my tests and of real devices, and every output matched the simulation on every clock. Errors that I planted were all noticed. But a replay cannot show that my models of USB or Ethernet are right.

**Then it met parts and software that I did not make.** Nine of Linux's own drivers work with it over the wires. It read a real flash memory. On a sixth board, it set up a real Ethernet part with a program from the sealed list, and answered [2,000 of 2,000](../fpga/arty/README.md#results) pings that Linux sent over a real cable. That part makes the signals on the cable, not my chip's own pins. Not every live run passed, and [the results](../fpga/acorn/README.md#results) list the misses.

## 5. How I Tried to Break It

Where I can, the judge is software I did not write. And whoever builds a part does not get to approve it. I looked for faults in five ways:

**Build it twice.** One AI agent wrote the hardware from a specification. A second wrote a model from the same text, without reading the hardware. A third built [a circuit](../judge/README.md) for each invented protocol, without seeing the compiler, and all 927 pass there too.

**Prove what tests cannot reach.** A solver proved that an engine follows its text for all 4 billion instruction words, from every state, with [two exceptions](isa.md#where-the-frozen-chip-differs) that no program here meets. The netlist after layout is also [proved equal](netlist-checks.md) to the design.

**Break the chip on purpose.** A script plants faults in the hardware, and the proofs miss only five, which [change nothing](../formal/isa/faults.md) that a program can see. Then I broke gates of the finished layout, to try my own test for the first real chip. It noticed only **21%**. A new one notices [84%](../board/gates/README.md).

**Play it real devices.** I played 416 public recordings into the simulated chip. **Six programs failed that had passed every test.** One hung the bus. A controller should refuse the last byte, then stop. The one in a USB thermometer accepts it and stops. My program believed the standard, and waited forever. A standard says what a device should do, and only [a recording](recordings.md) shows what it does.

**Doubt the judge.** When sigrok and my program disagreed, I opened the data sheet. Sometimes my program was wrong. But seven of [sigrok's decoders](decoder-faults.md) turned out to have faults themselves, and [a script](../scripts/decoder_faults.py) shows each one without using my chip.

In all, 84 faults turned up in programs that had passed their tests. [All but two](firmware-verification.md) are fixed. [Every claim](evidence.md) has its run.

## 6. The Layout

![The routed layout, with the program SRAM at the lower left](images/floorplan.svg)

An early layout had too many wires. Spreading the cells out made it worse, because every wire got longer. Most long wires came from buffers that the tool had added for speed. Told to save area instead, it made all wires fit ([the story](explainers/06-making-it-route.md)). I had left this fix to the agents ([who decided what](PLAN.md#14-decision-log)).

The [layout](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51630964140) has 39,530 cells and one memory. It meets 60 MHz in the slowest corner, and passes the shuttle's precheck.

## 7. Limits

- **No silicon.** On the boards my chip plays the devices for Linux. It has met only two real parts, the flash memory and the Ethernet part.
- **Lanes know three kinds of line code.** An engine has to make any other one, and it is slower at that.
- **Functional, not compliant.** Only 6 of the 37 programs were written with the standard open. Most others were [compared later](standards.md). The Ethernet receiver takes [less jitter](../formal/timing/README.md) than the standard asks, and nothing here has had an electrical test of any kind.
- **Some judges are mine.** No outside software knows an invented protocol. And two AI agents can misread a sentence in the same way.
- **More faults are likely.** Almost every new kind of check found some ([all limits](limitations.md)).

## 8. Try It

- **In a browser:** [find the line](https://vigneshnagarajan.me/Chameleon-ASIC/), [pause a bus](https://vigneshnagarajan.me/Chameleon-ASIC/#stop) or [invent a protocol](https://vigneshnagarajan.me/Chameleon-ASIC/#invent)
- **In a minute, with only Python:** `python3 scripts/quickstart.py`
- **The debugger, on Linux:** `bash demos/wire-to-code/run.sh play`
- **On a borrowed FPGA board:** [one script](../fpga/acorn/README.md#run-it-yourself)

Thank you to Ben Devlin and Anish Singhani, who organized this competition and answered my questions, to the FPGA team at Jane Street, and to fpgas.online for the boards. Linux and GDB have met this design on a real wire. I want them to meet the chip.
