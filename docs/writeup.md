# Chameleon: The Chip That Learned After It Was Frozen

**I froze the chip. Then it learned 37 protocols I did not pick, and how to set a breakpoint on a wire.**

Chameleon is a **protocol emulator**. Load a small program, and its pins speak UART, I2C, USB, CAN or Ethernet. The hardware knows none of these. So the question for such a chip is what it can do that nobody planned. This is my favorite answer:

An alarm should go off at 80 degrees. The thermostat reads a limit of 21 from its memory chip instead. Which line of code wrote the 21?

A logic analyzer shows the byte, but not the code behind it. A debugger shows the code, but not the wire. Chameleon sits on both, the bus and the debug port of the processor. It pauses the bus with the wrong byte on it and halts the processor. GDB shows the function that is reading the byte, then goes back to the one that wrote it: a log of temperatures that ran one entry too far.

![Three steps. On the wire, the memory chip answers 21 where 80 should be, and the chip holds the clock. Now, update_alarm at thermostat.c line 37 reads it. Before, log_reading at line 30 wrote it, as the third entry in a log for two](images/wire-to-code.svg)

On the chip, this debugger is two programs with 233 words together. Nothing in the hardware was made for it. This document makes three claims:

1. **It learns protocols it was not designed for.** I froze the hardware and then opened a sealed list of 37 protocols. All 37 pass, with new programs and no change to the chip ([section 1](#1-protocols-it-was-not-designed-for)).
2. **It pauses a conversation between other devices.** Linux asks a monitor for its name. GDB changes the answer letter by letter, and Linux reads `GDB was here`. I wrote neither end ([section 2](#2-breakpoints-for-wires)).
3. **Software I did not write is the judge.** Linux, GDB, OpenOCD and sigrok decide whether the pins are right ([section 4](#4-judged-by-software-i-did-not-write)).

**Everything here is simulation:** the chip's RTL or its routed netlist. The chip is written in Hardcaml for the Tiny Tapeout IHP SG13CMOS5L 130 nm shuttle, at the largest tile size (8x4) and 60 MHz.

## No Lab, So I Built One

I am a first-year college student, and I could not pay for a lab bench. A simulation with only my own tests would prove little, because my tests can be wrong in the same way as my chip. So I made two rules, and they shaped the project.

1. **The bench is software I did not write.** Linux, GDB, OpenOCD, QEMU, sigrok, scapy and zlib sit at the other end of the wires.
2. **Whoever builds a part does not get to approve it.** AI agents wrote the code. One wrote the RTL. Another, which never read it, wrote the model that the RTL is compared with on every clock. Later sessions went over firmware that had already passed and found 61 faults in it. 59 are fixed, and 2 are documented limits.

[The digital bench](bench.md) and section 9 say what this cannot show. To try the chip in a minute, with nothing but Python: `python3 scripts/quickstart.py`.

| The competition asks for | In this repository |
|---|---|
| RTL | `hw/src/` (Hardcaml); generated Verilog in `src/chameleon.v` |
| A passing GDS and precheck | The `gds` workflow on GitHub; section 6 |
| Architecture and ISA | [architecture.md](architecture.md), [isa.md](isa.md), [host-interface.md](host-interface.md) |
| Toolchain and example programs | `tools/chameleon/` (assembler, model, host library), [programs/](../programs/) |
| Tests and verification | `hw/test/`, `test/`, `tools/tests/`, `formal/`; section 5 |
| The main claims, with their sources | [Claims and evidence](evidence.md), written by a script |
| AI use | Section 8 and [ai-log.md](ai-log.md) |

## 1. Protocols It Was Not Designed For

Flexibility is easy to claim and hard to check, so I set it up to be checked.

### The sealed list

A protocol picked after a freeze can still be picked because it is easy. So I did not pick. An AI session sorted the 130 decoders in the sigrok catalogue by written rules, such as "already built" or "too fast for the chip". 37 were left, and a script drew their order. I published the rules and the SHA-256 hash of the list, then froze the hardware, then opened the list. It shows the class of all 130, so anyone can check each one, and the hash.

![The sealed list: 37 of 37 protocols passed, in list order](images/sealed.svg)

<!-- interactive: sealed-list -->

All 37 pass, at RTL and on the routed netlist. They run from infrared remotes and RFID tags to LIN, DALI, HDMI-CEC and USB Power Delivery. Together their programs take 4,087 instruction words. The largest takes 314 of the 1,024 words, the smallest 37. 35 of the 37 need only the engines.

To pass, a protocol needs a program, a chip test at both levels, a sigrok decode of the pins, and a check that must fail. A script applies these rules and writes the table in [prereg.md](prereg.md). Then I had the result attacked:

- **By a second reader.** Other sessions tested all 37 again without opening the firmware. Their 143 tests found 15 faults that the pass rules had missed. One receiver lost every frame longer than two bytes when the sender's clock was 1.8 % fast. The first test had only sent two. A comparison with documents found one more ([all faults](firmware-verification.md)).
- **By a second judge.** For eight protocols, other software read the pins too ([second judges](second-judges.md)). The Linux kernel read the infrared remotes, and python-dali gave addresses to lamps through the chip. They showed two faults that the tests with sigrok had missed.

All of these are fixed, and the changed programs were scored again. Two limits remain:

- **Some hardware came after the hash.** Loads, stores and a second CRC setting were specified four hours before it and built right after it, before the freeze. 19 of the 37 programs use loads or stores. The sessions that built them were not given the list, but that rests on my word.
- **"Passed" means what the rules say.** A decoder can be more tolerant than a standard. Only 6 of the 37 were written with the standard or the maker's document open. 30 were compared with a document afterwards, 1 never ([standards](standards.md)). Many slow protocols were tested faster than their real rate.

### The rest of the catalogue

So there was a second round, on hardware that had been frozen for three days: every other decoder that has something to emulate, 75 in all. I pushed the rules and the number of a future round of [drand](https://drand.love), a public random beacon. 41 minutes later that round came out and set the order. Anyone can derive it again ([proof](draw/README.md#7-proof-of-order)).

| Group | Passed | The rest |
|---|---|---|
| New signal formats, such as FlexRay, S/PDIF or the Z80 bus | 16 of 19 | AC'97 runs at 750 kHz and not at its 12.288 MHz. For LPC the decoder misreads the standard. IRMP needs a library that the Python package does not have |
| Command sets and message formats on a link that had a program, such as an SD card or a temperature sensor | 55 of 56 | For the MLX90614 the decoder expects a write where the sensor has a read |

I never add the groups, because the second is easier: most of it is new host data for a program that existed. Eight of the 16 are simple too, such as a pulse.

Again a green run was not enough. New random data and a partner with a clock 1 % off showed faults in three programs, and data sheets showed faults in five more. The program for the AD5626, a converter, sent one clock too many, so a real part would have taken every value shifted by one bit. The sigrok decoder and my own model had both accepted it. All eight are fixed. The [results page](draw/README.md) lists each fault and what is still open.

### The others

These are the main protocols outside the list. The rate is the highest that still passes its chip test in simulation ([rates.md](rates.md)).

| Protocol | Role | Words | Rate | Judge |
|---|---|---|---|---|
| UART | TX and RX, through a lane | 4 + 4 | 30 Mbit/s, between two lanes on one clock | sigrok |
| SPI | Controller; target | 9; 22 | 5; 1.88 Mbit/s | sigrok |
| I2C | Controller; target | 28; 85 | 1.67 MHz; 845 kHz | sigrok |
| USB low speed | Keyboard with descriptors | 397 | 1.5 Mbit/s, the only one | Linux |
| CAN 2.0B | Full node | 88 + 71 | 1 Mbit/s | sigrok, a CAN node model |
| 10BASE-T | RX and TX with ping | 165 + 52 | 10 Mbit/s, the only one | Linux, scapy, zlib |
| JTAG | Controller | 3 | 3.75 MHz | OpenOCD, GDB |
| SWD | Controller | 92 | 3.75 MHz | sigrok |

[protocols.md](protocols.md) has the rest. One chip test runs four protocols at once, on four engines and both lanes.

**The one I had given up on.** An earlier page here said that the chip cannot receive 10BASE-T Ethernet. At 60 MHz it has three clocks for each half bit, and clock recovery needs four. A register setting got around it: every edge restarts the bit timer, and Manchester code has an edge in every bit. A search over all 18 states of the receiver then proved the margin. At a clock error of 100 ppm no bit is lost if every edge stays within 8.328 ns of its place ([timing proofs](../formal/timing/README.md)). The standard asks for 13.5 ns, so this is a working receiver and not a compliant one.

## 2. Breakpoints for Wires

I wanted a debugger for wires: stop, look, change, go on. I2C makes it possible. A device that needs time may hold the clock line low, and the controller has to wait. So the chip goes between the two sides and passes every byte on. When a byte matches a breakpoint, it holds both clocks low. To the controller it looks like a slow device, and to the device like a slow controller.

The chip has no breakpoint hardware. The program has four slots of four instructions each, and to set a breakpoint the host writes those instructions into the program memory while the bus runs.

GDB sees the bus as memory, so it needs no plugin. Address `0x480000` is device `0x48`, register 0, byte 0. `rwatch` stops on a read, `watch` on a write, `set var` changes the byte on the wire, and `stepi` runs the bus for one byte. Conditions work too, because GDB evaluates them.

![The edited read on both sides of the chip: the sensor sends 21, both clocks stay low for 3.5 ms, and Linux receives 91](images/breakpoint.svg)

In the simplest run a sensor sends 21 degrees, and Linux reports 91. sigrok decodes the wires on each side of the chip, and the two decodings differ in exactly the edited bytes. Without the edits the same script fails, as it should.

### Nothing of mine on the bus

The sensor in that run is a model of mine, and a mistake in it could hide one in the chip. This run has none. Linux toggles both lines itself, through its parallel port driver, and the monitor belongs to QEMU's graphics card. GDB is the standard build:

![Linux on the left, GDB on the right. The bus stops at each of twelve letters, GDB changes them and the checksum, and Linux reads GDB was here](images/monitor.gif)

```text
(gdb) rwatch *(unsigned char *) 0x500071
(gdb) continue
Value = 81 'Q'
0x500071: 'Q' -> 'G'
0x500072: 'E' -> 'D'
0x500073: 'M' -> 'B'
...
the checksum: 59 -> 127

linux: the monitor is 'GDB was here'
```

The text is shortened. sigrok finds every checksum right on both sides of the chip. The session is a script, because this Linux driver gives up on a held clock after one second. What is still mine is the wire between the programs.

### Which line of code did that?

GDB can run a program backwards if the other side supports it, and mine does for a bus: the host keeps the last 65,536 bytes that passed. So GDB finds the write that left a wrong value. But the wire cannot say which line of the program sent it.

A chip with four engines can do two things at once. In the run that opens this page, one engine sits in the I2C bus of a small RISC-V microcontroller, and another drives the JTAG port of the same microcontroller. Its program makes the bus with two pins and a loop. While the chip holds the clock line, that loop waits. So the processor is still inside the call that moves the byte, however long it takes to halt it:

```text
(gdb) rwatch *(char *) 0xc0500020 if *(char *) 0xc0500020 != 80
(gdb) continue
(gdb) backtrace
(gdb) watch *(char *) 0xc0500020
(gdb) reverse-continue
(gdb) backtrace
```

The first `backtrace` is live: the program is about to read the 21. The second is from the past. The chip had stopped at every byte the program wrote, just long enough to copy its registers and its stack over JTAG. The log has room for two entries, and this is the third.

As a control I let the chip release the byte before the halt. The call stack then names a later transfer. The processor core, GDB and OpenOCD are not mine. The program with the bug and the devices are ([demos/wire-to-code](../demos/wire-to-code/README.md)). It works because this program waits for the clock line. With an I2C block and DMA the processor would be elsewhere.

### On a serial line and in a USB cable

Other buses have their own way to wait. A serial line may rest between two bytes for as long as it likes. A Linux laptop types `rm -rf /data` to a Linux server, and GDB stops the line before the first letter gets out of the chip. I change three letters, the server runs `ls -rl /data`, and the laptop gets a list of the files it wanted to delete.

![The command on both sides of the chip: the laptop sends rm -rf /data, the line rests three times while GDB has it, and the server gets ls -rl /data](images/serial.svg)

A USB device with nothing to say answers NAK, and the computer asks again for as long as it takes. So a third program sits in the cable of a keyboard that is QEMU's and not mine. The keyboard types the same command, GDB stops on the Enter key, and I make it Ctrl and C. Linux's screen shows `# rm -rf /data^C`, and the files are still there.

### Where it ends, and what is new

The idea works where waiting is legal. It cannot stop CAN or Ethernet, and USB only at low speed. An I2C controller with its own timeout can give up at a breakpoint: SMBus allows that after 25 ms. When I held the bus for longer than the monitor's Linux driver waits, Linux asked again. Mostly it got the old byte, and in some runs a wrong one, without an error. A serial line needs flow control for a long stop.

Most of the parts are old. TI's C2000 chips can hold SCL low when a debugger stops their own processor ([SPRU721C](https://www.ti.com/lit/ug/spru721c/spru721c.pdf), the FREE bit). [TPM Genie](https://github.com/nccgroup/TPMGenie) sits on an I2C bus and changes what passes. GDB has long run programs [backwards](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Reverse-Execution.html). Another entry in this competition also stops a live I2C read from GDB, with its chip as one end of that bus.

What Chameleon adds is where the debugger sits. It stops a conversation between two devices that it does not play, and because the same chip also speaks JTAG, the search does not end at the wire. It ends at a line of C. I have not found another tool that holds the bus to keep the program inside the right call. That does not prove that nobody did it.

All three programs were written after the hardware was frozen. [Explainer 18](explainers/18-breakpoints-for-wires.md) tells how they work, and [bad wires](bad-wires.md) shows them on slow edges and noise. The demos are [breakpoints](../demos/breakpoints/README.md), [serial-break](../demos/serial-break/README.md) and [usb-break](../demos/usb-break/README.md).

## 3. The Architecture

![Chameleon block diagram: host SPI interface, shared program SRAM, four engines on one pipeline, two lanes for bit-level work, and a crossbar to 19 pins](images/chameleon-block.svg)

The RP2040's PIO is the natural reference point: tiny state machines with exact timing. As a general protocol emulator it has three limits. It has no CRC unit and no bit stuffer, so at USB rates most of that work goes back to the CPU. Its only arithmetic is counting down. Waits have no timeout, so a stuck bus hangs the machine.

Chameleon keeps small cycle-exact engines and changes three things.

**Engines.** An engine has two registers with an ALU, waits with timeouts, event flags, and loads and stores. The breakpoint program lives on these: it compares, stores each byte, signals the host, and reads the byte back after the host has changed it.

**Memory.** The four engines take turns, one instruction each every four clocks: 15 million instructions per second per engine. This is what makes the memory affordable. One SRAM macro holds 1,024 words. Four small memories would cost 0.06 mm² more, about 6% of the die, and hold each engine to 256 words. A load or store uses the engine's own turn, so it never takes a cycle from another engine. The one memory holds code, lookup tables, USB descriptors, network packets and the breakpoints of section 2.

**Lanes.** These do the work on every bit. Each of the two has a queue, a CRC of any width up to 32, a bit stuffer and destuffer, four line codes, clock recovery and a sync matcher. An engine claims a lane, sets it up and then deals in whole frames. CAN shows what that saves: a polynomial in a register, a stuffing rule of five equal bits, and 13 words of program to transmit.

![Lane datapath: the TX chain (queue, CRC, stuffer, encoder, override) and the RX chain (DPLL, decoder, sync, destuffer, CRC) with presets A and B](images/lane.svg)

<!-- interactive: lane-explorer -->

A crossbar connects any engine or lane to the 19 protocol pins (5 inputs, 6 outputs, 8 both), with open drain, inversion and an input filter. The host loads programs and moves data over SPI. [protocols.md](protocols.md) shows the same UART written both ways, on an engine alone and through a lane, and [architecture.md](architecture.md) has the rest.

## 4. Judged by Software I Did Not Write

The author's own tests share the author's mistakes. So the best evidence is a real implementation at the other end. Section 2 has several. Here are three more, and all of them run [on GitHub](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/demos.yaml) from a clean machine whenever the RTL, the firmware or the demos change.

![Three of the end-to-end demos: Linux with QEMU and a usbredir bridge to the simulated chip, GDB with OpenOCD through Chameleon's JTAG to a Hazard3 RISC-V core, and the Linux network stack through a TAP device to the chip's 10BASE-T pins](images/judges.svg)

**Linux finds a USB keyboard.** Ubuntu in QEMU sees a low-speed device, enumerates it, binds its `usbhid` driver and reads a line that the chip types ([demos/usb](../demos/usb/README.md)). Linux chose every control request itself:

```
H1: dmesg [    8.208672] usb 1-1: new low-speed USB device number 2 using uhci_hcd
H1: dmesg [   11.971473] usb 1-1: Product: Chameleon HID keyboard
H1: RESULT typed 'chameleon typed this'
```

**GDB debugs a RISC-V core through the chip.** OpenOCD drives JTAG through Chameleon to a Hazard3 core. GDB loads a program, stops at a breakpoint, prints a backtrace and steps ([demos/jtag-gdb](../demos/jtag-gdb/README.md)). Every JTAG clock, more than half a million in a session, comes from one engine running a 3-word program.

**Linux pings the chip.** A Linux network device is wired to the 10BASE-T pins ([demos/ping](../demos/ping/README.md)):

```
$ ping -f -c 500 -s 100 192.168.0.2        # one after the other
500 packets transmitted, 500 received, 0% packet loss
$ ping -c 2 192.168.0.3                    # nobody is there
2 packets transmitted, 0 received, 100% packet loss
```

The host only loads the two programs. The chip answers by itself, and the kernel checks every checksum. In the full run it answered 508 of 508.

Each demo has a bridge between the simulated pins and the outside program, and the bridges are mine. They move bits and edges. The USB bridges also add the packet layer, and QEMU's keyboard is a full-speed model carried at low speed. [The digital bench](bench.md) lists every part, who wrote it, and what a simulation cannot show. Below the system level, sigrok decodes the pins in most chip tests, and many tests include a corrupted frame that the decoder must reject.

## 5. Agents That Check Each Other

One agent wrote the RTL. A second wrote the assembler, the golden model and the comparison from the specification, without reading the RTL. When the two disagree, neither side is quietly patched. The disagreement becomes a numbered ruling in [ai-log.md](ai-log.md), and the losing side changes. There are 54. Most were gaps in the text, and there the model often took the behavior measured on the RTL, so the comparison proves less in those places. Twice the RTL was wrong and was fixed.

Each kind of check caught something that the others had let through:

- **The model found B-02.** A random run stopped at clock 1042. Reduced, it was two "send the checksum" commands in a row, and the hardware sent a wrong value the second time. The bug had been in the design since version 1.3.
- **A protocol found B-01.** RTL and model agreed, and USB receive still lost one word per burst. The SPI port fetches its next word early, and for the FIFO that early fetch was a read. The comparison could not see it, because the host port is outside the compared block.
- **A proof found B-03.** Everything outside the engine core was compared with the specification for any host that keeps the SPI timing. Eight reserved addresses return a status register where the specification said 0. A chip test had read one of them, at a moment when that register happened to be 0. The bug is harmless and stays in the chip ([explainer 16](explainers/16-the-shell-proof.md), with the proof's two exceptions).
- **A second reader found FV-05.** Another session got the READMEs, but not the firmware or its tests. It found that the chip sent its ARP answer to the address the request came from. The standard says to use the address written inside the request. On an ordinary host the two are the same, so a real Linux kernel had accepted it ([explainer 17](explainers/17-the-second-reader.md)).

**The breakpoints, proved.** A program that sits inside a live bus must not harm it. So a search went through every state that the I2C program can reach between a legal controller and a legal device, up to 90 million of them, with no limit on the length of a transfer. No byte is lost, added or changed unless the host asks for it, and no clock stops for good. Tests had found seven faults in earlier versions of this program, and the proofs fail on all seven. They assume clean wires and one controller ([explainer 21](explainers/21-proving-the-breakpoints.md)).

The [serial](../formal/serial/README.md) and [USB](../formal/usb/README.md) programs have such proofs too. The USB one found a fault that all tests had missed: a mouse that is polled twice as often as the keyboard beside it could shut the keyboard out for good. That is fixed.

**Would the checks notice a fault?** A script changed every operator outside the engine core, one at a time, 527 in all. The proof rejects every one. The chip tests of that day caught 497, and 522 with four new ones. Random changes in the breakpoint programs showed six gaps in the first serial proof, now closed.

| Check | Size |
|---|---|
| RTL against the model, every output on every clock | 81.9 million clocks in 128 runs (64 seeds, two levels), no mismatch; new seeds every night |
| Formal | 28 proofs for all time, 24 bounded checks, 17 covers |
| Planted faults outside the engine core | 527 of 527 caught by the proof |
| Chip tests through the pins | 638, reaching every line of the RTL. Second readers wrote about half of them |
| Routed netlist | Proved equal to the RTL; 207 of 207 chip tests, and 104 of 104 with slow-corner delays, without the longest tests |

[verification.md](verification.md) has the layers one by one, the faults each one found, and what is not independent.

## 6. The Layout

Chameleon fills the 8x4 Tiny Tapeout area, about 1.0 mm². The program memory is the block at the lower left. Standard cells fill the rest.

![The routed layout: the program SRAM at the lower left, logic above it and across the rest of the 8x4 tiles, and vertical power stripes extended over the SRAM](images/floorplan.svg)

The first full layout did not route. It ended with 13,764 overflows on one metal layer ([explainer 06](explainers/06-making-it-route.md)). The first change below removed the overflow. The second cut area and wire, and the third made the chip meet 60 MHz.

1. The PDK's default synthesis strategy builds large buffer trees, and they crowded the wiring. A strategy that saves area replaced it.
2. Each engine had selected its registers out of four banks through wide multiplexers. Now the four contexts form a ring that moves one stage per clock, so the logic sits still and the engines come to it. That cut the logic area by a further 19%.
3. Instructions are fetched and decoded ahead of their slot, which took the SRAM and the decoder out of the critical path.

| Item | Layout to submit (CI run [51630964140](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51630964140), tag `rtl-freeze-2`) |
|---|---|
| Size | 39,530 standard cells after routing, at 56.1% utilization, plus the SRAM macro |
| Setup slack at 60 MHz | +0.890 ns in the slow corner with nominal wires; 63.4 MHz maximum there |
| Hold slack | +0.091 ns in the fast corner |
| Routing DRC, LVS, antenna | 0 errors, 0 errors, no violating nets |
| Tiny Tapeout precheck | Passed |
| Open warnings | 32 slew (slow corner only), 7 capacitance, 5 fanout, 23 Magic overlaps at the SRAM (the KLayout rule checks in the precheck find none) |
| Static IR drop | 5.7 mV, or 20.3 mV if the power stripes are fed at one end only ([ir-drop.md](ir-drop.md)); the slow corner allows 120 mV |

**The warnings.** A script looks at each one ([layout margin](layout-margin.md)). The paths with capacitance warnings have at least 5.6 ns to spare, those with slew warnings 1.17 ns. The 23 overlaps are where the power stripes cross the SRAM. No check of the flow looks inside it, so the script opens the SRAM's layout: the stripes touch its supply pins and nothing else.

**The margin.** The flow knows only nominal wires. With all wires 9% worse, the slow corner just makes 60 MHz, and at 20% it would run at 57 MHz. At 1.2 V and room temperature 4.4 ns are left with wires 40% worse.

## 7. The Decisions

The agents wrote the code. The decisions are mine, and each is in the decision log ([PLAN.md](PLAN.md) section 14) with its date and reason. These shaped the chip:

| Decision | Chosen | Turned down, and why |
|---|---|---|
| Engines (D-15) | Four contexts sharing one pipeline and one SRAM | A memory for each engine: 0.198 mm² of SRAM against 0.140 mm². The price is a quarter of the instruction rate; the lanes make up for it |
| Bit-level hardware (D-16) | Two identical lanes | A free pool of CRC, stuffing and codec blocks: more flexible, but harder to route and to verify |
| FIFO depth (D-20) | 2 entries | 4 entries: the engine block measured 50% over its estimate. The host has to refill more often |
| ISA v1.4 (D-28) | Reopen the frozen hardware for loads, stores and a second CRC setting | Keeping the first freeze, which was safer. Without loads and stores there would be no ping, no USB device that answers from its own tables, and no breakpoints that the host can edit |
| Protocol choice (D-31) | A sealed list drawn by a rule | Choosing the protocols myself |

## 8. How It Was Built

I designed Chameleon and directed its construction. AI coding agents, mostly Claude Code with some Codex sessions, wrote the RTL, tools, tests and documents. The competition allows AI tools and asks entrants to describe how they used them. Every session is listed in [ai-log.md](ai-log.md).

Three things worked: writing the specification first, keeping the verification agent away from the RTL, and reducing every decision to one question with a recommendation.

Two did not. The first schedule assumed that the layout would be quick, and it did not route. The random comparison ran too short for too long: the same test, run for longer, found four more errors in the model. A nightly job now runs it with new seeds. It found one more as late as December 25.

Each subsystem has a plain-language [explainer](explainers/).

## 9. Limits

- **No hardware.** I had no money for a bench, so nothing here has run on an FPGA or on silicon, or met a real device. A [self-test for the demo board](../bringup/README.md) is ready for the day the chip arrives.
- **Functional, not compliant.** USB and Ethernet have had no electrical testing. 10BASE-T receive takes less jitter than the standard asks for.
- **More faults are likely.** Second tests, second judges and data sheets found 61 in the firmware; 59 are fixed and 2 are kept as documented limits. Some of the last ones made USB fail when the two lines of the cable changed 15 to 30 ns apart. A real cable does that, and my simulations did not until a second reader asked.
- **The same kind of model on both sides.** The agents are kept apart, but they can misread a sentence in the same way. That is why the outside judges matter.
- **Bounded checks.** 24 formal tasks say nothing past their depth. The breakpoint proofs assume clean wires, and the USB one follows reports only. It leaves out damaged packets, bus resets and whole control transfers with data.

[limitations.md](limitations.md) lists them by protocol and block.

## 10. Try It

- **In a minute:** `python3 scripts/quickstart.py` runs two protocol programs on the golden model, and zlib judges the Ethernet frame.
- **In a browser:** the [playground](https://vigneshnagarajan.me/Chameleon-ASIC/) runs the Hardcaml chip itself, compiled to JavaScript by a small backend that is tested against Hardcaml's simulator on random circuits. Press **Stop it yourself** there to freeze an I2C bus and change the byte.
- **Your own protocol, in the same page:** [the editor](https://vigneshnagarajan.me/Chameleon-ASIC/#try) assembles a program, loads it through the chip's host pins and shows what the pins do. Each of [the 37 sealed programs](https://vigneshnagarajan.me/Chameleon-ASIC/#exam) runs there too, on input pins recorded from its test. The page compares all 24 output pins with the recording on every clock.
- **The breakpoint demos:** `bash demos/breakpoints/run.sh`, `bash demos/serial-break/run.sh` and `bash demos/usb-break/run.sh`, on Linux with QEMU and GDB.
- **In full:** `scripts/check.sh` runs every check. [adding-a-protocol.md](adding-a-protocol.md) walks through a new protocol.
