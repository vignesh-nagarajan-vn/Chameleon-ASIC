# Chameleon: From a Wrong Byte to the Line That Wrote It

<!-- The YouTube button: put the link of the video here -->
[![YouTube Demo](https://img.shields.io/badge/YouTube_Demo-FF0000?style=for-the-badge&logo=youtube&logoColor=white)](https://vigneshnagarajan.me/Chameleon-ASIC/#minute) [![Live Website](https://img.shields.io/badge/Live_Website-1a5fb4?style=for-the-badge&logo=googlechrome&logoColor=white)](https://vigneshnagarajan.me/Chameleon-ASIC/) [![Frozen Hardware](https://img.shields.io/badge/Frozen_Hardware-24292f?style=for-the-badge&logo=github&logoColor=white)](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/rtl-freeze-2) [![DOI: 10.5281/zenodo.25703353](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.25703353-1682D4?style=for-the-badge&logo=zenodo&logoColor=white)](https://doi.org/10.5281/zenodo.25703353)

**A wrong byte crosses a wire. Chameleon finds the line of code that wrote it.** It is a protocol emulator, a chip whose pins speak whatever protocol a small program describes. Its hardware was frozen, and then it learned 37 protocols I did not pick. **No chip has been made yet, but the design runs on five real FPGA boards, where Linux and GDB work with it through real wires.**

Picture a thermostat. It should sound an alarm at 80 degrees, and it keeps that limit in a memory chip. One day it asks for the limit, and the memory answers 21. The memory is fine: it returns what it was told. So somewhere, a line of code wrote a 21 over the 80. Which?

A logic analyzer shows the 21, but not the code. A debugger shows the code, but not the wire. Chameleon sits on both. It holds the wires with the 21 on them, and halts the processor through its debug port. Then GDB, the standard debugger, goes back to the write that caused it. The program logs temperatures just in front of the limit. The log has room for two, and this was the third:

![Three steps. The memory answers 21 where 80 should be, and the chip holds the clock. Now, line 37 of thermostat.c reads it. Before, line 30 wrote it, a third reading in a log for two](images/wire-to-code.svg)

This bug is my own. What I built is a chip that can be taught a protocol. The debugger came last: two of its programs, and a server on the host. The [full version](writeup-full.md) of this page is twice as long, with more of the method and of what went wrong.

## 1. A Chip That Knows No Protocol

A **protocol** is the grammar of the talk between chips: who speaks when, and how long a bit lasts. Usually each is fixed hardware. A **protocol emulator** loads a program instead. The hard part is time. A processor interrupted for a microsecond misses a bit of slow USB.

![Chameleon block diagram: host SPI interface, shared program SRAM, four engines on one pipeline, two lanes for bit-level work, and a crossbar to 19 pins](images/chameleon-block.svg)

**Four engines make the decisions.** An engine is a small processor where each instruction takes a known time. Here a UART sends a byte:

```
    pull block      side 1     ; the line rests high until a byte arrives
    set x, 7        side 0 [1] ; start bit: low for two ticks
bitloop:
    out pins, 1                ; one data bit
    jmp x--, bitloop           ; eight times
    nop             side 1     ; stop bit: high again
```

**One memory feeds all four.** The engines take turns on a single pipeline, so 1,024 words of memory hold every program, table and packet.

**Two lanes do the work on every bit**, such as checksums, extra bits after a run of equal ones, and line codes. A lane does this from register settings alone, and no protocol is in there by name. So a slow engine can still speak a fast protocol ([measured](rates.md), [read from the code](../tools/chameleon/speed/README.md)):

| Protocol | Fastest rate that passes in simulation | Words of program | Lanes |
|---|---|---|---|
| UART | 7.5 Mbit/s out, 3.75 Mbit/s in | 6 and 11 | None |
| SPI | 5 MHz as controller, 1.76 MHz as target | 9 and 22 | None |
| I2C | 625 kHz as controller, by the I2C timing rules, 833 kHz as target | 28 and 93 | None |
| CAN, a full node | 1 Mbit/s, the highest of classic CAN | 71 and 88 | Both |
| USB low speed | 1.5 Mbit/s, its only rate | 25 out, 24 in | Both |
| 10BASE-T Ethernet | 10 Mbit/s, its only rate | 57 out, 69 in | Both |

The best-known answer is the PIO of the RP2040. It is faster: up to 200 million instructions per second for each state machine, against 15 million here. But four of them share 32 words of program, with no data memory, no addition and no hardware for checksums.

The chip is written in [Hardcaml](https://github.com/janestreet/hardcaml), where a circuit is a value in an OCaml program. One source gives the Verilog for the layout and, through a small [backend](../playground/js_backend.ml), the chip that runs on the website. More is in [architecture.md](architecture.md) and [isa.md](isa.md).

## 2. An Exam I Could Not Pick

If I choose the protocols, I will choose the ones that work. **So I used a sealed list.** The logic analyzer software sigrok knows 130 protocols. Rules took out what I had already built, what only adds meaning to another protocol, and what is too fast or no protocol. 37 were left. I published the SHA-256 hash of that list, froze the chip for good, and only then opened it.

![The sealed list: 37 of 37 protocols passed, in list order](images/sealed.svg)

<!-- interactive: sealed-list -->

**All 37 pass, with new programs and no change to the chip.** Each one needs a test on the design and one on the finished layout, a sigrok decode of the chip's pins, and a check that must fail. A script applies [the rules](prereg.md), not a person.

**Then a public random number invented 1,000 more**, each with its own line code, framing, checksum and speed. A compiler, public before the number was, turns each one into a sender and a receiver. **927 run without an error**, and the other 73 are refused as too fast ([results](random-protocols/README.md)). A second AI session, which had not seen the compiler, built [a circuit for each protocol](../judge/README.md) from its data sheet alone. All 927 pass there too.

**Then the chip got no data sheet at all.** Another public number invented 1,000 protocols. The chip recorded up to 24 frames of each, and a learner, software on the host, wrote a data sheet from the times of the edges. **For 875 of the 1,000, the chip then sent new messages that the inventor's receiver accepted.** It also refused the same damaged frames as the inventor ([results](learning/README.md)):

![Protocol 312 on one wire. The chip hears edges, the learner finds a head, a length, a payload and a CRC, and the chip sends a new message that is accepted](learning/figure.svg)

**Then over real wires:** of 1,000 new ones from a Raspberry Pi, the design on FPGA boards learned **859**, and the simulation 864 ([results](../fpga/acorn/README.md#learning-from-a-real-wire)).

**What softens these numbers:**

- 19 of the 37 use loads and stores, specified four hours before the list was sealed. The sessions that built them were not given it.
- Only 6 of the 37 programs were written with the standard open. 30 were [compared later](standards.md).
- The random protocols show how far the chip bends, not that it meets a standard.
- The learner was written for this family of protocols. It gave up on 64, was wrong on 7, and 54 were too fast. In 70 of the 875 no check covers the damage, so the inventor accepts the damaged frames too, and that half of the test shows nothing.

## 3. From the Wire to the Line of Code

Programs have **breakpoints**: stop here, look, change a value, go on. I wanted that for a wire. But if one side stops, the other talks on.

I2C has a way out. A slow device may hold the clock line low, and the controller should wait. Chameleon goes in between and passes every byte on. At a breakpoint, it holds both sides. The host shows the bus to GDB as memory, so GDB can stop on a byte, change it and let it go.

This is the run I trust most. Linux asks a monitor for its name with its own driver, and the monitor is part of QEMU, an emulator. Only the bridge between the two is mine. GDB stops the bus at each letter of the name, and changes it on its way:

![Linux on the left, GDB on the right. The bus stops at each of twelve letters, GDB changes them and the checksum, and Linux reads GDB was here](images/monitor.gif)

Other buses can wait too. On a [serial line](../demos/serial-break/README.md), one Linux machine sends `rm -rf /data`, GDB changes three letters, and the other runs `ls -rl /data`. A USB device may say "nothing yet", so in the [cable of a keyboard](../demos/usb-break/README.md) GDB turns Enter into Ctrl+C.

**Simulated wires are too kind.** This demo first ran with the glitch filter off, and nobody noticed. On a real bus the clock rises slowly, and noise on the way up looks like several clocks. I only saw that when I made the wires worse on purpose. Now it runs with the filter, on [bad wires](bad-wires.md) too.

A byte does not carry the name of its sender. So one program holds the bus, and another drives the JTAG port of the processor behind it:

1. The byte arrives, and the chip holds the clock line low.
2. The processor waits for the clock. So it cannot leave the call that moves this byte.
3. The chip halts the processor over JTAG, and GDB reads the call stack.
4. Only then does the chip let go of both.

The chip does this at every byte written, because a host behind SPI is too slow. So the host has the call stack of each one. The history and GDB's answers are software on the host. The price is time: 42 ms for each byte written, instead of 0.1 ms.

**Does it work on code that I did not write?**

- **Bugs that others made.** A rule published before the first run chose 20 that the [Zephyr](https://github.com/zephyrproject-rtos/zephyr) operating system had repaired. The kernel is my stand-in. The chip stopped at all 18 that send a wrong byte. In 14, the repaired function was among the calls behind it. In 6, it was the one that sent it ([each one](../demos/real-bugs/README.md)). You must know which byte is wrong, and on nine bugs an AI with only the source did [as well](../demos/real-bugs/blind.md).
- **Programs nobody chose.** In 100 random C programs, GDB named the line the compiler noted for **3,358 of 3,364 bytes** ([method](../demos/wire-to-code/README.md#random-programs)).
- **Linux, on a real wire.** 200 more ran as Linux processes on a Raspberry Pi, with the FPGA board on its bus. GDB found the process and line behind **942 of 1,000** bytes, and after a firmware change behind **all 1,000** of 200 new ones ([rules and results](../fpga/acorn/README.md)).

**What is new.** Each part is a known idea. Another entry stops an I2C read from GDB, with its chip as one end of the bus. [Trace tools](https://repo.lauterbach.com/publications/advanced_debug_with_powerintegrator.pdf) line up pins and code, if the processor records its steps. Chameleon stops a conversation between two other devices, and needs only an ordinary debug port to follow the byte into the code. I have found no other tool that does this. It needs a bus that can wait, so not CAN or Ethernet.

## 4. Why You Can Believe It

I am a first-year college student, and I could not pay for a lab bench. So I started in simulation, and later borrowed five real FPGA boards. My own tests prove little, because they can be wrong in the same way as my chip. So I made two rules.

**The judge is software I did not write.** I wired it to the pins of the simulated chip:

| At the other end of the wires | It had to accept |
|---|---|
| Linux, with its own USB driver | The chip is a keyboard, and Linux reads the line it types ([demo](../demos/usb/README.md)) |
| Linux's network stack | The chip answers 508 of 508 pings over 10BASE-T ([demo](../demos/ping/README.md)) |
| GDB and OpenOCD | They debug a RISC-V core through its JTAG port ([demo](../demos/jtag-gdb/README.md)) |
| sigrok | It reads the pins in 280 chip tests |

**Whoever builds a part does not get to approve it.** One AI agent wrote the hardware from a specification. A second wrote a model from the same text, and never read the hardware. They are compared on every clock, and each disagreement becomes a ruling, 57 so far.

| Check | Result |
|---|---|
| The engine against its instruction set | Proved for all four billion instruction words, from every state, with [two exceptions](isa.md#where-the-frozen-chip-differs) |
| Engines and lanes against the model | 143.4 million random clocks, no mismatch left |
| Faults planted on purpose | Proofs catch 527 of 527 around the engines and 155 of 160 inside. The other 5 are harmless |
| Tests through the chip's pins | 832 of 832, reaching every line of the hardware |
| The netlist, after layout | Proved equal to the design. All 207 chip tests pass on it too |

**Then real devices proved me wrong.** I played 416 public recordings of them into the chip. **Six programs failed that had passed every test.** One hung the bus. A controller should refuse the last byte it reads, then stop. One in a USB thermometer accepts it, and stops anyway. My program believed the standard, and waited forever. All six are fixed. Of the 407 recordings with a message that sigrok can read, the chip hears everything in 373 ([results](recordings.md)). 78 faults turned up in programs that had passed, and [76 are fixed](firmware-verification.md).

**Then the design met a real wire.** It ran 11,759 times at 60 MHz on boards that [fpgas.online](https://fpgas.online/) lent me, and nine of Linux's own drivers work with it. **It also read its first real part, the flash memory of a board.** 1,505 recordings gave the same pins as the simulation on every clock. But Linux read 255 from an I2C program that had passed every test. It let the clock go 0.13 µs after the data. This wire needs 0.4 ([all results](../fpga/acorn/README.md)).

[Claims and evidence](evidence.md) links each claim to its run and says what it does not show.

## 5. The Layout

![The routed layout: the program SRAM at the lower left, logic above it and across the rest of the 8x4 tiles](images/floorplan.svg)

An early layout was short of 13,764 wire tracks. I spread the cells out, and it got worse, because every wire got longer. Most long wires came from buffers the tool added for speed. I changed one setting, to save area and not time, and all wires fit.

I had thought of a chip as cells. Here the wires decided ([the whole story](explainers/06-making-it-route.md)).

The [final layout](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51630964140) has 39,530 cells and the memory on 8x4 tiles. It meets 60 MHz with 0.890 ns to spare in the slowest corner, has no design rule errors, and passes the Tiny Tapeout precheck. Its 67 open warnings are [explained one by one](layout-margin.md).

## 6. Who Decided and Who Built

I designed Chameleon and directed its construction. AI coding agents, mostly Claude Code and some Codex, wrote the code, tests and documents. [Every session](ai-log.md) is logged. The decisions are mine, and the [log](PLAN.md#14-decision-log) marks the ones I delegated. Two that shaped the chip:

- **Short queues, but four engines.** The engines came out 50% larger than estimated. I cut the queues to the host from four words to two and kept all four engines, because a protocol can live with a short queue, but not without an engine to run on.
- **A second freeze.** The first chip had no room for tables, so a USB device needed the host to answer for it, and it was too late for a second memory. But every engine has a fixed moment to fetch an instruction, and a load or store can use it.

## 7. Limits

- **No silicon.** On the FPGA boards my chip plays the devices, and Linux is the other side. That flash memory is the only real part it has met.
- **Functional, not compliant.** USB and Ethernet have had no electrical or compliance testing. My 10BASE-T receiver is proved to accept edges that move by [8.3 ns](../formal/timing/README.md), and the standard allows 13.5 ns. A noisy line could defeat it.
- **Similar models on both sides.** Separate agents can misread a sentence in the same way. So I trust the outside judges most.
- **More faults are likely.** Almost every new kind of check found some ([all limits](limitations.md)).

## 8. Try It

- **In a browser:** [find the line](https://vigneshnagarajan.me/Chameleon-ASIC/), [pause a bus](https://vigneshnagarajan.me/Chameleon-ASIC/#stop) or [invent a protocol](https://vigneshnagarajan.me/Chameleon-ASIC/#invent)
- **In a minute, with only Python:** `python3 scripts/quickstart.py`
- **The debugger, on Linux:** `bash demos/wire-to-code/run.sh play`
- **On a borrowed FPGA board:** [one script](../fpga/acorn/README.md#run-it-yourself)

Thank you to Ben Devlin and Anish Singhani, who organized this competition and answered my questions, to the whole FPGA hardware team at Jane Street, and to fpgas.online for the boards. Linux and GDB have now met this design on a real wire. I want them to meet the chip.
