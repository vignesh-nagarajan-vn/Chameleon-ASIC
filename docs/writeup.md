# Chameleon: A Chip That Learns New Protocols After It Is Made

<!-- YouTube: the video's link goes here -->
[![YouTube Demo](https://img.shields.io/badge/YouTube_Demo-FF0000?style=for-the-badge&logo=youtube&logoColor=white)](https://vigneshnagarajan.me/Chameleon-ASIC/#minute) [![Live Website](https://img.shields.io/badge/Live_Website-1a5fb4?style=for-the-badge&logo=googlechrome&logoColor=white)](https://vigneshnagarajan.me/Chameleon-ASIC/) [![Frozen Hardware](https://img.shields.io/badge/Frozen_Hardware-24292f?style=for-the-badge&logo=github&logoColor=white)](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/rtl-freeze-2) [![DOI: 10.5281/zenodo.25703352](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.25703352-1682D4?style=for-the-badge&logo=zenodo&logoColor=white)](https://doi.org/10.5281/zenodo.25703352)

**I froze a chip. Then it learned 37 protocols that I had not picked.** Chameleon is a protocol emulator: its pins speak whatever a small program describes. The list was sealed before the freeze and opened after it. The chip learns by getting a new program. No chip has been made yet, but the frozen design has 11,759 recorded runs on five real FPGA boards, at 60 MHz.

[![The finished layout of the chip runs four programs one after another: UART, USB, a USB charger, and a breakpoint that stops a wire. The wires that switch light up, and the signal on the pins runs below. The hardware changes by 0 lines.](images/die.gif)](https://vigneshnagarajan.me/Chameleon-ASIC/inside.html)

The finished layout runs four programs, in a slowed-down simulation of its netlist. Each light is a wire that switches ([look inside](https://vigneshnagarajan.me/Chameleon-ASIC/inside.html)).

**It can also stop a wire, and name the line of code behind a wrong byte.** Picture a thermostat. It should sound an alarm at 80 degrees, and keeps that limit in a memory chip. One day it asks for the limit, and the memory answers 21. So a line of code wrote a 21 over the 80. Which?

A logic analyzer shows the 21, but not the code. A debugger shows the code, but not the wire. Chameleon sits on both. It holds the wires with the 21 on them, and halts the processor through its debug port. Then GDB, the standard debugger, goes back to the write that caused it. In that memory, the program has room for two old temperatures, right in front of the limit. The 21 was the third:

![The memory answers 21, not 80. Line 37 of thermostat.c reads it, and line 30 wrote it](images/wire-to-code.svg)

This bug is my own, and section 3 has bugs that others made. The debugger came last: 233 words of program for the chip, and a server on the host that answers GDB. **The hardware never changed, and it kept learning** ([longer version](writeup-full.md)).

## 1. The Chip, and Why It Has This Shape

A **protocol** is the grammar of the talk between chips: who speaks when, and how long a bit lasts. Usually each is fixed hardware. Here it is a program, and the hard part is time: a processor interrupted for a microsecond misses a bit of slow USB.

![Block diagram: four engines, two lanes, one memory, and a crossbar to 19 pins](images/chameleon-block.svg)

**Four engines make the decisions.** In an engine, each instruction takes a known time. After one word of setup, a UART sends a byte:

```
    pull block      side 1     ; the line rests high until a byte arrives
    set x, 7        side 0 [1] ; start bit: low for two ticks
bitloop:
    out pins, 1                ; one data bit
    jmp x--, bitloop           ; eight times
    nop             side 1     ; stop bit: high again
```

**Two lanes do the work on every bit.** An engine runs 15 million instructions a second. At Ethernet's 10 Mbit/s that is 1.5 a bit, too few for a checksum. A lane does checksums, line codes and clock recovery, and the engine handles words. Compare the first two rows ([measured](rates.md)):

| Protocol | Fastest rate in simulation | Words of program | Lanes | Judged by |
|---|---|---|---|---|
| UART, engine alone | 7.5 Mbit/s out, 3.75 in | 6 and 11 | None | sigrok |
| UART, through lanes | 30 Mbit/s, the chip to itself, no framing check | 4 and 4 | Both | sigrok |
| SPI | 5 MHz as controller, 1.76 as target | 9 and 22 | None | sigrok |
| I2C | 625 kHz as controller, 833 as target | 28 and 97 | None | sigrok, Linux |
| CAN, a full node | 1 Mbit/s, the highest of classic CAN | 71 and 88 | Both | sigrok |
| USB low speed | 1.5 Mbit/s, its only rate | 25 and 24 | Both | sigrok, Linux |
| 10BASE-T Ethernet | 10 Mbit/s, its only rate | 57 and 69 | Both | Linux |

**A lane knows no protocol by name**, only settings. [136 of the 158 programs](lane-matrix.md) in my library need none. UART, SPI and I2C also run at once: in 2,000 random rounds, 113,310 bytes and words crossed the pins, and [none was wrong](../testbench/README.md).

**One memory holds everything.** The engines take fixed turns on a single pipeline, so one memory of 1,024 words feeds all four. Four separate ones would take 41% more memory area. A load or store [uses a turn](explainers/08-loads-and-stores.md) of its own engine, so it never delays another.

The best-known answer, the PIO of the RP2040, chose speed: up to 200 million instructions per second for each state machine. But four of them share 32 words, and leave addition, tables and checksums to the processors. I gave up speed to do all of this on the chip.

The chip is written in [Hardcaml](https://github.com/janestreet/hardcaml). One source gives the layout and the chip on the website ([architecture](architecture.md), [instruction set](isa.md)).

## 2. An Exam I Could Not Pick

If I choose the protocols, I will choose the ones that work. **So I used a sealed list.** The logic analyzer software sigrok has 130 decoders. Written rules took out 93, such as what I had already built, what is too fast, and what only adds meaning on top of another protocol. I published the SHA-256 hash of the other 37, froze the chip for good, and only then opened it.

![The sealed list: 37 of 37 protocols passed, in list order](images/sealed.svg)

<!-- interactive: sealed-list -->

**All 37 pass**, from infrared remotes and RFID tags to LIN, HDMI-CEC and USB Power Delivery. A pass needs a test on the design and on the finished layout, a sigrok decode of the chip's pins, and a check that must fail ([rules and results](prereg.md)).

**The list has two weak spots.** 23 slow protocols were tested faster than in life, and ran one message each [at the real rate](real-rate.md). 19 programs use loads and stores. I specified those [four hours before the hash](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/commit/013606a), and committed their hardware [48 seconds after it](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/commit/d921a96). The sessions that built it were not given the list. A bug fix followed six hours later. All of this was before the list was opened.

**So I took more exams, on frozen hardware.** I published the rules of each before its random number existed, and never add them up:

| Exam | Who chose | Passed | The rest |
|---|---|---|---|
| Sealed list | My written rules | **37 of 37** | None |
| [Public draw](draw/README.md), signal formats | sigrok's catalogue | **17 of 19** | 1 too slow, 1 decoder fault |
| Public draw, command sets | sigrok's catalogue | **55 of 56** | 1 decoder fault |
| [Invented](random-protocols/README.md), data sheet given | A random number | **927 of 1,000** | None failed, 73 refused as too fast |
| [Invented](learning/README.md), no data sheet | A random number | **875 of 1,000** | 64 given up, 7 wrong, 54 refused |

**In the draw,** the number set only the order. 8 of 17 formats are simple, and one came five days late. Most command sets use a known bus.

**The invented protocols** differ in line code, framing, checksum and speed. A compiler writes the program. A second AI session, which had not seen it, built [a circuit for each](../judge/README.md) from its data sheet alone. All 927 pass there too. A [second number](../judge/second-number/README.md) gave 938 of 1,000, and none failed.

**The chip can also translate.** It hears one invented protocol on one pin, and says the same bits in another on a second pin, without the host. It carries bits, not their meaning. In simulation, **471 of 500** random pairs pass, the other 29 are refused, and [none failed](translator/README.md).

**In the last exam, the chip has to listen.** It records up to 24 frames of a protocol, and a learner, software on the host, writes the data sheet. To pass, the chip then sends four new messages, and the inventor's own receiver must accept each:

![The chip hears edges, the learner finds the fields, and the chip sends a new message](learning/figure.svg)

Of 1,000 others, the boards learned **859** over real wires, the simulation 864 ([results](../fpga/acorn/README.md#learning-from-a-real-wire)). The learner knows one family: one wire, one direction.

**And it works without me.** An AI agent that had never seen the project got a copy, [the guide](adding-a-protocol.md) and a description of a two-wire display bus. 12 minutes later, its program of 20 words had passed its own test at the chip's pins ([notes](first-look.md#a-stranger-with-the-guide)).

## 3. From the Wire to the Line of Code

Programs have **breakpoints**: stop, look, change a value, go on. I wanted that for a wire. But if one side stops, the other talks on. I2C has a way out: a slow device may hold the clock line low, and the controller should wait. Chameleon goes in between, passes every byte on, and at a breakpoint holds both sides. GDB sees the bus as memory, so it can stop on a byte and change it. Only one test here had a real wire.

In the simulation I trust most, Linux asks a monitor for its name with its own driver. The monitor is part of QEMU, an emulator, and only the bridge between the two is mine. GDB stops the bus at each letter of the name and changes it on its way:

![GDB changes each of twelve letters on the bus, and Linux reads GDB was here](images/monitor.gif)

On a [serial line](../demos/serial-break/README.md) with flow control, GDB turns `rm -rf` into `ls -rl`, and in a [USB cable](../demos/usb-break/README.md) Enter into Ctrl+C.

But a byte does not name its sender. So one program holds the bus, and another drives JTAG, the debug port of the processor behind it:

1. The byte arrives, and the chip holds the clock line low.
2. The processor waits for that clock, still inside the call that moves the byte.
3. The chip halts the processor over JTAG, and GDB reads the call stack.
4. Only then does the chip let go of both.

The chip does this at every byte written. So the host has each call stack, and GDB can go back to it. The price is 42 ms for a byte, not 0.1 ms.

**Does it work on code that I did not write?**

- **Programs nobody chose.** In 100 random C programs, GDB named the line the compiler noted for **3,358 of 3,364 bytes** ([method](../demos/wire-to-code/README.md#random-programs)).
- **Linux, on a real wire.** 200 more ran as Linux processes on a Raspberry Pi, with an FPGA board on its bus. GDB named the right line for **942 of 1,000** bytes. I changed the program in the chip, and with 200 new C programs it was **all 1,000** ([rules and results](../fpga/acorn/README.md)).
- **Bugs that others made.** A rule, set before the first run, chose 20 that [Zephyr](https://github.com/zephyrproject-rtos/zephyr), a small operating system, had repaired. 18 send a wrong byte. The chip stopped at each. In 14, the repaired code was on the call stack: 6 times where the byte was sent, 8 further up ([each one](../demos/real-bugs/README.md)).

**What it needs.** The bus must be able to wait, so not CAN or Ethernet, and the processor must drive it itself. You must know which byte is wrong. The history and GDB's answers are host software. For nine of the bugs, an AI with the source and the symptom found the line [too](../demos/real-bugs/blind.md).

**What is new.** Each part is known. [Trace tools](https://repo.lauterbach.com/publications/advanced_debug_with_powerintegrator.pdf) line up pins and code if the processor records its steps. Chameleon stops a talk between two other devices, and follows the byte into the code through an ordinary debug port. I have found no other tool that does this.

## 4. What Real Boards Added

I am a first-year college student, and I could not pay for a lab. So I borrowed five boards over the internet from [fpgas.online](https://fpgas.online/). Each has an FPGA, a chip that takes on any circuit, and a Raspberry Pi at the other end of the wires.

| On five boards | Runs |
|---|---|
| Recordings, 1,505 on each board, compared on every clock | 7,525 |
| Recordings with one planted error, all noticed | 2,400 |
| Invented protocols to learn from a real wire | 1,000 |
| Random C programs, traced from the wire to a line | 400 |
| Tests with Linux, GDB and the self-test | 414 |
| Tests with a flash memory, `pymodbus` and `ir-ctl` | 20 |
| **Together** | **[11,759](../fpga/acorn/README.md#results)** |

The first two rows, 9,925 runs, are replays inside the FPGA. The other 1,834 are live tests, all but 31 over real wires. The sum says how much was run, not how well it went: 398 of the 414 passed, and 859 of the 1,000 were learned.

**A real wire found a fault that every test had missed.** Linux read 255 from an I2C program that had passed them all. It let the clock go 0.13 µs after the data. A simulated line rises at once, and this one needs 0.4 µs. Now the program waits, and the hardware needed no change.

**The boards also make the simulation worth more.** The 1,505 recordings include the tests of all 37 sealed protocols, of the draw, and of all 927 random ones that run. All 24 output bits matched the simulation on every clock, 7.5 billion on each board. But a replay cannot show that my models of USB or Ethernet are right, and an FPGA is not the final chip.

**Live, over the wires,** nine of Linux's own drivers work. `pymodbus` got 1,000 right answers. A real flash memory was read without error.

**On a sixth board, it met a real Ethernet part.** The chip set it up with a program from the sealed list. Then Linux pinged the chip over a real cable, and [2,000 of 2,000](../fpga/arty/README.md#results) pings were answered. That part makes the signals on the cable, not my chip's own pins.

## 5. Why You Can Believe It

My own tests can be wrong in the same way as my chip. So I made two rules.

**Where I can, the judge is software I did not write.** In simulation, Linux sees a [USB keyboard](../demos/usb/README.md). Its network stack got [508 of 508 pings](../demos/ping/README.md) answered over 10BASE-T. GDB and OpenOCD debug a [RISC-V core](../demos/jtag-gdb/README.md) whose JTAG port the chip drives. sigrok reads the pins in 280 chip tests.

**Whoever builds a part does not get to approve it.** One AI agent wrote the hardware from a specification. A second wrote a model from the same text, without reading the hardware. They agree on every one of 71.7 million random clocks.

| Check | Result |
|---|---|
| The engine against its text | Proved for all 4 billion instruction words, from every state, with [two exceptions](isa.md#where-the-frozen-chip-differs) that no program here meets |
| Faults planted on purpose | Proofs catch 527 of 527 in the host port and crossbar, 155 of 160 in the engines. 5 are harmless |
| Tests at the chip's pins | 832 of 832, two of which show known limits. They reach every line of the hardware |
| The netlist, after layout | Proved equal to the design, and it passes 207 chip tests |

**Then real devices proved me wrong.** I played 416 public recordings into the chip. **Six programs failed that had passed every test.** One hung the bus. A controller should refuse the last byte, then stop. The one in a USB thermometer accepts it and stops. My program believed the standard, and waited forever. All six are fixed. The chip now hears everything in 373 of the 407 recordings with a message ([results](recordings.md)).

In all, 78 faults turned up in programs that had passed. [76 are fixed](firmware-verification.md), two are documented. [Claims and evidence](evidence.md) links each claim to its run.

## 6. The Layout, and Who Decided What

![The routed layout, with the program SRAM at the lower left](images/floorplan.svg)

An early layout had too many wires. I spread the cells out, and it got worse: every wire got longer. Most long wires came from buffers that the tool had added for speed. I told it to save area, and all wires fit. Here the wires decided, not the cells ([the story](explainers/06-making-it-route.md)).

The [layout](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51630964140) has 39,530 cells and one memory on 8x4 tiles. It meets 60 MHz with 0.890 ns to spare, and passes the shuttle's precheck.

**I designed Chameleon and directed its construction.** AI coding agents, mostly Claude Code and some Codex, wrote the code, tests and documents. [Every session](ai-log.md) is logged. The [log](PLAN.md#14-decision-log) says which decisions I made and which I delegated. When the engines came out 50% too large, I kept all four and halved the queues to the host. A protocol can live with a short queue, but not without an engine.

## 7. Limits

- **No silicon.** On the boards my chip plays the devices for Linux. It has met only two real parts, the flash memory and the Ethernet part.
- **Functional, not compliant.** Only 6 of the 37 programs were written with the standard open. 30 more were [compared later](standards.md). USB and Ethernet have had no electrical tests. The Ethernet receiver takes [8.3 ns](../formal/timing/README.md) of jitter, not the 13.5 ns of the standard.
- **Some judges are mine.** No outside software knows an invented protocol. And two AI agents can misread a sentence in the same way.
- **More faults are likely.** Almost every new kind of check found some ([all limits](limitations.md)).

## 8. Try It

- **In a browser:** [find the line](https://vigneshnagarajan.me/Chameleon-ASIC/), [pause a bus](https://vigneshnagarajan.me/Chameleon-ASIC/#stop) or [invent a protocol](https://vigneshnagarajan.me/Chameleon-ASIC/#invent)
- **In a minute, with only Python:** `python3 scripts/quickstart.py`
- **The debugger, on Linux:** `bash demos/wire-to-code/run.sh play`
- **On a borrowed FPGA board:** [one script](../fpga/acorn/README.md#run-it-yourself)

Thank you to Ben Devlin and Anish Singhani, who organized this competition and answered my questions, to the FPGA team at Jane Street, and to fpgas.online for the boards. Linux and GDB have met this design on a real wire. I want them to meet the chip.
