# Chameleon: From a Wrong Byte to the Line That Wrote It

**A wrong byte crosses a wire. Chameleon finds the line of code that wrote it.** It is a protocol emulator, a chip whose pins speak whatever protocol a small program describes. Its hardware was frozen, and then it learned 37 protocols I did not pick.

Picture a thermostat. It should sound an alarm at 80 degrees, and it keeps that limit in a small memory chip next to the processor. The two talk over a pair of wires. One day the thermostat asks for the limit, and the memory answers 21. The memory is not broken: it returns exactly what it was told to store. So somewhere in the program, a line of code wrote a 21 over the 80. Which one?

The usual tools each see half of this. A logic analyzer shows the 21 on the wire, but not the code behind it. A debugger shows the code, but not the wire. Chameleon sits on both. It holds the wires with the 21 on them, and halts the processor through its debug port. GDB, the standard debugger, shows the function that asked for the limit. Then it goes back to the write that spoiled it, because the stack of every write was saved. The 21 is a temperature. The program logs its readings just in front of the limit. That log has room for two, and this was the third:

![Three steps. On the wire, the memory chip answers 21 where 80 should be, and the chip holds the clock. Now, update_alarm at thermostat.c line 37 reads it. Before, log_reading at line 30 wrote it, as the third entry in a log for two](images/wire-to-code.svg)

The debugger came last. What I built is a chip that can be taught a protocol. The debugger is two programs for it, and a server on the host that answers GDB. One program has 3 words. The other has 230, and was written the day after the hardware was frozen. This page tells what the chip is, how it was examined, where its limits are, and why you can believe any of it. **Everything here is simulation.**

## 1. What a Protocol Is

A **protocol** is the grammar of the talk between chips: who speaks when, how long a bit lasts, how a message begins and ends. Usually each one is a fixed block of hardware, chosen before the chip is made. A **protocol emulator** turns that around. Load a small program, and its pins speak whatever it says. The hard part is time. A processor that is interrupted for one microsecond has missed a whole bit, even on the slowest USB.

The best-known answer is the PIO of the RP2040 microcontroller: tiny state machines with exact timing. I started there:

| | PIO ([RP2040 data sheet](https://datasheets.raspberrypi.com/rp2040/rp2040-datasheet.pdf), chapter 3) | Chameleon |
|---|---|---|
| Program memory | 32 words for four state machines, twice | 1,024 words for four engines |
| Data memory | None | The same 1,024 words |
| Arithmetic | Counts down, inverts, tests if equal | Adds, subtracts, masks, compares |
| A bus that hangs | Hangs the state machine | Ends a wait after a set time |
| Checksums, line codes | By instruction, bit by bit | Two lanes do them in hardware |
| Instructions per second | Up to 200 million each | 15 million each |

PIO also has two processors and a DMA beside it. Chameleon's host is behind an SPI link, so its engines manage alone.

## 2. A Chip That Knows No Protocol

![Chameleon block diagram: host SPI interface, shared program SRAM, four engines on one pipeline, two lanes for bit-level work, and a crossbar to 19 pins](images/chameleon-block.svg)

**Four engines make the decisions.** An engine is a very small processor in which every instruction takes a known time, so a program knows exactly when an edge appears on a pin. Here a UART sends one byte: a start bit, eight data bits and a stop bit.

```
    pull block      side 1     ; the line rests high until a byte arrives
    set x, 7        side 0 [1] ; start bit: low for two ticks
bitloop:
    out pins, 1                ; one data bit
    jmp x--, bitloop           ; eight times
    nop             side 1     ; stop bit: high again
```

`side` moves a pin in the same instruction, and `[1]` waits one more tick, the time unit of an engine.

**One memory feeds all four.** The engines take turns on a single pipeline, each at 15 million instructions per second, a quarter of the 60 MHz clock. So one memory of 1,024 words is enough for all. Programs, tables and network packets lie side by side in it.

**Two lanes do the work on every bit.** Some work would eat up an engine: a checksum (**CRC**), the extra bit after a run of equal ones (**bit stuffing**), or a **line code** such as Manchester, with an edge in each bit. A lane does all of this from register settings, and also recovers the sender's clock. No protocol is in there by name. So a slow engine can still speak a fast protocol ([measured](rates.md), and [read from the code](../tools/chameleon/speed/README.md)):

| Protocol | Fastest rate that passes in simulation | Words of program | Lanes |
|---|---|---|---|
| UART | 7.5 Mbit/s out, 3.75 Mbit/s in | 6 and 11 | None |
| SPI | 5 MHz as controller, 1.76 MHz as target | 9 and 22 | None |
| I2C | 625 kHz as controller, 833 kHz as target | 28 and 93 | None |
| CAN, a full node | 1 Mbit/s, the highest of classic CAN | 71 and 88 | Both |
| USB low speed | 1.5 Mbit/s, its only rate | 25 out, 24 in | Both |
| 10BASE-T Ethernet | 10 Mbit/s, its only rate | 57 out, 69 in | Both |

A **crossbar** connects engines and lanes to 19 pins, and a host loads the programs over SPI. The design is written in Hardcaml, for a Tiny Tapeout shuttle in IHP's 130 nm process, at the largest size it offers. More is in [architecture.md](architecture.md), [isa.md](isa.md) and [four steps to a new protocol](adding-a-protocol.md).

## 3. No Lab, So I Built One

I am a first-year college student, and I could not pay for a lab bench: no FPGA board, no logic analyzer, no drawer of parts to test against. What I had was a laptop. But a simulation with only my own tests proves little, because my tests can be wrong in the same way as my chip. So I looked for software that has never heard of my chip, and wired it to the pins of the simulated chip:

| At the other end of the wires | What it had to accept |
|---|---|
| Linux, with its own USB driver | The chip is a keyboard. Linux finds it and reads the line it types ([demo](../demos/usb/README.md)) |
| Linux's network stack | The chip answers 508 of 508 pings over 10BASE-T Ethernet, by itself ([demo](../demos/ping/README.md)) |
| GDB and OpenOCD | They debug a RISC-V core through the chip's JTAG, a 3-word program ([demo](../demos/jtag-gdb/README.md)) |
| sigrok, a logic analyzer | It reads the pins in 280 chip tests. In many, it must also reject a damaged frame |

The bridges between these programs and the pins are mine, and [the digital bench](bench.md) lists every part and who wrote it. This gave me the first of two rules: **the judge is software I did not write.** AI agents wrote the code, so the second is: **whoever builds a part does not get to approve it.**

## 4. The Exam

Flexibility is easy to claim. If I choose the protocols, I will choose the ones that work. So I needed an exam with questions I could not pick.

**First, a sealed list.** sigrok knows 130 protocols. An AI session sorted them by written rules. Out went 9 I had built, 59 that only add meaning to another protocol, 13 that are no protocol, and 12 others, most of them too fast ([all 130](prereg/list.txt)). 37 were left. I published the list's fingerprint, a SHA-256 hash, so nobody could change it. Then the chip got loads and stores, its last change, and was frozen. After that, the list was opened.

![The sealed list: 37 of 37 protocols passed, in list order](images/sealed.svg)

<!-- interactive: sealed-list -->

**All 37 pass, with new programs and no change to the chip.** They run from infrared remotes and RFID tags to LIN, DALI, HDMI-CEC and USB Power Delivery, and the largest takes 319 of the 1,024 words. A pass needs a program, a test on the design and on the finished layout, a sigrok decode of the pins, and a check that must fail. A script applies the rules, not a person ([rules and results](prereg.md)).

**Then the rest,** 75 more, in an order set by a public random number ([proof](draw/README.md#7-proof-of-order)). **16 of 19 new signal formats pass,** such as FlexRay or S/PDIF, and 55 of 56 command sets on a link that had a program. This round is easier, so I never add it to the 37.

**Then I took the choice away from people.** A catalogue holds only protocols that somebody wrote down. So a public random number invented 1,000 one-wire protocols that never existed, each with its own line code, framing, checksum and speed. A compiler turns each one into a sender and a receiver. The rules and the compiler were public 17 minutes before the number. **927 of the 1,000 run without an error.** The compiler refuses the other 73 as too fast ([rules and results](random-protocols/README.md)). You can [invent one](https://vigneshnagarajan.me/Chameleon-ASIC/#invent) in your browser. The chip can also [translate](translator/README.md) one into another.

One AI session had written both the compiler and the test that judged it. So a second session, which had seen neither, built a judge from the data sheets alone: for each protocol a Hardcaml circuit that speaks nothing else. All 927 pass there too, in both directions. Then a second public number invented 1,000 more, and the circuits judged. **938 run**, and the other 62 are too fast ([both numbers](../judge/README.md)). They also show the price of flexibility. The whole chip, memory included, is as large as 41 average circuits. It can be taught any of 927:

![The chip as one dark square next to 1,000 small squares, one circuit for each protocol, drawn to scale](../judge/circuits.svg)

**What a pass does not mean.** Five things weaken these numbers, and you should know them first:

- **Part of the chip came after the hash.** 19 of the 37 programs use the loads and stores. They were specified before the hash and built after it. The AI sessions that built them were not given the list, but for that you have only my word.
- **Most programs were written without the standard.** Only 6 of the 37 had it open. 30 were [compared later](standards.md).
- **Slow protocols ran fast.** 23 of the 37 were tested faster than in life, the radio clock DCF77 60,000 times. Each also ran once [at the real rate](real-rate.md).
- **The random protocols break my first rule.** Compiler and judges are mine. They show how far the chip bends, not that it meets a standard.
- **A judge can be wrong.** When sigrok and a program disagreed, I opened the document of the part. Sometimes the program was wrong. For [seven decoders](decoder-faults.md) I can show that the judge was. I changed no result because of it, in either direction.

## 5. A Breakpoint on a Wire

With no lab, I kept wanting one tool in particular. In a program you can set a **breakpoint**: stop here, look at the values, change one, go on. I wanted that for the wire itself. But a wire does not wait. If you stop one side of a conversation, the other side talks on or gives up.

I2C has a way out. A slow device may hold the clock line low, and the controller has to wait until it lets go. This **clock stretching** is an ordinary part of the protocol. So Chameleon goes in between and passes every byte on. When a byte matches a breakpoint, it holds the clock low for the controller and gives the device no new one. Each side just sees a slow partner. Linux's own driver waits for one second.

To set the breakpoint, the host writes four instructions into the program while it runs. The server on the host shows the bus to GDB as memory, so a standard GDB works without a plugin: `rwatch` stops on a read, `set var` changes the byte on the wire, and `continue` lets it go.

### Nothing of mine at either end

This is the run I trust most. Linux asks a monitor for its name. Linux makes the edges with its own driver, and the monitor is part of QEMU, a machine emulator. Only the bridge between the two is mine. GDB stops the bus at each letter and changes it, and Linux reads `GDB was here`:

![Linux on the left, GDB on the right. The bus stops at each of twelve letters, GDB changes them and the checksum, and Linux reads GDB was here](images/monitor.gif)

Other buses can wait too. A [serial line](../demos/serial-break/README.md) has a wire that says "not now". One Linux machine sends `rm -rf /data`, GDB changes three letters, and the other runs `ls -rl /data`. A USB device may say "nothing yet", so in the [cable of a keyboard](../demos/usb-break/README.md) GDB turns Enter into Ctrl+C.

Changing a byte also tests a program. In [one run](../demos/wrong-bytes/README.md) one wrong bit made Zephyr's driver for a current sensor report zero from then on.

### From the wire to the line of code

GDB can also go back through the bytes that passed, because the host keeps them. So it finds the write that left a wrong value in a memory chip. But a byte does not carry the name of its sender. The wire alone cannot say which line of the program sent it.

Here it pays off that four engines can do several things at once. One program sits in the I2C bus of a RISC-V microcontroller. Another drives its JTAG port, the wires through which a debugger can halt it and look inside. For one byte, this happens:

1. The byte arrives, and the chip holds the clock line low.
2. The processor waits in a loop for the clock. So it cannot leave the call that moves this byte.
3. The chip halts the processor over JTAG, and GDB reads the call stack.
4. Only then does the chip let go of both. If it let go first, GDB would show a later call.

To know the past, the chip does this at every byte written. Reading the stack over JTAG holds the bus for 42 ms. The byte itself takes 0.1 ms. So a program with a deadline would notice, and some SMBus parts, which may give up after 25 ms, would drop out.

**Does it only work because I wrote the program?** I asked twice more, with somebody else's driver and with programs nobody chose:

- **Somebody else's driver.** The I2C driver of [Zephyr](https://github.com/zephyrproject-rtos/zephyr), a small operating system, runs unchanged. The few kernel functions that it calls are mine. A write runs over the end of a memory page onto the alarm limit, without an error. GDB still finds the line. [The website](https://vigneshnagarajan.me/Chameleon-ASIC/) opens with this run.
- **Programs nobody chose.** A script wrote 100 random C programs, and a compiler noted the true line of every bus call. GDB named the same line for **3,358 of 3,364 bytes**. In the other six, the optimizer had removed the function from the call stack ([method and every seed](../demos/wire-to-code/README.md#random-programs)).

**What is new.** Holding a bus, changing bytes in flight and running a debugger backwards are all known ideas. [Commercial trace tools](https://repo.lauterbach.com/publications/advanced_debug_with_powerintegrator.pdf) can already line up pins and code by time, if the processor records its steps. Another entry in this competition stops an I2C read from GDB, with its chip as one end of the bus. Chameleon stops a conversation between two devices that it does not play, and needs only an ordinary debug port to follow the byte into the code. I have looked, and I have not found another tool that does this.

It needs a bus and a program that can wait. That rules out CAN, Ethernet, and an I2C block that works without the processor.

## 6. Agents That Check Each Other

The design started as text: a specification of instructions and timing. One agent wrote the **RTL** from it, the description that becomes hardware. A second wrote a model in Python from the same text, and never read the RTL. The two are compared on every output and every clock. Each disagreement becomes a numbered ruling, 57 so far, and the loser has to change. Where the text was silent, the RTL decided.

Random tests find most faults, but they can never show that none is left. For one rule at a time, a **formal proof** can. A solver looks at every possible input and state at once, and finds a case that breaks the rule or shows that there is none. In the strongest one here, the engine follows its instruction set for each of the four billion possible instruction words, from every state, with no limit on time ([proof](explainers/25-the-engine-proof.md)). It found two exceptions, both when an instruction is overwritten while an engine is stuck on it. Nothing here does that, so they stay, [written down](isa.md#where-the-frozen-chip-differs).

Do the checks themselves work? A script breaks the chip, one small change at a time, and sees which check notices (**mutation testing**).

| Check | Result |
|---|---|
| The engine against its rules | Proved for every instruction word, from every state, with two exceptions |
| Engines and lanes against the model | 133.1 million random clocks, no mismatch left |
| Faults planted on purpose | Proofs catch 527 of 527 around the engines and 155 of 160 inside. The other 5 are harmless |
| Tests through the chip's pins | 830 of 830, reaching every line of the RTL. Second readers wrote 386 |
| The I2C breakpoint program | On clean wires, no byte is lost or changed unless the host asks, in any of 13 million states ([proof](explainers/21-proving-the-breakpoints.md)) |
| The netlist, after layout | Proved equal to the RTL. 207 chip tests ran on it too, and all pass |

One chip speaks three protocols at once, while **assertions** watch every wire. These are rules in the design language itself, such as "SDA may only move while SCL is low". In 2,000 random rounds none broke, and they noticed all 18 planted faults ([testbench](../testbench/README.md)):

![UART, SPI and I2C at the same time: 100 microseconds of eight recorded wires, with the bytes that each carries](images/buses.svg)

No single check was enough. Each of these three caught something that the others had let through:

- **The model** found a wrong checksum after two "send" commands in a row.
- **A protocol** found a lost word in USB receive. RTL and model had agreed, because the fault sat outside the block they compare.
- **A second reader** found that the chip sent its Ethernet address replies to the wrong field of the request. A real Linux kernel had accepted them, because on an ordinary host the two fields are equal. No test against that kernel would have shown it.

That last kind paid off most. Agents that had not opened the firmware wrote new tests for programs that had already passed. Data sheets, other judges and the recordings below found more. So far that makes **77 faults. 75 are fixed, and 2 are documented limits** ([all of them](firmware-verification.md)).

But a test and a program written from the same standard fit each other, and real devices do not always follow it. So I played 416 recordings of them into the simulated chip, from phone chargers to a mouse, all from sigrok's public collection. [Five of them](https://vigneshnagarajan.me/Chameleon-ASIC/#devices) play in your browser. **Six programs failed that had passed every test.** One held the bus forever, because a USB thermometer ends its reads in a way that I2C does not allow. All six are fixed. In 373 of the 407 with a message, the chip hears everything that sigrok hears. Most of what it misses comes from one stage lighting adapter, which pauses for 55 µs where the DMX512 standard asks for 88 ([all results](recordings.md)).

[verification.md](verification.md) goes through the layers one by one. [Claims and evidence](evidence.md) links each claim to its run and says what it does not show.

## 7. The Layout

A design that works can still fail as a layout: the wires may not fit, or a signal may arrive too late.

![The routed layout: the program SRAM at the lower left, logic above it and across the rest of the 8x4 tiles, and vertical power stripes extended over the SRAM](images/floorplan.svg)

Mine did not fit. The first full layout had 13,764 places with more wires than room. A setting that saves area helped. Then I changed how the engines share their pipeline, which cut the logic area by 19%. The chip met 60 MHz once it fetched each instruction ahead of its turn.

**Slack** is the time that is left when a signal arrives. It has to be positive even in the worst corners, such as a slow chip on a hot day at low voltage:

| Item | Layout to submit ([run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51630964140), tag `rtl-freeze-2`) |
|---|---|
| Size | 39,530 standard cells and the SRAM, about 1.0 mm² |
| Setup slack at 60 MHz | +0.890 ns in the slow corner, so at most 63.4 MHz there. 60 MHz still holds with wires 5% worse |
| Hold slack | +0.091 ns in the fast corner |
| Design rules, schematic, antenna | 0 errors |
| Tiny Tapeout precheck | Passed |
| Open warnings | 32 slew (3.21 ns at worst, the limit is 2.51), 7 capacitance, 5 fanout, 23 overlaps at the SRAM ([explained](layout-margin.md)) |

## 8. Who Decided and Who Built

I designed Chameleon and directed its construction. AI coding agents, mostly Claude Code with some Codex sessions, wrote the RTL, tools, tests and documents. Every session is in [ai-log.md](ai-log.md), with what went wrong. The decisions are mine ([log](PLAN.md#14-decision-log)). Three shaped the chip most:

| Decision | Chosen | Turned down, and why |
|---|---|---|
| Engines | Four contexts, one pipeline, one SRAM | A memory for each engine: 41% more SRAM area |
| Bit-level work | Two identical lanes | A free pool of blocks: more flexible, harder to route and to verify |
| Second freeze | Reopen once, for loads and stores | Keeping the first one. Safer, but no tables on the chip |

## 9. Limits

- **No hardware.** Nothing has run on silicon or an FPGA ([build](../fpga/README.md)), or met a device. The [self-test](../bringup/README.md) passes on a [virtual board](../board/README.md).
- **Functional, not compliant.** USB and Ethernet have had no electrical or compliance testing. My 10BASE-T receiver is proved to accept edges that move by [8.3 ns](../formal/timing/README.md), and the standard allows 13.5 ns. So a very noisy line can still defeat it.
- **Pin delays are not known.** I know of no measurement of how evenly the pins pass both edges. A few ns hurt [only 10BASE-T](pin-delay.md).
- **Similar models on both sides.** Agents that are kept apart can still misread a sentence in the same way. So I trust the outside judges most.
- **More faults are likely.** Almost every new kind of check found some, and I have no reason to think that they found all.

The full list, [limitations.md](limitations.md), has one row for each part of the project and says plainly what it cannot do.

## 10. Try It

- **In a browser:** [find the line behind a byte](https://vigneshnagarajan.me/Chameleon-ASIC/), [pause a bus](https://vigneshnagarajan.me/Chameleon-ASIC/#stop), [write a protocol](https://vigneshnagarajan.me/Chameleon-ASIC/#try) or [type at the board's Python prompt](https://vigneshnagarajan.me/Chameleon-ASIC/board/#stopbus)
- **In a minute, with only Python:** `python3 scripts/quickstart.py`
- **The debugger, on Linux:** `bash demos/wire-to-code/run.sh play`
- **Every check:** `bash scripts/check.sh`

I could not buy a lab. So Linux and GDB have only ever met this chip in simulation. I would like to see it meet a real wire.
