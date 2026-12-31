# Chameleon: A Chip That Learns New Protocols After It Is Made

<!-- YouTube: the video's link goes here -->
[![YouTube Demo](https://img.shields.io/badge/YouTube_Demo-FF0000?style=for-the-badge&logo=youtube&logoColor=white)](https://vigneshnagarajan.me/Chameleon-ASIC/#minute) [![Live Website](https://img.shields.io/badge/Live_Website-1a5fb4?style=for-the-badge&logo=googlechrome&logoColor=white)](https://vigneshnagarajan.me/Chameleon-ASIC/) [![Frozen Hardware](https://img.shields.io/badge/Frozen_Hardware-24292f?style=for-the-badge&logo=github&logoColor=white)](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/rtl-freeze-2) [![DOI: 10.5281/zenodo.25703352](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.25703352-1682D4?style=for-the-badge&logo=zenodo&logoColor=white)](https://doi.org/10.5281/zenodo.25703352)

**I froze a chip. Then it learned 37 protocols that I had not picked.** Chameleon is a protocol emulator: its pins speak whatever a small program describes. The hardware knows no protocol. Four small engines run the programs, and two **lanes** do the work on every bit, such as checksums, from settings. No chip has been made yet, but the frozen design runs on FPGA boards, where Linux has talked to it over real wires.

**The most surprising of these programs is a debugger. I call it From Byte to Code.** It holds the wire between two other devices with a wrong byte still on it, and asks the processor behind it which line of code is sending.

The [competition's post](https://blog.janestreet.com/protocol-emulator-asic-competition/) says that such a chip is useful for hardware debugging and reverse engineering. This debugger does the first, and a learner the second: the chip listens to an invented protocol, software on the host works out its rules, and the chip speaks it ([section 2](#2-an-exam-i-could-not-pick)).

[![The finished layout runs four programs. The wires that switch light up, and the hardware changes by 0 lines.](images/die.gif)](https://vigneshnagarajan.me/Chameleon-ASIC/inside.html)

Four programs on the finished layout, in a slowed-down simulation. Each light is a wire that switches ([look inside](https://vigneshnagarajan.me/Chameleon-ASIC/inside.html)).

**Today the wire and the code are two worlds.** Picture a thermostat that keeps its alarm limit, 80 degrees, in a memory chip. One day the memory answers 21. A logic analyzer shows that byte, but not who sent it. A debugger shows the code, but not the wire. In between, a person guesses, adds a print, and tries again. Chameleon joins them, and the question changes from "what is on the wire?" to "which line put it there?":

![Before: a person guesses. With Chameleon: the held 21 leads back to thermostat.c, line 30](images/byte-to-code.svg)

**Why should a protocol emulator do this?** Only something that speaks the protocol can hold a conversation politely, in the middle of a byte, with a pause that the protocol allows. The chip has no breakpoint hardware. This is a program, nearly all of it written after the freeze. So it is also my best proof of flexibility ([longer version](writeup-full.md)).

## 1. Four Decisions That Made the Chip

**I designed Chameleon and directed its construction.** AI coding agents, mostly Claude Code and some Codex, wrote the code, tests and documents ([every session](ai-log.md)). They worked out the options, and I chose, or left it to them ([who decided what](PLAN.md#14-decision-log)).

A **protocol** is the grammar of the talk between chips: who speaks when, how long a bit lasts.

![Block diagram: four engines, two lanes, one memory, and a crossbar to 19 pins](images/chameleon-block.svg)

### One memory, and engines that take turns

A dense block of memory gives one word per clock. Four engines that each want an instruction in every clock need four blocks, and those take 41% more memory area. **I chose one block for all four engines, and they take turns at using it.**

The price is speed: 15 million instructions a second for each. But a turn comes every four clocks, whatever the others do, so a program knows when a pin moves. This is the whole program with which a UART sends a byte, after one word of setup:

```
    pull block      side 1     ; the line rests high
    set x, 7        side 0 [1] ; start bit: low for two ticks
bitloop:
    out pins, 1                ; one data bit
    jmp x--, bitloop           ; eight times
    nop             side 1     ; stop bit: high again
```

### Lanes that know no protocol

At Ethernet's 10 Mbit/s, an engine has 1.5 instructions a bit, too few for a checksum.

But fast protocols do much the same things to a bit. Take **bit stuffing**. A receiver keeps time by the edges on the wire, so it can get lost in a long run without one. USB sends an extra 0 after six ones, and CAN an opposite bit after five equal ones. That is one circuit with two settings. Checksums and line codes work the same way, and a lane is a row of such circuits:

| Settings of the same lane | Extra bit after | Checksum | A bit on the wire is | Speed |
|---|---|---|---|---|
| USB low speed | Six ones | CRC-5 and CRC-16 | A change for 0, no change for 1 | 1.5 Mbit/s |
| CAN | Five equal bits | CRC-15 | A level | 1 Mbit/s |
| 10BASE-T Ethernet | Never | CRC-32 | An edge in the middle | 10 Mbit/s |

So Linux takes the simulated chip for a [USB keyboard](../demos/usb/README.md), and pings it over [10BASE-T](../demos/ping/README.md). Most programs need no lane ([uses](lane-matrix.md), [rates](rates.md)), and UART, SPI and I2C run [all at once](../testbench/README.md). **I chose two identical lanes over a pool of parts,** which bends further but is harder to wire.

The PIO of the RP2040 microcontroller chose speed. Its state machines are up to 13 times as fast, but four of them share 32 words, and leave addition, tables and checksums to the processors. My engines share 1,024 words and do it all.

### Shorter queues, not fewer engines

When the engines were first measured, they were 50% larger than planned. **I kept all four, and halved the queues between them and the host, from four words to two.**

A protocol can live with a short queue, because the host comes by more often. This paid off: the debugger needs two engines at once, and the translator in section 2 needs three.

### A second freeze

The first frozen chip had no room for tables, so a USB device needed the host to answer for it. But every engine has a fixed moment to fetch an instruction, and a load or store can [borrow it](explainers/08-loads-and-stores.md) without delaying the others. **I opened the design once more for this, then froze it for good** ([architecture](architecture.md), [instruction set](isa.md)).

## 2. An Exam I Could Not Pick

If I choose the protocols, I will choose the ones that work. **So I used a sealed list.** The logic analyzer software sigrok has over a hundred decoders. Written rules took out what I had already built, what is too fast, and what only adds meaning on top of another protocol. I published the SHA-256 hash of the rest, froze the chip for good, and only then opened the list.

![The sealed list: 37 of 37 protocols passed](images/sealed.svg)

<!-- interactive: sealed-list -->

**All 37 pass**, from infrared remotes to USB Power Delivery. A pass needs a test on the design and on the finished layout, a sigrok decode of the chip's own pins, and a check that must fail ([rules and results](prereg.md)).

**The list has two weak spots.** Slow protocols were tested faster than in life, with one message each [at the real rate](real-rate.md). About half of the programs use loads and stores. I had specified these [before the hash](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/commit/013606a), but their hardware came [48 seconds after it](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/commit/d921a96), and a fix later. The sessions that built it never saw the list.

**So I let a random number choose.** I published a compiler, and only then was the number drawn in public. It invented 1,000 protocols, and the compiler wrote a program for each. **927 pass, none fails, and the rest are refused as too fast** ([results](random-protocols/README.md)). A [public draw](draw/README.md) from the rest of sigrok's list passed too, all but two signal formats and one command set, and most of these sets use a known bus.

**Then I took the data sheet away.** The chip records some frames of an invented protocol, and a learner, software on the host, writes the data sheet. To pass, the chip has to send four new messages, and the inventor's own receiver must accept each:

![The chip hears edges, the learner finds the fields, and the chip sends a new message](learning/figure.svg)

On FPGA boards it learned [**859 of 1,000**](../fpga/acorn/README.md#learning-from-a-real-wire). In simulation it was [875](learning/README.md) of another thousand. The learner knows only one family, with one wire and one direction. When it fails, it has mostly given up or met a protocol that is too fast, but sometimes it is wrong.

**The chip can also translate.** It hears one invented protocol, and says the same bits in another, without help from the host. In simulation, none of 500 random pairs failed, and 29 were refused ([translator](translator/README.md)).

**Others can add a protocol.** With [the guide](adding-a-protocol.md), an AI agent new to the project added a display bus in 12 minutes ([notes](first-look.md#a-stranger-with-the-guide)).

## 3. From Byte to Code

Programs have **breakpoints**: stop, look, change a value, go on. I wanted that for a wire. But if one side stops, the other talks on. On I2C, a common bus, a slow device may hold the clock line low, and the controller should wait. Chameleon goes in between, and at a breakpoint holds both sides. GDB, the standard debugger, sees the bus as memory, so it can stop on a byte and change it. A breakpoint also works on a [serial line](../demos/serial-break/README.md) and, in simulation, in a [USB cable](../demos/usb-break/README.md).

In the simulation I trust most, Linux asks a monitor in QEMU, an emulator, for its name. Only the bridge between them is mine. GDB changes each letter on the bus:

![GDB changes each of twelve letters on the bus, and Linux reads GDB was here](images/monitor.gif)

But a byte does not name its sender. So one program holds the bus, and another drives JTAG, the debug port of the processor:

1. The byte arrives, and the chip holds the clock line low.
2. The processor waits for that clock, still inside the call that moves the byte.
3. The chip halts the processor over JTAG, and GDB reads the call stack.
4. Only then does the chip let go of both.

The chip does this at every byte written, so GDB can also go back. In the thermostat, it finds a log with room for two temperatures, right in front of the limit. The 21 was the third ([the session](../demos/wire-to-code/README.md#what-gdb-shows)).

**Most of the debugger is host software, by choice.** The chip does what must happen in time: it holds the wire and halts the processor. The host does what can wait: the history, and the talk with GDB. The price is time: a byte takes about 400 times as long, and not every device waits.

**Does it work outside my demo?** The strongest test ran on a real wire: random C programs, as Linux processes, with an FPGA board on their bus. Linux itself knows which process waits, so no JTAG is needed. GDB named the right line for **942 of 1,000** bytes. I changed the program in the chip, set the rule for a second run, and with new C programs it was **all 1,000** ([results](../fpga/acorn/README.md)). A later repair of that program has not run on a board.

**Then I tried bugs that others had made.** A rule, set first, chose 20 that the small operating system [Zephyr](https://github.com/zephyrproject-rtos/zephyr) had fixed, and 18 send a wrong byte. In simulation, the chip stopped at the wrong byte in all 18, and in 14 the repaired code was in the call stack it showed. In 6 of these it was in the very function that sent the byte. A driver is like a post office: most letters leave through one small function, and whoever wrote them is further up, mostly by one call. **The stack is the answer, not only its last line.**

In the misses, some drivers keep a value and send it later, so the stack shows the sender and not the author. Others had the fault in a macro or a table ([each bug](../demos/real-bugs/README.md)).

**What it needs.** The bus must be able to wait, so not CAN or Ethernet, and the processor must drive it itself. You must know which byte is wrong. For nine of the bugs, an AI with the source and the symptom found the line [too](../demos/real-bugs/blind.md). What Chameleon adds is a check before anybody changes the driver: change a variable in GDB, and see which byte comes out.

[Trace tools](https://repo.lauterbach.com/publications/advanced_debug_with_powerintegrator.pdf) line up pins and code if the processor records its steps. Chameleon needs only an ordinary debug port. I have looked, and found no other tool that stops a talk between two other devices and finds the code.

## 4. What Real Hardware Taught Me

I am a first-year college student without a lab. So I borrowed five boards over the internet from [fpgas.online](https://fpgas.online/). Each has an FPGA, a chip that can take on a circuit, and a small computer at the other end.

**A real wire found a fault that every test had missed.** Linux read 255 from an I2C program. On I2C, data that rises while the clock is high means "stop". My program let go of the data line first, and of the clock a moment later. But only a weak resistor pulls these lines up, and the real data line needed longer than that moment. So my program saw a stop that nobody had sent. In simulation, the line had risen at once.

**So I let every such line rise slowly in simulation,** and [six more programs](slow-wires.md) failed. All are repaired, and the hardware did not change. Give a simulated bus slow edges from the first day.

1,505 recordings, replayed inside the FPGA, matched the simulation on every clock. That cannot show that my models of USB or Ethernet are right.

**The best judges are parts and software that I did not make.** When the chip plays a memory or a clock for Linux, the judge is a driver that people use every day. Nine such drivers work with it. It also read a real flash memory. On another board, it set up a real Ethernet part and answered [2,000 of 2,000](../fpga/arty/README.md#results) pings over a cable, on which that part makes the signals. Not every live run passed ([the misses](../fpga/acorn/README.md#results), [what boards do not show](real-hardware.md#what-it-does-not-show)).

## 5. How I Tried to Break It

Whoever builds a part does not get to approve it. I looked for faults in five ways:

**Build it twice.** One AI agent wrote the hardware from a specification. A second wrote a model from the same text, without reading the hardware.

**Prove what tests cannot reach.** A solver proved that an engine follows its text for all 4 billion instruction words, from every state, with [two exceptions](isa.md#where-the-frozen-chip-differs) that no program here meets.

**Break the chip on purpose.** A script plants faults in the hardware, and the proofs miss only five, which [change nothing](../formal/isa/faults.md) that a program can see.

**Play it real devices.** I played 416 public [recordings](recordings.md) into the simulated chip. **Six programs failed that had passed every test.** One hung the bus. A controller should refuse the last byte, then stop. The one in a USB thermometer accepts it, so my program waited forever.

**Doubt the judge.** When sigrok disagreed with my program, sometimes the program was wrong. But seven of [sigrok's decoders](decoder-faults.md) have faults themselves.

In all, 84 faults turned up in programs that had passed. [All but two](firmware-verification.md) are fixed. [Every claim](evidence.md) has its run.

## 6. One Source in Hardcaml

In [Hardcaml](https://github.com/janestreet/hardcaml), a circuit is a value in an OCaml program, so another program can walk through it and print it. **One source gives the layout and the chip on the website,** and only the memory differs.

**What it made possible.** An AI session that had not seen the compiler wrote a generator. It turns the data sheet of an invented protocol into two circuits, a sender and a receiver. All 927 protocols pass with these [judges](../judge/README.md) too.

**What went wrong.** Hardcaml's own simulator was too slow for a web page: loading a breakpoint would have taken over half a minute. Now 400 lines of OCaml [print the chip as JavaScript](../playground/js_backend.ml), and it takes about a second. My first test compared only the pins, and missed 5 of 13 rules that I had broken on purpose. Random circuits, compared on every signal, caught all 15 that I broke.

A `mux` with too few entries repeats the last one, so eight reserved addresses read a status register. A chip test missed it, and [a proof](explainers/16-the-shell-proof.md) found it. It is harmless and stays.

**To copy this,** keep one source, swap only the memory, and test a new backend on random circuits, not only on your chip ([how](explainers/19-the-chip-in-a-web-page.md)).

## 7. The Layout

![The routed layout, with the program SRAM at the lower left](images/floorplan.svg)

An early layout had too many wires. Most long ones came from buffers that the tool had added for speed. Told to save area instead, it made all wires fit ([the story](explainers/06-making-it-route.md)).

The [layout](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51630964140) has 39,530 cells and one memory. It meets 60 MHz in the slowest corner, and passes the shuttle's precheck.

## 8. Limits

- **No silicon.** On the boards my chip plays the devices for Linux. It has met only two real parts, the flash memory and the Ethernet part.
- **Lanes know three kinds of line code.** An engine has to make any other one, and it is slower at that.
- **Functional, not compliant.** Only 6 of the 37 programs were written with the standard open. Most others were [compared later](standards.md). The Ethernet receiver takes [less jitter](../formal/timing/README.md) than the standard asks, and nothing here has had an electrical test.
- **Some judges are mine.** No outside software knows an invented protocol. And two AI agents can misread a sentence in the same way.
- **More faults are likely.** Almost every new kind of check found some ([all limits](limitations.md)).

## 9. Try It

- **In a browser:** [find the line](https://vigneshnagarajan.me/Chameleon-ASIC/find-the-line.html), [pause a bus](https://vigneshnagarajan.me/Chameleon-ASIC/pause-a-bus.html) or [invent a protocol](https://vigneshnagarajan.me/Chameleon-ASIC/invent-a-protocol.html)
- **In a minute, with only Python:** `python3 scripts/quickstart.py`
- **The debugger, on Linux:** `bash demos/wire-to-code/run.sh play`
- **On a borrowed FPGA board:** [one script](../fpga/acorn/README.md#run-it-yourself)

Thank you to Ben Devlin and Anish Singhani, who organized this competition and answered my questions, to the FPGA team at Jane Street, and to fpgas.online for the boards. Linux and GDB have met this design on a real wire. I want them to meet the chip.
