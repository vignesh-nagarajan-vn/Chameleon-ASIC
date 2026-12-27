# Chameleon: The Chip That Learned After It Was Frozen

**I froze the chip. Then it learned 37 protocols I did not pick, and how to set a breakpoint on a wire.**

An alarm should go off at 80 degrees. The thermostat reads a limit of 21 from its memory chip instead. Which line of code wrote the 21?

A logic analyzer shows the byte, but not the code behind it. A debugger shows the code, but not the wire. Chameleon sits on both, the bus and the debug port of the processor. It pauses the bus with the wrong byte on it and halts the processor. GDB shows the function that is reading the byte, then goes back to the one that wrote it.

![Three steps. On the wire, the memory chip answers 21 where 80 should be, and the chip holds the clock. Now, update_alarm at thermostat.c line 37 reads it. Before, log_reading at line 30 wrote it, as the third entry in a log for two](images/wire-to-code.svg)

Chameleon was not built as a debugger. It is a **protocol emulator**: load a small program, and its pins speak UART, I2C, USB, CAN or Ethernet. The hardware knows none of these. The debugger is two more programs, 233 words together, and the larger one was written after the hardware was frozen.

This page is about three things: how the chip learns what nobody planned, what a breakpoint on a wire can do, and why you can believe either. **Everything here is simulation** of the chip's RTL or its routed netlist. The chip is written in Hardcaml for the Tiny Tapeout IHP SG13CMOS5L 130 nm shuttle, at the largest tile size (8x4) and 60 MHz.

## 1. No Lab, So I Built One

I am a first-year college student, and I could not pay for a lab bench. No FPGA board, no logic analyzer, no drawer of parts to test against. What I had was a laptop. But a simulation with only my own tests proves little, because my tests can be wrong in the same way as my chip.

So I built the bench from software that has never heard of my chip, and wired it to the simulated pins:

| At the other end of the wires | What it had to accept |
|---|---|
| Linux, with its own USB driver | The chip is a keyboard. Linux finds it and reads the line it types ([demo](../demos/usb/README.md)) |
| Linux's network stack | The chip answers 508 of 508 pings over 10BASE-T Ethernet, by itself ([demo](../demos/ping/README.md)) |
| GDB and OpenOCD | They load, stop and step a program on a RISC-V core. The chip makes every JTAG clock with a 3-word program ([demo](../demos/jtag-gdb/README.md)) |
| sigrok, an open-source logic analyzer | It reads the pins in most chip tests. Many tests also send a damaged frame that it must reject |

That gave me the first of two rules: **the judge is software I did not write.** The second came from how the chip was made. AI agents wrote the code, so **whoever builds a part does not get to approve it.** The rest of this page is what those two rules led to. [The digital bench](bench.md) lists each part and who wrote it.

## 2. Protocols It Was Not Designed For

Flexibility is easy to claim and hard to check. Even a protocol picked after a freeze can be picked because it is easy. So I did not pick.

An AI session sorted the 130 decoders in sigrok's catalogue by written rules, such as "already built" or "too fast for the chip". 37 were left. I published the rules and the SHA-256 hash of the list, froze the hardware, and only then opened the list.

![The sealed list: 37 of 37 protocols passed, in list order](images/sealed.svg)

<!-- interactive: sealed-list -->

**All 37 pass, with new programs and no change to the chip**, at RTL and on the routed netlist. They run from infrared remotes and RFID tags to LIN, DALI, HDMI-CEC and USB Power Delivery. The largest takes 314 of the chip's 1,024 words. A pass needs a program, a chip test at both levels, a sigrok decode of the pins, and a check that must fail. A script applies these rules, and nobody types a result ([rules and results](prereg.md)).

**Then I went on.** After that I took the rest of the catalogue, in an order set by a public random number ([proof of order](draw/README.md#7-proof-of-order)):

| Group | Passed |
|---|---|
| New signal formats, such as FlexRay, S/PDIF or the Z80 bus | 16 of 19 |
| Command sets on a link that had a program, such as an SD card or a temperature sensor | 55 of 56 |

I never add these numbers. The second group is mostly new host data, and 8 of the 16 formats are simple, such as a pulse.

**One I had given up on.** An earlier version of this page said that the chip cannot receive 10BASE-T Ethernet. It has three clocks for each half bit, and clock recovery needs four. A register setting got around it: every edge restarts the bit timer, and Manchester code has an edge in every bit. A search over every state of the receiver then proved the margin. No bit is lost if each edge stays within 8.3 ns of its place ([timing proof](../formal/timing/README.md)).

**Then nobody chose at all.** A list and a catalogue still hold protocols that somebody wrote down. So I let a public random number invent 1,000 that never existed: their line code, framing, checksum and speed. A compiler turns each data sheet into a sender and a receiver for the chip. I pushed the rules and the compiler 17 minutes before the number existed ([rules and results](random-protocols/README.md)).

**927 of the 1,000 run, and none fails.** The compiler refuses the other 73, because their receiver would be too slow for the line. A judge, also mine, that shares only the data sheet with the compiler checks every edge on the wire. Ten real protocols go through the same compiler, and sigrok reads them. The space is mine, though: one wire, one direction, no answer within a frame. You can [invent one](https://vigneshnagarajan.me/Chameleon-ASIC/#invent) from any words, and the chip in your browser speaks it.

**The chip can also stand between two of them.** It hears one protocol on one pin and says the same bits in the other on a second pin, and the host takes no part. A second public number made 500 pairs: 471 work, none fails, and the compiler refuses 29 ([rules and results](translator/README.md)). Ten more translations are between real protocols, such as from a television remote to the bus of a lamp, and sigrok reads what the chip says. Only the bits come across, not what they mean. [Name two devices](https://vigneshnagarajan.me/Chameleon-ASIC/#translate) and watch it.

What a pass does not mean: a decoder can be more tolerant than a standard. And 19 of the 37 programs use loads or stores, which were specified before the hash but built right after it, before the freeze. The sessions that built them were not given the list. That rests on my word.

## 3. Breakpoints for Wires

With no lab, I kept wanting one tool in particular: a debugger for the wire itself. Stop, look, change, go on.

I2C makes it possible. A slow device may hold the clock line low, and the controller has to wait. So Chameleon goes between the two sides and passes every byte on. When a byte matches a breakpoint, it holds both clocks. Each side sees a slow partner. GDB sees the bus as memory, so a standard GDB works without a plugin: `rwatch` stops on a read, `set var` changes the byte on the wire, `continue` lets it go.

### Nothing of mine on the bus

Linux asks a monitor for its name. Linux makes the edges with its own driver, and the monitor is part of QEMU. GDB stops the bus at each letter and changes it. Linux reads `GDB was here`:

![Linux on the left, GDB on the right. The bus stops at each of twelve letters, GDB changes them and the checksum, and Linux reads GDB was here](images/monitor.gif)

Other buses can wait too. On a [serial line](../demos/serial-break/README.md), one Linux machine types `rm -rf /data` to another. GDB changes three letters on the way, and the other runs `ls -rl /data`. In the [cable of a USB keyboard](../demos/usb-break/README.md), GDB turns Enter into Ctrl+C, and the files survive.

### From the wire to the line of code

GDB can go backwards, because the host keeps the bytes that passed. So it finds the write that left a wrong value. But the wire cannot say which line of the program sent it.

Four engines can do two things at once. One sits in the I2C bus of a RISC-V microcontroller, and another drives its JTAG port. While the chip holds the clock, the program waits in the call that moves the byte. However long the halt takes, the call stack names the right line. As a control, I let the chip release the byte before the halt. Then the answer is wrong.

**Does it only work because I wrote the program?** I asked twice more:

- **On a driver I did not write.** The I2C driver of [Zephyr](https://github.com/zephyrproject-rtos/zephyr), an operating system for small devices, runs unchanged. A four-byte write runs over the end of a memory page and lands on the alarm limit. Every byte on the bus is right, and nothing reports an error. GDB still goes back to the line. [The website](https://vigneshnagarajan.me/Chameleon-ASIC/) opens with this run.
- **On programs nobody chose.** A script wrote 100 random C programs, and a compiler noted the true line of every bus call. GDB named the same line for **3,358 of 3,364 bytes**. In the other six, the optimizer had removed the function from the call stack ([method and every seed](../demos/wire-to-code/README.md#random-programs)).

**What is new.** Holding a bus, changing bytes in flight and running GDB backwards are all known, and another entry in this competition stops an I2C read from GDB, with its chip as one end of the bus. Chameleon stops a conversation between two devices that it does not play, and follows it into the code. I have not found another tool that does. It needs a bus that may wait and a program that waits with it, so not CAN, not Ethernet, and not an I2C block with DMA.

## 4. How the Chip Works

![Chameleon block diagram: host SPI interface, shared program SRAM, four engines on one pipeline, two lanes for bit-level work, and a crossbar to 19 pins](images/chameleon-block.svg)

The RP2040's PIO is the natural reference point: tiny state machines with exact timing. It has no CRC unit, no bit stuffer and no arithmetic beyond counting down, and a stuck bus hangs it. Chameleon keeps the exact timing and changes three things.

- **Engines that can decide.** Each of the four has two registers with an ALU, waits with timeouts, and loads and stores. The breakpoint program lives on these. To set a breakpoint, the host writes four instructions into the running program.
- **One shared memory.** The engines take turns, one instruction each every four clocks. That is 15 million instructions per second for each, and it means one SRAM of 1,024 words serves them all. Code, lookup tables, USB descriptors and network packets sit side by side.
- **Two lanes for the work on every bit.** CRC, bit stuffing, line codes and clock recovery are set by registers, so they belong to no protocol. To transmit CAN takes a polynomial, a stuffing rule and 13 words of program.

A crossbar connects engines and lanes to 19 pins, and a host loads programs over SPI. More in [architecture.md](architecture.md), [isa.md](isa.md) and [four steps to a new protocol](adding-a-protocol.md).

## 5. Agents That Check Each Other

One agent wrote the RTL. A second wrote a model of the same chip from the specification, and never read the RTL. The two are compared on every output and every clock. When they disagree, nobody quietly patches a side. The disagreement becomes a numbered ruling, 57 so far, and the losing side changes.

| Check | Result |
|---|---|
| RTL against the model | 122.9 million random clocks, no mismatch. New seeds every night |
| The engine against its instruction set | Proved for every instruction word, from every state, with no limit on time |
| Formal proofs | 30 for all time, 24 bounded |
| Faults planted around the engine core | 527 of 527 caught by a proof |
| Tests through the chip's pins | 817 of 817, reaching every line of the RTL. Second readers wrote 374 |
| Routed netlist | Proved equal to the RTL, and 207 of 207 chip tests pass on it |

No single check was enough. Each one caught what the others had let through:

- **The model** found a wrong checksum after two "send" commands in a row. It had been in the design since version 1.3.
- **A protocol** found a lost word in USB receive. RTL and model had agreed, because the fault sat outside the block they compare.
- **A proof** found eight addresses that return a value where the specification said 0. That one is harmless and stays in the chip.
- **A second reader** found that the chip sent its Ethernet address replies to the wrong field of the request. A real Linux kernel had accepted them, because on an ordinary host the two fields are equal.

That last kind of check paid off most. Agents that had not opened the firmware wrote new tests from the standards, for programs that had already passed. Together with data sheets and other judges, they found **68 faults. 66 are fixed, and 2 are documented limits** ([all of them](firmware-verification.md)).

A program inside a live bus must also do no harm. So a search went through every state that the I2C breakpoint program can reach between a legal controller and a legal device, up to 90 million of them. On clean wires, no byte is lost, added or changed unless the host asks, and no clock stops for good ([proof](explainers/21-proving-the-breakpoints.md)). The search runs on a model of the engine and of the bus, not on the RTL. A second proof closes that gap for the engine: whatever the RTL's engine does with a program word, the model does too ([proof](explainers/25-the-engine-proof.md)). The bus around it is still a model. The same proof found two corners where the frozen chip differs from its text. Both need a program that is overwritten while it runs, so they stay.

[verification.md](verification.md) goes through the layers one by one. [Claims and evidence](evidence.md) links every number to its run and says what it does not show.

## 6. The Layout

![The routed layout: the program SRAM at the lower left, logic above it and across the rest of the 8x4 tiles, and vertical power stripes extended over the SRAM](images/floorplan.svg)

The first full layout did not route: 13,764 overflows on one metal layer. The default synthesis strategy had built large buffer trees, and one that saves area removed them. Then the four engine contexts became a ring that moves one stage per clock, so the engines come to the logic and not the other way around. That cut the logic area by 19%. Fetching instructions ahead of their slot made the chip meet 60 MHz.

| Item | Layout to submit ([run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51630964140), tag `rtl-freeze-2`) |
|---|---|
| Size | 39,530 standard cells and the SRAM, about 1.0 mm² |
| Setup slack at 60 MHz | +0.890 ns in the slow corner with nominal wires, so 63.4 MHz is the maximum there |
| Hold slack | +0.091 ns in the fast corner |
| Routing DRC, LVS, antenna | 0 errors |
| Tiny Tapeout precheck | Passed |
| Open warnings | 32 slew, 7 capacitance, 5 fanout, 23 overlaps at the SRAM, each one [explained](layout-margin.md) |

## 7. The Decisions

The agents wrote the code. The decisions are mine, and each is in the [decision log](PLAN.md) with its date and reason. These shaped the chip:

| Decision | Chosen | Turned down, and why |
|---|---|---|
| Engines | Four contexts, one pipeline, one SRAM | A memory for each engine: 0.198 mm² of SRAM against 0.140 mm² |
| Bit-level hardware | Two identical lanes | A free pool of blocks: more flexible, harder to route and to verify |
| Second freeze | Reopen the hardware once, for loads and stores | Keeping the first freeze. Safer, but no ping and no breakpoints |
| Protocols | A sealed list drawn by a rule | Choosing them myself |

## 8. How It Was Built

I designed Chameleon and directed its construction. AI coding agents, mostly Claude Code with some Codex sessions, wrote the RTL, tools, tests and documents. Every session is in [ai-log.md](ai-log.md).

Three things worked: writing the specification first, keeping the agents apart, and reducing every decision to one question with a recommendation. Two did not. I assumed that the layout would be quick. And the random comparison ran too short for too long: the same test, run for longer, found four more errors in the model.

## 9. Limits

- **No hardware.** Nothing here has run on an FPGA or on silicon, or met a real device. A [self-test for the demo board](../bringup/README.md) is ready for the day a chip arrives.
- **Functional, not compliant.** USB and Ethernet have had no electrical testing. 10BASE-T allows 13.5 ns of jitter, and my receiver takes 8.3 ns.
- **Pin delays are not known.** I know of no measurement of how evenly the input pins of this process pass rising and falling edges. [Pin delays](pin-delay.md) says what a few ns would cost each receiver, and what firmware can still tune on the real chip. Only 10BASE-T comes close to its [proved margin](../formal/timing/README.md).
- **The same kind of model on both sides.** The agents are kept apart, but they can misread a sentence in the same way. That is why the outside judges matter.
- **More faults are likely.** Every new kind of check found some.

[limitations.md](limitations.md) has the full list.

## 10. Try It

- **In a browser:** [find the line behind a byte](https://vigneshnagarajan.me/Chameleon-ASIC/), [pause a bus](https://vigneshnagarajan.me/Chameleon-ASIC/#stop) or [write your own protocol](https://vigneshnagarajan.me/Chameleon-ASIC/#try). The last two run the Hardcaml chip itself, compiled to JavaScript.
- **In a minute, with only Python:** `python3 scripts/quickstart.py`
- **The debugger, on Linux:** `bash demos/wire-to-code/run.sh play`
- **Every check:** `bash scripts/check.sh`

I could not buy a lab. What I have is a chip that Linux takes for a keyboard and GDB takes for a debug probe, with neither one in its hardware. I would like to see it meet a real wire.
