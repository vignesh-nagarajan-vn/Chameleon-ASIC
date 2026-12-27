# Chameleon: From a Wrong Byte to the Line That Wrote It

**A wrong byte crosses a wire. Chameleon finds the line of code that wrote it.** It is a protocol emulator, a chip whose pins speak whatever protocol a small program describes. Its hardware was frozen, and then it learned 37 protocols I did not pick.

Picture a thermostat. It should sound an alarm at 80 degrees, and it keeps that limit in a small memory chip next to the processor. The two talk over a pair of wires. One day the thermostat asks for the limit, and the memory answers 21. The memory is not broken: it returns exactly what it was told to store. So somewhere in the program, a line of code wrote a 21 over the 80. Which one?

The usual tools each see half of this. A logic analyzer shows the 21 on the wire, but not the code behind it. A debugger shows the code, but not the wire. Chameleon sits on both. It pauses the wires with the 21 still on them, and halts the processor through its debug port. GDB, the standard debugger, shows the function that asked for the limit. Then it goes back to the write that spoiled it. The 21 is a temperature. The program logs its readings in the same chip, right before the limit. There is room for two, and this was the third:

![Three steps. On the wire, the memory chip answers 21 where 80 should be, and the chip holds the clock. Now, update_alarm at thermostat.c line 37 reads it. Before, log_reading at line 30 wrote it, as the third entry in a log for two](images/wire-to-code.svg)

I did not build a debugger. I built a chip that can be taught. The debugger is two programs for it, 233 words together, and the larger one was written after the freeze. This page tells what the chip is, how it was examined, and why you can believe it. **Everything here is simulation.**

## 1. A Wire Is a Conversation

Chips talk to each other over a few wires, and a **protocol** is the grammar of that talk: who speaks when, how long a bit lasts, how a message begins and ends, and how the listener can tell that it was damaged. UART, the old serial port, has one wire and no clock, so both sides must agree on the speed. I2C has two wires, and many devices share them by address. USB adds packets, checksums and answers with a deadline.

Usually each protocol gets its own block of hardware, and a chip can only speak those that somebody chose before it was made. A **protocol emulator** turns that around. Load a small program after the chip exists, and its pins speak whatever the program says. The hard part is time. A processor that is interrupted for a microsecond has already missed a whole bit, even on the slowest USB.

The best-known answer is the PIO of the RP2040 microcontroller: tiny state machines with exact timing. I started from that idea and from its gaps. PIO has no unit for checksums, it has no arithmetic beyond counting down, and a bus that hangs also hangs the state machine.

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

`side` moves a pin in the same instruction, and `[1]` waits one more tick. Unlike PIO, an engine also has arithmetic, waits that give up after a set time, and loads and stores. Loads and stores matter most in this story, because the ping and the breakpoints need them.

**One memory feeds all four.** The engines take turns on a single pipeline, each at 15 million instructions per second, a quarter of the 60 MHz clock. So one memory of 1,024 words is enough for all. Programs, lookup tables, USB descriptors and network packets lie side by side in it.

**Two lanes do the work on every bit.** Fast protocols do things to a bit stream that would eat up an engine. A **CRC** is a checksum that catches damaged bits. **Bit stuffing** adds an extra bit after a run of equal ones, so that the line keeps moving. A **line code** such as Manchester turns each bit into an edge, and the receiver recovers the sender's clock from those edges. A lane does all of this from register settings, so the hardware contains no protocol by name. To transmit CAN, the bus in cars, takes a CRC polynomial, a stuffing rule and 13 words of program.

A **crossbar** connects engines and lanes to 19 pins, and a host loads the programs over SPI. The design is written in Hardcaml, for a Tiny Tapeout shuttle in IHP's 130 nm process, at the largest size it offers. More is in [architecture.md](architecture.md), [isa.md](isa.md) and [four steps to a new protocol](adding-a-protocol.md).

## 3. No Lab, So I Built One

I am a first-year college student, and I could not pay for a lab bench: no FPGA board, no logic analyzer, no drawer of parts to test against. What I had was a laptop. But a simulation with only my own tests proves little, because my tests can be wrong in the same way as my chip. So I looked for software that has never heard of my chip, and wired it to the pins of the simulated chip:

| At the other end of the wires | What it had to accept |
|---|---|
| Linux, with its own USB driver | The chip is a keyboard. Linux finds it and reads the line it types ([demo](../demos/usb/README.md)) |
| Linux's network stack | The chip answers 508 of 508 pings over 10BASE-T Ethernet, by itself ([demo](../demos/ping/README.md)) |
| GDB and OpenOCD | They debug a RISC-V core through the chip's JTAG, a 3-word program ([demo](../demos/jtag-gdb/README.md)) |
| sigrok, a logic&nbsp;analyzer | It reads the pins in most chip tests. In many, it must also reject a damaged frame |

That became the first of two rules: **the judge is software I did not write.** AI agents wrote the code, so the second is: **whoever builds a part does not get to approve it.** The rest of this page follows from these two. [The digital bench](bench.md) lists every part and who wrote it.

## 4. The Exam

Flexibility is easy to claim and hard to check. If I choose the protocols, I will choose the ones that work. Even one picked after the design is finished can be picked because it is easy. So I needed an exam whose questions I could not see in advance.

**First, a sealed list.** sigrok knows 130 protocols. An AI session sorted them by written rules, such as "already built" or "too fast for the chip", and 37 were left. I published the SHA-256 hash of the list, a fingerprint of 64 characters that would change completely if anybody changed one letter of the list later. Then I froze the hardware with a tag in the git history, and only then opened the list.

![The sealed list: 37 of 37 protocols passed, in list order](images/sealed.svg)

<!-- interactive: sealed-list -->

**All 37 pass, with new programs and no change to the chip.** They run from infrared remotes and RFID tags to LIN, DALI, HDMI-CEC and USB Power Delivery, and the largest takes 314 of the 1,024 words. A pass needs a program, a test on the design and on the netlist, a sigrok decode of the pins, and a check that must fail. A script applies these rules, and nobody types a result ([rules and results](prereg.md)).

**Then the rest of the catalogue,** in an order set by a public random number ([proof of order](draw/README.md#7-proof-of-order)). I never add these numbers. The second group is mostly new host data for a program that existed, and 8 of the 16 formats are simple, such as a pulse:

| Group | Passed |
|---|---|
| New signal formats, such as FlexRay, S/PDIF or the Z80 bus | 16 of 19 |
| Command sets on a link that had a program, such as an SD card or a temperature sensor | 55 of 56 |

**One I had given up on.** An earlier version of this page said the chip cannot receive 10BASE-T Ethernet. It has three clocks for each half bit, and clock recovery needs four. A register setting solved it: every edge restarts the bit timer, and Manchester code has an edge in every bit. A search over every state of the receiver then proved the margin. No bit is lost if each edge stays within 8.3 ns of its place ([timing proof](../formal/timing/README.md)).

**Then nobody chose at all.** A catalogue still holds only protocols that somebody wrote down. So I let a public random number invent 1,000 that never existed, each with its own line code, framing, checksum and speed. A compiler turns such a data sheet into a sender and a receiver for the chip. I pushed the rules and the compiler 17 minutes before the number existed. **927 of the 1,000 run, and none fails.** The compiler refuses the other 73, because the line changes faster than the program of the receiver can follow ([rules and results](random-protocols/README.md)).

The chip can also stand between two of them. It hears one protocol on one pin and says the same bits in the other on a second pin, and the host takes no part in it. That works for 471 of 500 random pairs, none fails, and the compiler refuses 29 ([translator](translator/README.md)). You can [invent a protocol](https://vigneshnagarajan.me/Chameleon-ASIC/#invent) from any words, or [let two of them talk](https://vigneshnagarajan.me/Chameleon-ASIC/#translate), and the chip itself, running in your browser, does the work.

**What a pass does not mean.** A decoder can be more tolerant than a standard. The random protocols come from a space that I defined: one wire, one direction, no answer in the middle of a frame. My own judge checks their edges, and sigrok reads only ten real protocols and ten translations from the same compiler. And 19 of the 37 programs use loads or stores, which were specified before the hash but built right after it, before the freeze. The sessions that built them were not given the list. For that, you have only my word.

## 5. A Breakpoint on a Wire

With no lab, I kept wanting one tool in particular. In a program you can set a **breakpoint**: stop here, look at the values, change one, go on. I wanted that for the wire itself. But a wire does not wait. If you stop one side of a conversation, the other side talks on or gives up.

I2C has a way out. A slow device may hold the clock line low, and the controller has to wait until it lets go. This is called **clock stretching**, and it is an ordinary part of the protocol. So Chameleon goes between the two sides and passes every byte on. When a byte matches a breakpoint, it holds both clocks. Neither side is stopped by force. Each just sees a partner that needs a little longer.

To set the breakpoint, the host writes four instructions into the program while it runs. To GDB, the bus looks like memory, so a standard GDB works without a plugin: `rwatch` stops on a read, `set var` changes the byte on the wire, and `continue` lets it go.

### Nothing of mine on the bus

The run I trust most has no part of mine at either end. Linux asks a monitor for its name. Linux makes the edges with its own driver, and the monitor is part of QEMU, a machine emulator. GDB stops the bus at each letter and changes it, and Linux reads `GDB was here`:

![Linux on the left, GDB on the right. The bus stops at each of twelve letters, GDB changes them and the checksum, and Linux reads GDB was here](images/monitor.gif)

Other buses can wait too. On a [serial line](../demos/serial-break/README.md), one Linux machine types `rm -rf /data` to another. GDB changes three letters on the way, and the other runs `ls -rl /data`. In the [cable of a USB keyboard](../demos/usb-break/README.md), GDB turns Enter into Ctrl+C, and the files survive.

### From the wire to the line of code

GDB can also run backwards, because the host keeps the bytes that passed. So it finds the write that left a wrong value in a memory chip. But the wire alone cannot say which line of the program sent that write, because a byte does not carry the name of its sender.

Here it pays off that four engines can do two things at once. One sits in the I2C bus of a RISC-V microcontroller. Another drives its JTAG port, the wires through which a debugger halts it. While the chip holds the clock, the program waits inside the call that moves the byte. However long the halt takes, the call stack names the right line. As a control, the chip released the byte before the halt, and the answer was wrong.

**Does it only work because I wrote the program?** I asked twice more, with somebody else's driver and with programs nobody chose:

- **Somebody else's driver.** The I2C driver of [Zephyr](https://github.com/zephyrproject-rtos/zephyr), an operating system for small devices, runs unchanged. A four-byte write runs over the end of a memory page and lands on the alarm limit. Every byte on the bus is right, and nothing reports an error. GDB still goes back to the line. [The website](https://vigneshnagarajan.me/Chameleon-ASIC/) opens with this run, and there you can click through it, from the wrong byte to the line.
- **Programs nobody chose.** A script wrote 100 random C programs, and a compiler noted the true line of every bus call. GDB named the same line for **3,358 of 3,364 bytes**. In the other six, the optimizer had removed the function from the call stack ([method and every seed](../demos/wire-to-code/README.md#random-programs)).

**What is new.** Holding a bus, changing bytes in flight and running GDB backwards are all known, and another entry in this competition stops an I2C read from GDB, with its chip as one end of the bus. Chameleon stops a conversation between two devices that it does not play, and follows it into the code. I have looked, and I have not found another tool that does it. It needs a bus that may wait and a program that waits with it. That rules out CAN, Ethernet, and an I2C block that moves its bytes by DMA, without the processor.

## 6. Agents That Check Each Other

The design started as text: a specification of the instruction set and of the timing. One agent wrote the **RTL** from it, the description that becomes hardware. A second wrote a model of the same chip in Python from the same text, and never read the RTL. The two run side by side and are compared on every output and every clock. When they disagree, nobody quietly patches a side. The disagreement becomes a numbered ruling, 57 so far. Then the side that lost changes, and sometimes that is the specification.

Random tests find most faults, but they can never show that none is left. A **formal proof** can. A solver looks at every possible input and state at once, and either finds a case that breaks the rule or shows that there is none. In the strongest one here, the engine of the RTL follows its instruction set for each of the 2<sup>32</sup> possible instruction words, from every state, with no limit on time ([proof](explainers/25-the-engine-proof.md)). It also found two corners where the frozen chip differs from its text. Both need an instruction that is overwritten after it has stalled or failed. They are harmless, and they stay.

And how do you know that a check works? You break the chip on purpose, many times. That is called **mutation testing**: plant a fault, and see which check notices. One that stays green on a broken chip is worth nothing, however many hours it has run.

| Check | Result |
|---|---|
| The engine against its instruction set | Proved for every instruction word, from every state |
| The RTL against the model | 122.9 million random clocks, no mismatch. New seeds every night |
| Formal tasks | 30 for all time, 24 to a fixed depth |
| Faults planted around the engine core | 527 of 527 caught by a proof |
| Tests through the chip's pins | 817 of 817, reaching every line of the RTL. Second readers wrote 374 |
| Bus rules, as SystemVerilog assertions | 2,000 random rounds, and 18 of 18 planted faults noticed |
| The routed netlist | Proved equal to the RTL, and 207 of 207 chip tests pass on it |

One of these checks is easy to see. Below, one chip speaks three protocols at the same time, while assertions watch every wire on every clock. An **assertion** is a rule in the design language itself, such as "SDA may only move while SCL is low" ([testbench](../testbench/README.md)):

![UART, SPI and I2C at the same time: 100 microseconds of eight recorded wires, with the bytes that each carries](images/buses.svg)

No single check was enough. Each of these four caught something that the others had let through:

- **The model** found a wrong checksum after two "send" commands in a row. It had been in the design since version 1.3.
- **A protocol** found a lost word in USB receive. RTL and model had agreed, because the fault sat outside the block they compare.
- **A proof** found eight addresses that return a value where the specification said 0. That one is harmless and stays in the chip.
- **A second reader** found that the chip sent its Ethernet address replies to the wrong field of the request. A real Linux kernel had accepted them, because on an ordinary host the two fields are equal. No test against that kernel would have shown it.

That last kind paid off most. Agents that had not opened the firmware wrote new tests from the standards, for programs that had already passed. Together with data sheets and other judges, they found **68 faults. 66 are fixed, and 2 are documented limits** ([all of them](firmware-verification.md)).

A program inside a live bus must also do no harm. So a search went through every state that the I2C breakpoint program can reach between a legal controller and a legal device, up to 90 million of them. On clean wires, no byte is lost, added or changed unless the host asks, and no clock stops for good ([proof](explainers/21-proving-the-breakpoints.md)). The search runs on a model of the engine, which a second proof ties to the instruction set. The bus is a model too.

[verification.md](verification.md) goes through the layers one by one. [Claims and evidence](evidence.md) links every number to its run and says what it does not show.

## 7. The Layout

RTL is still text. To become a chip, it is turned into about 40,000 small logic cells, which are placed on a rectangle of silicon and connected by layers of metal. This is where a design that works can still fail: the wires may not fit, or a signal may arrive too late.

![The routed layout: the program SRAM at the lower left, logic above it and across the rest of the 8x4 tiles, and vertical power stripes extended over the SRAM](images/floorplan.svg)

Mine did not fit. The first full layout had 13,764 places on one metal layer with more wires than room. The default settings had built large trees of buffers, and a setting that saves area removed them. Then I changed how the engines share their pipeline. Their four sets of registers became a ring that moves one stage per clock, so the engines come to the logic and not the other way around. That cut the logic area by 19%. And fetching each instruction ahead of its turn, while other engines still work, made the chip meet 60 MHz.

**Slack** is the time that is left when the slowest signal arrives before the next clock edge. It has to be positive on a slow chip, on a hot day, at low voltage. This case is called the slow corner. In the fast corner a signal can arrive too early instead, and hold slack measures that:

| Item | Layout to submit ([run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51630964140), tag `rtl-freeze-2`) |
|---|---|
| Size | 39,530 standard cells and the SRAM, about 1.0 mm² |
| Setup slack at 60 MHz | +0.890 ns in the slow corner with nominal wires, so 63.4 MHz is the maximum there |
| Hold slack | +0.091 ns in the fast corner |
| Design rules, layout against schematic, antenna | 0 errors |
| Tiny Tapeout precheck | Passed |
| Open warnings | 32 slew, 7 capacitance, 5 fanout, 23 overlaps at the SRAM, each one [explained](layout-margin.md) |

## 8. Who Decided and Who Built

I designed Chameleon and directed its construction. AI coding agents, mostly Claude Code with some Codex sessions, wrote the RTL, tools, tests and documents. Every session is in [ai-log.md](ai-log.md). The decisions are mine, and each one is in the [decision log](PLAN.md) with its date and its reason. Four of them shaped the chip more than all the others, and each time there was something to be said for the other side:

| Decision | Chosen | Turned down, and why |
|---|---|---|
| Engines | Four contexts, one pipeline, one SRAM | A memory for each engine: 41% more SRAM area |
| Bit-level work | Two identical lanes | A free pool of blocks: more flexible, harder to route and to verify |
| Second freeze | Reopen once, for loads and stores | Keeping the first freeze. Safer, but no ping and no breakpoints |
| Protocols | A sealed list drawn by a rule | Choosing them myself |

Three things worked: writing the specification first, keeping the agents apart, and reducing every decision to one question with a recommendation. Two did not. I assumed that the layout would be quick. And the random comparison ran too short for too long. The same test, run for longer, found four more errors in the model, so now it runs with new seeds every night.

## 9. Limits

- **No hardware.** Nothing here has run on an FPGA or on silicon, or met a real device. A [self-test for the demo board](../bringup/README.md) waits for the chip.
- **Functional, not compliant.** USB and Ethernet have had no electrical testing. 10BASE-T allows 13.5 ns of jitter, and my receiver takes 8.3 ns.
- **Pin delays are not known.** I know of no measurement of how evenly the input pins of this process pass rising and falling edges. [Pin delays](pin-delay.md) says what a few ns would cost each receiver. Only 10BASE-T comes close to its [proved margin](../formal/timing/README.md).
- **The same kind of model on both sides.** The agents are kept apart, but they can misread a sentence in exactly the same way. That is why I trust the outside judges more than any number of tests that my own agents wrote for each other.
- **More faults are likely.** Almost every new kind of check found some, and I have no reason to think that they found all.

The full list, with one row for each part of the project, is in [limitations.md](limitations.md). It is longer than this one.

## 10. Try It

- **In a browser:** [find the line behind a byte](https://vigneshnagarajan.me/Chameleon-ASIC/), [pause a bus](https://vigneshnagarajan.me/Chameleon-ASIC/#stop) or [write your own protocol](https://vigneshnagarajan.me/Chameleon-ASIC/#try). The last two run the Hardcaml chip as JavaScript.
- **In a minute, with only Python:** `python3 scripts/quickstart.py`
- **The debugger, on Linux:** `bash demos/wire-to-code/run.sh play`
- **Every check:** `bash scripts/check.sh`

I could not buy a lab. What I have is a chip that Linux takes for a keyboard and GDB takes for a debug probe, with neither one in its hardware. After I had stopped changing it, it learned 37 protocols that I did not pick. I would like to see it meet a real wire.
