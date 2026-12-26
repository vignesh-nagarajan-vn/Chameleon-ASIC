# Chameleon: A Debugger for Wires

**Set a breakpoint on a wire, and find the line of code behind the byte.**

An alarm should go off at 80 degrees. The thermostat reads a limit of 21 from its memory chip instead. Which line of code wrote the 21?

A logic analyzer shows the byte, but not the code behind it. A debugger shows the code, but not the wire. Chameleon joins the two, because it sits on the bus and on the debug port of the processor. It pauses the bus with the wrong byte on it and halts the processor. GDB shows the function that is reading the byte, then goes back to the one that wrote it: a log of temperatures that ran one entry too far.

![The chip holds the clock of both sides low for 342 ms. Below it the two call stacks that GDB shows: now, update_alarm at thermostat.c line 37 reads the wrong limit; in the past, log_reading at line 30 wrote it](images/wire-to-code.svg)

It can do this because it is a **protocol emulator**. Load a small program, and its pins speak UART, I2C, USB, CAN or Ethernet. A chip that speaks a protocol can stand in the middle of a conversation and pause it. Nothing in the hardware was made for debugging.

This document makes three claims:

1. **It pauses a conversation between other devices.** Below, Linux asks a monitor for its name. GDB pauses the answer and changes it letter by letter, and Linux reads `GDB was here`. I wrote neither end ([section 1](#1-breakpoints-for-wires)).
2. **It learns protocols it was not designed for.** I froze the hardware and then opened a sealed list of 37 protocols. All 37 pass, with new programs and no change to the chip. Then I tried the rest of the same catalogue: 16 of 19 new signal formats and 55 of 56 command sets pass ([section 3](#3-protocols-it-was-not-designed-for)).
3. **Software I did not write is the judge.** Linux, GDB, OpenOCD and sigrok decide whether the pins are right ([section 4](#4-judged-by-software-i-did-not-write)).

![Linux on the left, GDB on the right. The bus stops at each of twelve letters, GDB changes them and the checksum, and Linux reads GDB was here](images/monitor.gif)

**Everything here is simulation.** The thermostat's program and its memory chip are mine. The processor core is not. The chip is designed in Hardcaml for the Tiny Tapeout IHP SG13CMOS5L 130 nm shuttle, at the largest tile size (8x4) and 60 MHz.

## No Lab, So I Built One

I am a first-year college student, and I could not pay for a lab bench. There is no FPGA board behind this document, and no silicon yet. What runs is the chip's RTL or its routed netlist, in simulation.

A simulation with only my own tests would prove little, because my tests can be wrong in the same way as my chip. So I made two rules, and they shaped the project.

1. **The bench is software I did not write.** Linux, GDB, OpenOCD, QEMU, sigrok, scapy and zlib sit at the other end of the wires and decide whether the pins are right.
2. **Whoever builds a part does not get to approve it.** AI agents wrote the code. One wrote the RTL. Another, which never read it, wrote the model that the RTL is compared with on every clock. Later sessions went over firmware that had already passed and found 61 faults in it. 59 are fixed, and 2 are documented limits.

What this cannot show is in [the digital bench](bench.md) and in section 9.

To try it in a minute, with nothing but Python:

```bash
python3 scripts/quickstart.py
```

| The competition asks for | In this repository |
|---|---|
| RTL | `hw/src/` (Hardcaml); generated Verilog in `src/chameleon.v` |
| A passing GDS and precheck | The `gds` workflow on GitHub; section 6 |
| Architecture and ISA | [architecture.md](architecture.md), [isa.md](isa.md), [host-interface.md](host-interface.md) |
| Toolchain and example programs | `tools/chameleon/` (assembler, model, host library), [programs/](../programs/) |
| Tests and verification | `hw/test/`, `test/`, `tools/tests/`, `formal/`; section 5 |
| Protocols added after the design | Section 3, and [protocols.md](protocols.md) |
| The main claims, with their sources | [Claims and evidence](evidence.md), written by a script |
| AI use | Section 8 and [ai-log.md](ai-log.md) |

## 1. Breakpoints for Wires

I wanted a debugger for wires: stop, look, change, go on. I2C makes it possible. A device that needs time may hold the clock line low, and the controller has to wait. So the chip goes between the two sides and passes every byte on. When a byte matches a breakpoint, it holds both clocks low. To the controller it looks like a slow device, and to the device like a slow controller. Neither side reports an error, as long as the stop is shorter than the controller's own timeout.

The chip has no breakpoint hardware. The program has four slots of four instructions each, and to set a breakpoint the host writes those instructions into the program memory while the bus runs.

### What GDB sees

GDB sees the bus as memory, so it needs no plugin. In the simplest run Linux reads a temperature sensor, and address `0x480000` is device `0x48`, register 0, byte 0. A small server translates GDB's remote protocol to the chip's host port. The commands keep their meaning. `rwatch` stops on a read, `watch` on a write, `set var` changes the byte on the wire, and `stepi` runs the bus for one byte. Conditions work too, because GDB evaluates them.

![The edited read on both sides of the chip: the sensor sends 21, both clocks stay low for 3.5 ms, and Linux receives 91](images/breakpoint.svg)

The sensor sends 21 degrees, and Linux reports 91. The stop lasted 3.5 ms on the bus. Simulated time runs slower than real time while GDB waits, so on silicon the same pause at the keyboard would take seconds. Plain I2C sets no limit.

It also works in the other direction. In the same session Linux writes `temp=21` to an EEPROM. GDB turns the 2 into a 9 on the way, and Linux reads back `temp=91`. sigrok decodes the wires on each side of the chip, and the two decodings differ in exactly the edited bytes. Without the two edits the same script fails, as it should.

### Nothing of mine on the bus

The sensor, the EEPROM and the bus controller of that run are models from this project. A mistake in them could hide one in the chip. The monitor run at the top of this page has none of them. Linux toggles both lines itself, through its parallel port driver, and the monitor belongs to QEMU's graphics card. GDB is the standard build, without a plugin. Between them sits Chameleon, running a 230-word program:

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

The text is shortened. The description of a monitor ends in a checksum, so GDB corrects that byte too, and sigrok finds every checksum right on both sides of the chip. The session is a script, because this Linux driver gives up on a held clock after one second. What is still mine is the wire between the programs.

### Who wrote this value?

A wrong value is often noticed long after the write that caused it. GDB can run a program backwards if the other side supports it, and mine does for a bus. The chip reports every byte that passes, and the host keeps the last 65,536.

In this run Linux keeps a temperature limit of 80 in the EEPROM. Now it reads 21, and Linux has logged nothing. GDB stops the next read of it and goes back:

```text
(gdb) watch *(char *) 0x500020
(gdb) reverse-continue
Old value = 50 '2'
New value = 56 '8'
(gdb) monitor here
in the past, byte 44 of 52: write 0x500020, 50
```

The controller and the EEPROM are my models again. The bytes before that write are a log of temperatures, which ran one entry too far. Then I go forward again to the read that still waits on the wire and give Linux its 80. The bus itself does not run backwards. It stands still while GDB walks through the record.

### Which line of code did that?

GDB now knows the byte. The next question is which line of the program sent it, and the wire cannot say. But a chip with four engines can do two things at once. In the run that opens this page, one engine sits in the I2C bus of a small RISC-V microcontroller, and another drives the JTAG port of the same microcontroller. Its program makes the bus with two pins and a loop. While the chip holds the clock line, that loop waits. So the processor is still inside the call that moves the byte, however long it takes to halt it:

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

### On a serial line

A serial line may rest between two bytes for as long as it likes, so a second program puts breakpoints there. A Linux laptop types `rm -rf /data` to a Linux server, and GDB stops the line before the first letter gets out of the chip:

```text
(gdb) x/s $pc
0x10000012:     "rm -rf /data\n"
(gdb) set var ((char *) $pc)[0] = 'l'
```

Two more letters, and the server runs `ls -rl /data`. The laptop gets a list of the files it wanted to delete. In the same script without GDB they are gone.

![The command on both sides of the chip: the laptop sends rm -rf /data, the line rests three times while GDB has it, and the server gets ls -rl /data](images/serial.svg)

### In a USB cable

USB has no line to hold, but a device with nothing to say answers NAK, and the computer asks again for as long as it takes. A third program uses that. It puts the chip between a keyboard and Linux: a USB device on one side and a USB host on the other, with one lane for each. It knows nothing about the keyboard, which is QEMU's and not mine. Linux finds the keyboard, not the chip. The keyboard types `rm -rf /data` at a Linux shell, and GDB has a breakpoint on the Enter key:

```text
(gdb) rwatch *(char *) 0x28
(gdb) x/8xb $pc
0x100000c0:     0x00    0x00    0x28    0x00    0x00    0x00    0x00    0x00
```

I make it Ctrl and C. Linux's screen shows `# rm -rf /data^C`, and the files are still there.

### Where it ends

The idea works where waiting is legal. It cannot stop CAN or Ethernet, which do not wait, and USB only at low speed. An I2C controller with its own timeout can give up at a breakpoint. SMBus allows that after 25 ms. The Linux driver of the monitor run waits one second. When I held the bus for longer, Linux gave up and asked again. Mostly it got the old byte, once my new one, and in some runs a wrong one, 3.5 degrees. It reported no error. A serial line needs flow control for a long stop.

### What is old and what is new

Most of the parts are old. TI's C2000 chips can hold SCL low when a debugger stops their own processor ([SPRU721C](https://www.ti.com/lit/ug/spru721c/spru721c.pdf), the FREE bit). [TPM Genie](https://github.com/nccgroup/TPMGenie) sits on an I2C bus and changes what passes. GDB has long run programs [backwards](https://sourceware.org/gdb/current/onlinedocs/gdb.html/Reverse-Execution.html). Another entry in this competition also stops a live I2C read from GDB. Its chip is one end of that bus.

What Chameleon adds is where the debugger sits. The chip is neither end of the bus. It stops a conversation between two devices that it does not play, and an unmodified GDB can edit it and search its past. And because the same chip also speaks JTAG, the search does not end at the wire: it ends at a line of C. Debuggers and logic analyzers have triggered each other for a long time. I have not found one that holds the bus to keep the program inside the right call, or another entry that gets from a byte to its line of code. That does not prove that nobody did it.

All three breakpoint programs were written after the hardware was frozen. The demos are in [demos/breakpoints](../demos/breakpoints/README.md), [demos/wire-to-code](../demos/wire-to-code/README.md), [demos/serial-break](../demos/serial-break/README.md) and [demos/usb-break](../demos/usb-break/README.md), [explainer 18](explainers/18-breakpoints-for-wires.md) tells how it works, and [bad wires](bad-wires.md) shows it on slow edges and noise.

## 2. The Architecture

![Chameleon block diagram: host SPI interface, shared program SRAM, four engines on one pipeline, two lanes for bit-level work, and a crossbar to 19 pins](images/chameleon-block.svg)

The RP2040's PIO is the natural reference point: tiny state machines with exact timing. As a general protocol emulator it has three limits. It has no CRC unit and no bit stuffer, so at USB rates most of that work goes back to the CPU. Its only arithmetic is counting down. Waits have no timeout, so a stuck bus hangs the machine.

Chameleon keeps small cycle-exact engines and changes three things.

**Engines.** An engine has two registers with an ALU, waits with timeouts, event flags, and loads and stores. The breakpoint program lives on these: it compares, stores each byte, signals the host, and reads the byte back after the host has changed it.

**Memory.** The four engines take turns, one instruction each every four clocks: 15 million instructions per second per engine. This is what makes the memory affordable. One SRAM macro holds 1,024 words. Four small memories would cost 0.06 mm² more, about 6% of the die, and hold each engine to 256 words. One memory cannot serve four independent engines in the same clock. Taking turns, it is read once per clock for a different engine each time. A load or store uses the engine's own fetch clock, so it never takes a cycle from another engine. The one memory holds code, lookup tables, USB descriptors, network packets and the breakpoints of section 1.

**Lanes.** These do the work on every bit. Each of the two has a queue, a CRC of any width up to 32, a bit stuffer and destuffer, four line codes, clock recovery and a sync matcher. An engine claims a lane, sets it up and then deals in whole frames. CAN shows what that saves: a polynomial in a register, a stuffing rule of five equal bits, and 13 words of program to transmit.

![Lane datapath: the TX chain (queue, CRC, stuffer, encoder, override) and the RX chain (DPLL, decoder, sync, destuffer, CRC) with presets A and B](images/lane.svg)

<!-- interactive: lane-explorer -->

A crossbar connects any engine or lane to the 19 protocol pins (5 inputs, 6 outputs, 8 both), with open drain, inversion and an input filter. The host loads programs and moves data over SPI. [protocols.md](protocols.md) shows the same UART written both ways, on an engine alone and through a lane, and [architecture.md](architecture.md) has the rest.

## 3. Protocols It Was Not Designed For

Flexibility is easy to claim and hard to check, so I set it up to be checked.

On 2026-12-20 I froze the RTL. In the hours that followed, CAN, WS2812, JTAG, SWD, PS/2 and USB receive arrived as firmware. The lanes had been designed with CAN and USB in mind. The hardware was reopened once, for loads, stores, a second CRC setting and two bug fixes, and frozen for good on 2026-12-22.

### The sealed list

A protocol picked after a freeze can still be picked because it is easy. So for the second round I did not pick. An AI session put each of the 130 decoders in the sigrok catalogue into one class, by written rules such as "already built" or "too fast for the chip". 37 were left, and a script drew their order. I published the rules and the SHA-256 hash of the list together, then froze the hardware, then opened the list. It shows the class of all 130, so anyone can check each one, and the hash.

The hardware did change between the hash and the freeze. Loads, stores and the second CRC setting had been specified four hours before the hash, and their RTL was committed right after it. A bug fix (B-02) followed. 19 of the 37 programs use loads or stores. The sessions that worked on the hardware were not given the list, but that rests on my word: the plain text was on my machine.

![The sealed list: 37 of 37 protocols passed, in list order](images/sealed.svg)

<!-- interactive: sealed-list -->

All 37 passed, and then a second reader found 15 faults in them. To pass, a protocol needs a program, a chip test at RTL and at gate level, a sigrok decode of the chip's pins, and a check that must fail. A script applies these rules and writes the table in [prereg.md](prereg.md). Later, other sessions tested all 37 again without opening the firmware. Their 143 tests found 15 faults that the pass rules had missed ([firmware-verification.md](firmware-verification.md), FV-12 to FV-26). In one, the receiver lost every frame longer than two bytes when the sender's clock was 1.8 % fast. The first test had only sent two. All 15 are fixed, and the changed programs were scored again. A last comparison with documents found one more, at the end of some USB Power Delivery packets. Both of its test files had made the same mistake (FV-60).

So "passed" means what the rules say and no more. The judge is a sigrok decoder, and a decoder can be more tolerant than a standard. Only 6 of the 37 were written with the standard or the maker's document open. For 30 a document was opened afterwards, and for many of these only the README was compared with it. For 12 of the 30 it was not the standard or the maker's own document. 1 was never compared, because no document exists that I know of ([standards](standards.md)). Many slow protocols were tested faster than their real rate.

So eight of them got a second judge ([second judges](second-judges.md)). The Linux kernel read the infrared remotes, pymodbus talked to the Modbus programs, and python-dali gave addresses to lamps through the chip. They showed two faults that the tests with sigrok had missed: a Modbus answer that could come too early, and two lamps that could pass for one. Both are fixed.

The list runs from infrared remotes and RFID tags to LIN, DALI, the SD card command line, HDMI-CEC and USB Power Delivery. Together their programs take 4,087 instruction words. The largest protocol takes 314 of the 1,024 words, the smallest 37. 35 of the 37 run on the engines alone.

### The rest of the catalogue

The sealed list has two weak points: some hardware was built after the hash, and its rules left out 84 decoders, some of them because they looked too fast or needed too many pins. So on 2026-12-25 there was a second round, on hardware that had been frozen for three days.

Nine of the 84 stayed out. Eight only measure, filter or display, and one already had a program. That left 75. I pushed the rules and the pool, together with the number of a future round of [drand](https://drand.love), a public random beacon. 41 minutes later that round came out and set the order. Anyone can derive it again ([proof](draw/README.md#7-proof-of-order)).

I count two groups apart, because the second is easier:

| Group | Passed | The rest |
|---|---|---|
| New signal formats, such as FlexRay, S/PDIF or the Z80 bus | 16 of 19 | AC'97 runs at 750 kHz and not at its 12.288 MHz. For LPC the decoder misreads the standard. IRMP needs a library that the Python package does not have |
| Command sets and message formats on a link that had a program, such as an SD card or a temperature sensor | 55 of 56 | For the MLX90614 the decoder expects a write where the sensor has a read |

Eight of the 16 are simple: a line code, a pulse or the state of parallel lines. Most of the 55 are new host data for a program that existed. They show that the chip is useful with real parts, not that it learned a new format.

Every protocol that ran was green in its first scored run in CI, after local runs until it passed. That was not enough. New random data and a partner with a clock 1 % off broke eight of the first 46, and three of those were faults in the programs. Then each protocol was compared with a public document where one could be found, and five more programs were wrong. The program for the AD5626, a converter, sent one clock too many, so a real part would have taken every value shifted by one bit. The sigrok decoder and my own model had both accepted it. All eight programs are fixed and scored again. The [results page](draw/README.md) lists each fault, and what is still open: as a program memory for an MCS-48 processor, the chip lets go of the bus with no margin.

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

The rest are in [protocols.md](protocols.md). Three came last and were never judged by sigrok: a pager transmitter and packet radio, read by multimon-ng, and the weather sensors of two makers from one program with two tables, read by rtl_433. One chip test runs four protocols at once, on four engines and both lanes.

### Receiving 10BASE-T

An earlier page in this repository said that the chip cannot receive 10BASE-T Ethernet. At 60 MHz it has three clocks for each half bit, and the lane's clock recovery needs four to follow a sender.

A register setting got around it. After a set length of quiet, the next edge restarts a lane's bit timer. With the length at 0, every edge does. Manchester code has an edge in every bit, so the timer never has time to drift. The chip then received 800 of 800 full-length frames from a sender whose clock is 100 ppm off, with every edge moved by 8 ns ([margin report](eth10-rx-margin.md)). Those are samples, so I also asked for a proof. Seen by the chip's clock, the receiver has only 18 states it can reach. A small program visits them all on the reference model, for any data and any frame length. At 100 ppm no bit is lost if every edge stays within 8.328 ns of its place, and 1.7 ps more is too much. The proof also found a mistake in the margin report. It listed settings that had received every frame, and most full-length frames fail there ([timing proofs](../formal/timing/README.md)). The chip does not use those settings.

That budget has to cover the real input pins too, and we know of no measured figure for them in this process. If they pass rising and falling edges 5 ns apart, 5.8 of the 8.3 ns are left, which the same search proves. [Pin delays](pin-delay.md) lists what each receiver can take, and which registers can still be tuned on the finished chip.

The standard asks for 13.5 ns, so this is a working receiver and not a compliant one.

## 4. Judged by Software I Did Not Write

The author's own tests share the author's mistakes. So the best evidence is a real implementation at the other end. Section 1 has five such runs. There are three more, and all of them run [on GitHub](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/demos.yaml) from a clean machine whenever the RTL, the firmware or the demos change.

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

The host only loads the two programs. One engine turns the request into its answer in program memory, and another sends it from there. The kernel checks every checksum.

Each demo has a bridge between the simulated pins and the outside program, and the bridges are mine. They move bits and edges. The USB bridges also add the packet layer, and QEMU's keyboard is a full-speed model carried at low speed. [The digital bench](bench.md) lists every part, who wrote it, and what a simulation cannot show. Below the system level, sigrok decodes the pins in most chip tests, and many tests include a corrupted frame that the decoder must reject.

## 5. Agents That Check Each Other

One agent wrote the RTL. A second wrote the assembler, the golden model and the comparison from the specification, without reading the RTL. When the two disagree, neither side is quietly patched. The disagreement becomes a numbered ruling in [ai-log.md](ai-log.md), and the losing side changes. There are 54. Most were gaps in the text, and there the model often took the behavior measured on the RTL, so the comparison proves less in those places. Twice the RTL was wrong and was fixed.

Each kind of check caught something that the others had let through.

**B-02, found by the model.** A random run stopped at clock 1042. Reduced, it was two "send the checksum" commands in a row. The hardware sent a wrong value the second time. The bug had been in the design since version 1.3.

**B-01, found by a protocol.** RTL and model agreed, and USB receive still lost one word per burst. The SPI port fetches its next word early, and for the FIFO that early fetch was a read. The comparison could not see it, because the host port is outside the compared block.

**B-03, found by a proof.** To see whether the tests would notice a fault, a script changed every operator in the host interface, one at a time. Some changes went unnoticed: a write to one register could also change another, and no test looked. So everything outside the engine core was compared with the specification by proof, for any host that keeps the SPI timing and with no time limit. It has two exceptions: the exact bits on MISO are checked to 450 clocks, and the input filters are not changed after the start. The reference reuses the chip's SPI and crossbar blocks, each proved on its own, and its author had read the RTL. The proof found that eight reserved addresses return a status register where the specification says 0. A chip test had read one of them, at a moment when that register happened to be 0. The bug is harmless and stays in the chip ([explainer 16](explainers/16-the-shell-proof.md)).

**FV-05, found by a second reader.** Another session got the READMEs, but not the firmware or its tests. It wrote 69 tests and found 11 faults in firmware that had passed everything. One had passed a real Linux kernel. The chip sent its ARP answer to the Ethernet address the request came from. The standard says to use the address written inside the request. On an ordinary host the two are the same, so ping worked ([explainer 17](explainers/17-the-second-reader.md)). The USB keyboard, which Linux had also accepted, had five more.

**The breakpoints, proved.** A program that sits inside a live bus must not harm it. So a search went through every state that the breakpoint program can reach between a legal controller and a legal device, up to 90 million of them, with no limit on the length of a transfer. No byte is lost, added or changed unless the host asks for it, and no clock stops for good. More proofs show that the right byte stops, for every address, register and value, at every legal timing. Tests had found seven faults in earlier versions of this program, and the proofs fail on all seven. They assume clean wires and one controller ([explainer 21](explainers/21-proving-the-breakpoints.md)).

The serial program is proved too: every byte comes out once and in order, if the sender stops within 16 bytes ([proof](../formal/serial/README.md)). For the USB program, no report is lost and no report endpoint is shut out, with any two of the three kinds of control request in between ([proof](../formal/usb/README.md)). That search went through 64 million states. It found a fault that all tests had missed: a mouse that is polled twice as often as the keyboard beside it could shut the keyboard out for good. That is fixed.

The proofs were tested as well. Hundreds of random one-bit changes went into the programs. Some that did harm passed the first serial proof, which showed six gaps in it. They are closed. The lane hardware has a proof for streams of any length, and it finds all 13 bugs planted in it ([proof](../formal/lane/README.md)).

| Check | Size |
|---|---|
| RTL against the model, every output on every clock | 81.9 million clocks in 128 runs (64 seeds, two levels), no mismatch; new seeds every night |
| Formal | 28 proofs for all time, 24 bounded checks, 17 covers, 13 planted bugs found |
| Chip tests through the pins | 638, reaching every line of the RTL. Second readers wrote about half of them |
| Would the tests notice a fault? | All 527 operators outside the engine core changed: 497 caught by the tests of that day, 522 with four new ones, and all 527 by the proof |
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
| The same sources on the LibreLane version before | One antenna diode more, +0.897 ns and +0.092 ns ([netlist-checks.md](netlist-checks.md)) |
| Routing DRC, LVS, antenna | 0 errors, 0 errors, no violating nets |
| Tiny Tapeout precheck | Passed |
| Open warnings | 32 slew (slow corner only), 7 capacitance, 5 fanout, 23 Magic overlaps at the SRAM (the KLayout rule checks in the precheck find none) |
| Static IR drop | 5.7 mV, or 20.3 mV if the power stripes are fed at one end only ([ir-drop.md](ir-drop.md)); the slow corner allows 120 mV |

**The warnings.** I did not want to leave them as a count, so a script looks at each one ([layout margin](layout-margin.md)). The 7 capacitance warnings are all on data outputs of the SRAM, on paths with at least 5.6 ns to spare. The slew warnings have at least 1.17 ns. The 23 overlaps are where the power stripes cross a blocked gap between the two supply pins of the SRAM. No check of the flow looks inside the SRAM, so a short there would go unseen. The script opens the SRAM's layout: the stripes touch its supply pins and nothing else.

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

Two did not. The first schedule assumed that the layout would be quick, and it did not route. The random comparison ran too short for too long: the same test, run for longer, found four more errors in the model. A nightly job now runs it with new seeds. As late as December 25, two of eight new seeds found one more.

Each subsystem has a plain-language [explainer](explainers/), which I used to check my own understanding.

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
- **Your own protocol, in the same page:** [the editor](https://vigneshnagarajan.me/Chameleon-ASIC/#try) assembles a program, loads it through the chip's host pins and shows what the pins do. Start from a UART, an SPI port or a protocol I made up. Each of [the 37 sealed programs](https://vigneshnagarajan.me/Chameleon-ASIC/#exam) runs there too, on input pins recorded from its test. The page compares all 24 output pins with the recording on every clock.
- **The breakpoint demos:** `bash demos/breakpoints/run.sh`, `bash demos/serial-break/run.sh` and `bash demos/usb-break/run.sh`, on Linux with QEMU and GDB.
- **In full:** `scripts/check.sh` runs every check. [adding-a-protocol.md](adding-a-protocol.md) walks through a new protocol.
