# Chameleon: A Chip That Learns New Protocols After It Is Made

<!-- YouTube: the video's link goes here -->
[![YouTube Demo](https://img.shields.io/badge/YouTube_Demo-FF0000?style=for-the-badge&logo=youtube&logoColor=white)](https://vigneshnagarajan.me/Chameleon-ASIC/#minute) [![Live Website](https://img.shields.io/badge/Live_Website-1a5fb4?style=for-the-badge&logo=googlechrome&logoColor=white)](https://vigneshnagarajan.me/Chameleon-ASIC/) [![Frozen Hardware](https://img.shields.io/badge/Frozen_Hardware-24292f?style=for-the-badge&logo=github&logoColor=white)](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/rtl-freeze-2) [![DOI: 10.5281/zenodo.25703352](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.25703352-1682D4?style=for-the-badge&logo=zenodo&logoColor=white)](https://doi.org/10.5281/zenodo.25703352)

**I froze a chip: from then on, only its programs could change. Then it learned 37 protocols that I had not picked,** each by a new program. Chameleon is a protocol emulator: its pins speak whatever a small program describes. No protocol is built in, only small parts that many of them share. Four engines run the programs, and two **lanes** do the work on every bit, such as checksums (**CRC**), from settings. No chip has been made yet, but the frozen design runs on FPGAs, chips that can take on any circuit. There, Linux has talked to it over real wires.

**The most surprising of these programs is a debugger. I call it From Byte to Code.** It holds the wire between two other devices with a wrong byte still on it, and asks the processor behind it which line of code is sending.

The [competition's post](https://blog.janestreet.com/protocol-emulator-asic-competition/) says that such a chip is useful for hardware debugging and reverse engineering. This debugger does the first. For the second, the chip hears an invented protocol, software on the computer beside it, the host, works out the rules, and the chip speaks it ([section 2](#2-an-exam-i-could-not-pick)).

[![The finished layout at work: each wire lights up as it switches](images/die.gif)](https://vigneshnagarajan.me/Chameleon-ASIC/inside.html)

Four programs on the finished layout, the plan of the chip, in a slowed-down simulation. Each light is a wire that switches ([look inside](https://vigneshnagarajan.me/Chameleon-ASIC/inside.html)).

**Today the wire and the code are two worlds.** Picture a thermostat that keeps its alarm limit, 80 degrees, in a memory chip. One day the memory answers 21. A logic analyzer shows that byte, but not who sent it. A debugger shows the code, but not the wire. Chameleon joins them, and the question changes from "what is on the wire?" to "which line put it there?":

![Before: a person guesses. With Chameleon: the held 21 leads back to thermostat.c, line 30](images/byte-to-code.svg)

**Why should a protocol emulator do this?** Only something that speaks the protocol can hold a conversation politely, in the middle of a byte, with a pause that the protocol allows. The chip has no breakpoint hardware. This is a program, nearly all of it written after the freeze. So it is also my best proof of flexibility ([longer version](writeup-full.md)).

## 1. Four Decisions That Made the Chip

**I designed Chameleon and directed its construction.** AI coding agents, mostly Claude Code and some Codex, wrote the code, tests and documents ([every session](ai-log.md)). They worked out the options, and I chose or delegated ([who decided what](PLAN.md#14-decision-log)).

A **protocol** is the grammar of the talk between chips: who speaks when, how long a bit lasts.

![Block diagram: four engines, two lanes, one memory, and a crossbar to 19 pins](images/chameleon-block.svg)

### One memory, and engines that take turns

A dense block of memory gives one word per clock. Four engines that each want an instruction in every clock need four such blocks, which take 41% more memory area. **I chose one block, and the engines take turns.**

The price is speed: 15 million instructions a second for each. But a turn comes every four clocks, whatever the others do, so a program knows when a pin moves. A UART is a simple serial port. This whole program sends a byte, after one word of setup:

```
    pull block      side 1     ; the line rests high
    set x, 7        side 0 [1] ; start bit: low for two ticks
bitloop:
    out pins, 1                ; one data bit
    jmp x--, bitloop           ; eight times
    nop             side 1     ; stop bit: this and the next pull
```

### Lanes that many protocols share

At Ethernet's 10 Mbit/s, an engine has 1.5 instructions a bit, too few for a checksum.

But fast protocols do much the same things to a bit. Take **bit stuffing**. A receiver keeps time by the edges on the wire, so it can get lost in a long run without one. USB sends an extra 0 after six ones, and CAN an opposite bit after five equal ones. That is one circuit with two settings. Checksums and line codes work the same way. A lane is a row of such circuits:

| Settings of the same lane | Extra bit after | Checksum | A bit on the wire is | Speed |
|---|---|---|---|---|
| USB low speed | Six ones | CRC-5 and CRC-16 | A change for 0, no change for 1 | 1.5 Mbit/s |
| CAN | Five equal bits | CRC-15 | A level | 1 Mbit/s |
| 10BASE-T Ethernet | Never | CRC-32 | An edge in the middle | 10 Mbit/s |

So Linux takes the simulated chip for a [USB keyboard](../demos/usb/README.md), and pings it over [10BASE-T](../demos/ping/README.md). Most programs need no lane ([uses](lane-matrix.md), [rates](rates.md)), and UART, SPI and I2C run [all at once](../testbench/README.md). A free pool of parts would be more flexible, but harder to wire. **So I chose two identical lanes.**

The PIO of the RP2040 microcontroller chose speed. Its state machines are up to 13 times as fast as my engines, but four of them share 32 words, and leave addition and tables to the processors. Mine do both, in 1,024 words.

### Shorter queues, not fewer engines

When the engines were first measured, they were 50% larger than planned. **I kept all four, and halved the queues between them and the host.**

A short queue is enough, because the host comes by more often. And the debugger needs two engines at once.

### A second freeze

The first frozen chip had no room for tables, so a USB device needed the host to answer for it. But every engine has a fixed moment to fetch an instruction, and a load or store can [borrow it](explainers/08-loads-and-stores.md) without delaying the others. **I opened the design once more for this, then froze it for good** ([architecture](architecture.md), [instruction set](isa.md)).

## 2. An Exam I Could Not Pick

If I choose the protocols, I choose what works. **So I used a sealed list.** The logic analyzer software sigrok has over a hundred decoders. Written rules took out what I had already built, what is too fast, and what only adds meaning on top of another protocol. I published the SHA-256 hash of the rest, froze the chip for good, and only then opened the list.

![The sealed list: 37 of 37 protocols passed](images/sealed.svg)

<!-- interactive: sealed-list -->

**All 37 pass**, from infrared remotes to USB Power Delivery. A pass needs a test on the design and on the gates of the finished layout, without delays, a sigrok decode of the chip's own pins, and a check that must fail ([rules and results](prereg.md)).

**The list has two weak spots.** Slow protocols were tested faster than in life, with one message each [at the real rate](real-rate.md). About half of the programs use loads and stores. I had specified these [before the hash](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/commit/013606a), but their hardware came [48 seconds after it](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/commit/d921a96), and a fix later.

**A public draw had no such gap.** Three days after the freeze, it picked 19 more signal formats. 17 pass, one of them later ([draw](draw/README.md)).

**So I let a random number choose.** I published a compiler, and only then was the number drawn in public. It invented 1,000 protocols, and the compiler wrote a program for each. **927 pass, none fails, and the rest are refused as too fast** ([results](random-protocols/README.md)).

**Then I took the data sheet away.** The chip records some frames of an invented protocol, and a learner, software on the host, writes the data sheet. To pass, the chip has to send four new messages, and the inventor's own receiver must accept each:

![The chip hears edges, the learner finds the fields, and the chip sends a new message](learning/figure.svg)

On FPGA boards it learned [**859 of 1,000**](../fpga/acorn/README.md#learning-from-a-real-wire). In simulation it was [875](learning/README.md) of another thousand. The learner knows only one family, with one wire and one direction. When it fails, it has mostly given up or met a protocol that is too fast, but sometimes it is wrong.

## 3. From Byte to Code

Programs have **breakpoints**: stop, look, change a value, go on. I wanted that for a wire. But if one side stops, the other talks on. On I2C, a slow device may hold the clock line low, and the controller should wait. Chameleon goes in between, and at a breakpoint holds both sides. GDB, the standard debugger, sees the bus as memory, so it can stop on a byte and change it. A breakpoint also works on a [serial line](../demos/serial-break/README.md) and, in simulation, in a [USB cable](../demos/usb-break/README.md).

In the simulation I trust most, Linux asks a monitor in QEMU, an emulator, for its name. Only the bridge between them is mine. GDB changes each letter on the bus:

![GDB changes each of twelve letters on the bus, and Linux reads GDB was here](images/monitor.gif)

But a byte does not name its sender. So one program holds the bus, and another drives JTAG, the debug port of the processor:

1. The byte arrives, and the chip holds the clock line low.
2. The processor waits for that clock, still inside the call that moves the byte.
3. The host asks for a halt, the chip carries the JTAG signals, and GDB reads the call stack.
4. Only then does the chip let go of both.

The chip does this at every byte written, so GDB can also go back. In the thermostat, it finds a log with room for two temperatures, right in front of the limit. The 21 was the third ([the session](../demos/wire-to-code/README.md#what-gdb-shows)).

**Why not a spare microcontroller?** It could hold the clock line too. I have not tried that. Chameleon shows that a frozen chip can take on this job, with no hardware made for it. The price is time: a byte takes about 400 times as long.

**Does it work outside my demo?** On a real wire, random C programs ran as Linux processes, with the design on an FPGA in their bus. It played the devices there too. Linux itself knows which process waits, so no JTAG is needed. GDB named the right line for **942 of 1,000** bytes. I changed the program in the chip, set a rule, and with new C programs it was **all 1,000** ([results](../fpga/acorn/README.md)). By then I knew the cause of the misses, so 942 is the number to judge by. A later repair gave [998](../fpga/acorn/again/RESULTS.md).

**Most products let an I2C block move the bytes.** Then the processor does something else when the wire stops. But the thread that asked mostly still waits in its call, because the chip does not let its transfer end. So the debugger asks the operating system who waits. In a simulation with Zephyr's own kernel, two such blocks and three threads, it named the right line for **719 of 731** bytes of random programs. For 11 it said that it could not tell, and one line was wrong ([how](../demos/i2c-block/README.md)).

**Then I tried bugs that others had made.** A rule, set first, chose 20 that the small operating system [Zephyr](https://github.com/zephyrproject-rtos/zephyr) had fixed, and 18 send a wrong byte. In simulation, and then [in one FPGA](../fpga/debugger/README.md) with the processor and a model of each device, the chip stopped at all 18, and in 14 the repaired code was in the call stack. In 6 of these it was in the function that sent the byte. A driver is like a post office: most letters leave through one small function, and their author is further up ([each bug](../demos/real-bugs/README.md)).

**In the other four, the author had left the stack.** So now the host runs the program again, with the recorded bytes as its input, and goes back from a byte to the lines that made it. I built this for those four, so I tried it on 24 other bugs, in simulation. The repaired code was on the stack in 16, and in this chain of lines in **23** ([who computed this byte](../demos/author/README.md)).

![The call stack shows who sends the byte. The way back finds the table that it came from](images/who-computed.svg)

**Which byte is wrong?** You must know it, or have a recording from when it worked. Then the chip stops at the first byte that differs ([how well](../demos/suspect/README.md)).

**Would reading the source do?** I made five programs in which the source should not settle it. All 10 fresh AI readers with the debugger named the right line. With the source alone it was [7 of 10](../demos/needed/README.md), more than I had expected, but less sure of it.

**The bus must be able to wait,** so not CAN or Ethernet. Where it can, more is possible. While Linux talked, an engine got [another program](../demos/live-swap/README.md) in the middle of a transfer, 1,000 times, and no reading was lost.

Lining up pins and code is not new: [trace tools](https://repo.lauterbach.com/publications/advanced_debug_with_powerintegrator.pdf) do it if the processor records its steps.

## 4. What Real Hardware Taught Me

I am a first-year college student without a lab. So I borrowed five FPGA boards over the internet from [fpgas.online](https://fpgas.online/), each with a small computer beside it.

**A real wire found a fault that every test had missed.** Linux read 255 from an I2C program. On I2C, data that rises while the clock is high means "stop". My program let go of the data line first, and of the clock a moment later. But only a weak resistor pulls these lines up, and the real data line needed longer. So my program saw a stop that nobody had sent. In simulation, the line had risen at once.

**So I let every such line rise slowly in simulation,** and [six more programs](slow-wires.md) failed. All are repaired, without new hardware.

**The best judges are parts and software that I did not make.** When the chip plays a memory or a clock for Linux, the judge is a driver that people use every day. Nine work with it. It also read a real flash memory. On another board, it set up a real Ethernet part and answered [2,000 of 2,000](../fpga/arty/README.md#results) pings over a cable, on which that part makes the signals. Not every live run passed ([the misses](../fpga/acorn/README.md#results), [what boards do not show](real-hardware.md#what-it-does-not-show)).

## 5. How I Tried to Break It

**Build it twice.** One AI agent wrote the hardware from a specification. A second wrote a model from the same text, without reading the hardware.

**Prove what tests cannot reach.** A solver proved that an engine follows its text for all 4 billion instruction words, from every state, with [two exceptions](isa.md#where-the-frozen-chip-differs) that no program here meets.

**Break the chip on purpose.** A script plants faults in the hardware. Proofs catch all 527 outside the engines and lanes, and 155 of 160 random ones in the engines. The other five [change nothing](../formal/isa/faults.md) that a program can see. For the lanes, [random tests](mutation-core.md) do this job.

**Play it real devices.** I played 416 public [recordings](recordings.md) into the simulated chip. sigrok hears messages in 407, and in 373 of these the chip now hears every one. **At first, six programs failed that had passed every test.** One waited forever, because the controller in a USB thermometer does not end a read as the standard says.

**Ask who can be late.** For 160 of 161 programs, [a script](../formal/ontime/README.md) says what a slow host delays, and when it must answer. It led to 26 faults, listed there.

In all, 85 faults turned up in programs that had passed. [All but two](firmware-verification.md) are fixed. [Every claim](evidence.md) has its run.

## 6. One Source in Hardcaml

In [Hardcaml](https://github.com/janestreet/hardcaml), a circuit is a value in an OCaml program, so another program can walk through it and print it. **One source gives the layout and the chip on the website,** and only the memory differs.

**What it made possible.** A generator turns the data sheet of an invented protocol into two circuits, a sender and a receiver. The AI session that wrote it had not seen the compiler. All 927 pass with these [judges](../judge/README.md) too.

**What went wrong.** Hardcaml's own simulator was too slow for a web page: loading a breakpoint would have taken over half a minute. Now 400 lines of OCaml [print the chip as JavaScript](../playground/js_backend.ml), and it takes about a second. My first test compared only the pins, and missed 5 of 13 planted faults. Random circuits, compared on every signal, caught all 15.

I met a trap. In a `mux`, a number picks one value from a list. My list was too short, and Hardcaml then repeated the last value, without an error. So eight unused addresses showed a status register, not 0. [A proof](explainers/16-the-shell-proof.md) found it. It is harmless, but fill such a list to its end.

**To copy this,** keep one source, swap only the memory, and test whatever prints it on random circuits, not only on your chip ([how](explainers/19-the-chip-in-a-web-page.md)).

## 7. The Layout

![The routed layout, with the program SRAM at the lower left](images/floorplan.svg)

An early layout had too many horizontal wires for its metal. Most came from extra cells that the tool had added for speed. Told to save area instead, it made all wires fit ([the story](explainers/06-making-it-route.md)).

The [layout](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51630964140) has 39,530 cells and one memory. It meets 60 MHz for a slow, hot chip at low voltage, and passes Tiny Tapeout's checks. With wires 10% worse than nominal, it [just misses](layout-margin.md#worse-wires).

## 8. Limits

- **No silicon.** On the boards my chip plays the devices for Linux. It has met only two real parts, the flash memory and the Ethernet part.
- **Lanes know three kinds of line code.** An engine has to make any other one, and it is slower at that.
- **Functional, not compliant.** Only 6 of the 37 programs were written with the standard open. Most others were [compared later](standards.md). The Ethernet receiver takes [less jitter](../formal/timing/README.md) than the standard asks, and nothing here has had an electrical test.
- **Some judges are mine.** No outside software knows an invented protocol.
- **More faults are likely.** Almost every new kind of check found some ([all limits](limitations.md)).

## 9. Try It

- **In a browser:** [find the line](https://vigneshnagarajan.me/Chameleon-ASIC/find-the-line.html), [pause a bus](https://vigneshnagarajan.me/Chameleon-ASIC/pause-a-bus.html) or [invent a protocol](https://vigneshnagarajan.me/Chameleon-ASIC/invent-a-protocol.html)
- **Add a protocol:** [the guide](adding-a-protocol.md)
- **In a minute, with only Python:** `python3 scripts/quickstart.py`
- **The debugger, on Linux:** `bash demos/wire-to-code/run.sh play`
- **On a borrowed FPGA board:** [one script](../fpga/acorn/README.md#run-it-yourself)

Thank you to Ben Devlin and Anish Singhani, who organized this competition and answered my questions, to the FPGA team at Jane Street, and to fpgas.online for the boards. Linux and GDB have met this design on a real wire. I want them to meet the chip.
