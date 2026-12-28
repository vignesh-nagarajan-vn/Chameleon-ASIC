<h1 align="center"><img src="docs/logo.svg" height="40" alt=""> Chameleon ASIC</h1>

<h3 align="center">A wrong byte crosses a wire. Chameleon finds the line of code that wrote it.</h3>

<p align="center">It is a protocol emulator. Its hardware was frozen, and then it learned 37 protocols I did not pick.</p>

<h3 align="center"><a href="docs/writeup.md">Read the write-up</a></h3>

<p align="center">The idea, the chip, how it was checked and where it ends, on one page.<br><a href="#for-judges">Everything the competition asks for</a> is one click away: architecture, tools, verification and layout.</p>

<p align="center">
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/test.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/test.yaml/badge.svg"></a>
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/gds.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/gds.yaml/badge.svg"></a>
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/docs.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/docs.yaml/badge.svg"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-1a5fb4.svg"></a>
  <a href="https://doi.org/10.5281/zenodo.25703353"><img src="https://img.shields.io/badge/DOI-10.5281%2Fzenodo.25703353-1682D4?logo=zenodo&logoColor=white" alt="DOI: 10.5281/zenodo.25703353"></a>
</p>

Chips talk to each other over wires, in protocols such as USB or I2C. Normally somebody picks a chip's protocols before it is made. This one takes a small program instead, and then its pins speak that protocol. The debugger that finds the line is two such programs, the larger one written after the freeze. So far, all of this is simulation.

**Picture a thermostat.** It should sound an alarm at 80 degrees, and it keeps that limit in a small memory chip next to the processor. The two talk over a pair of wires. One day the thermostat asks for the limit, and the memory answers 21. The memory is not broken: it returns what it was told to store. So a line of code wrote a 21 over the 80. Which one?

A logic analyzer shows the 21 on the wire, but not the code behind it. A debugger shows the code, but not the wire. Chameleon sits on both. It pauses the wires with the 21 still on them and halts the processor. GDB, the standard debugger, shows the code that asked for the limit. Then it goes back to the line that wrote the 21:

<p align="center">
  <img src="docs/images/wire-to-code.svg" width="800" alt="Three steps. On the wire, the memory chip answers 21 where 80 should be, and the chip holds the clock. Now, update_alarm at thermostat.c line 37 reads it. Before, log_reading at line 30 wrote it: a third reading in a log for two, and right behind that log sits the limit.">
</p>

<details>
<summary><b>Watch it happen: 52 seconds, without sound</b></summary>

<p align="center">
  <img src="docs/images/minute.gif" width="800" alt="Silent film. The memory answers 21, the chip holds the clock with that byte on the wire and halts the processor, GDB shows the call stack, goes back to the write, and names line 30.">
</p>

<p align="center"><i>Drawn from the recorded run. The <a href="https://vigneshnagarajan.me/Chameleon-ASIC/#minute">website</a> has the same as a film that you can pause.</i></p>

</details>

**That bug is my own.** So I also took 20 that others had made and repaired in [Zephyr](https://github.com/zephyrproject-rtos/zephyr), a small operating system, by a rule that was public before the first run. 18 of them sent a wrong byte, and the chip stopped at each. In 14 of the 18, the repaired function was among the calls behind that byte. In 6 of these, it was the one that sent the byte. These were known bugs, and a stand-in of mine takes the place of the kernel ([each one, with the misses](demos/real-bugs/README.md)).

**[Find the line in your browser](https://vigneshnagarajan.me/Chameleon-ASIC/)** · **[Pause a bus](https://vigneshnagarajan.me/Chameleon-ASIC/#stop)** · **[Invent a protocol](https://vigneshnagarajan.me/Chameleon-ASIC/#invent)** · **[Write a protocol for the chip](https://vigneshnagarajan.me/Chameleon-ASIC/#try)** · **[Check the claims](docs/evidence.md)**

## In Eight Numbers

| | |
|---|---|
| **37&nbsp;of&nbsp;37** | protocols from a sealed list pass. I opened the list after the hardware was frozen ([results](docs/prereg.md)) |
| **0** | lines of hardware changed since that freeze: `git diff rtl-freeze-2 -- hw src` prints nothing |
| **927&nbsp;of&nbsp;1,000** | one-wire protocols invented by a public random number run, sender and receiver. A compiler wrote the programs and refused the other 73 as too fast ([results](docs/random-protocols/README.md), [invent one](https://vigneshnagarajan.me/Chameleon-ASIC/#invent)). A [second judge](judge/README.md) agrees: for each protocol a Hardcaml circuit that speaks nothing else. A second number gave 938 of 1,000. The chip can also [translate](docs/translator/README.md) one such protocol into another |
| **875&nbsp;of&nbsp;1,000** | other random protocols learned from the wire alone. The chip records the edges, and software on the computer writes a data sheet. The inventor's receiver then accepts the chip's new messages. The software gave up on 64 and was wrong on 7, and 54 were too fast ([results](docs/learning/README.md)) |
| **233** | instruction words make the debugger above, and a server on the computer answers GDB. I had the idea one day after the hardware was frozen, and it needed no change to it ([how it works](demos/wire-to-code/README.md)) |
| **3,358&nbsp;of&nbsp;3,364** | bytes on the bus, in 100 random C programs, traced to the right line of code ([method](demos/wire-to-code/README.md#random-programs)) |
| **4&nbsp;billion** | possible instruction words are proved to do what the specification says, from every state and for any length of time. There are two exceptions, both when somebody overwrites an instruction while an engine is stuck on it. No program and no host here does that ([proof](docs/explainers/25-the-engine-proof.md)) |
| **527&nbsp;of&nbsp;527** | faults planted around the engines are caught by a second proof ([method](docs/mutation-chip.md)) |

**Everything here is simulation.** Nothing is fabricated yet, and nobody has loaded the [FPGA build](fpga/README.md). For each claim, [claims and evidence](docs/evidence.md) links the run behind it, and says what that run does not show you.

## For Judges

| To read about | Open |
|---|---|
| **The whole project** | **[The write-up](docs/writeup.md)**, ten minutes. The [full version](docs/writeup-full.md) is twice as long |
| Rates, lanes, memory, power, warnings | [Questions a hardware engineer asks](docs/questions.md) |
| Each claim and the run behind it | [Claims and evidence](docs/evidence.md) |
| Architecture and instruction set | [Architecture](docs/architecture.md), [instruction set](docs/isa.md), [host interface](docs/host-interface.md), [datasheet](docs/info.md) |
| Toolchain and example programs | [Adding a protocol](docs/adding-a-protocol.md), [assembler and tools](tools/chameleon), [programs](programs) |
| Verification | [How the chip is checked](docs/verification.md), [formal proofs](formal/proofs.md), [SystemVerilog testbench](testbench/README.md) |
| Timing at the pins | [Fastest rates](docs/rates.md), [proved limits](formal/timing/README.md), [cost of a slow pin](docs/pin-delay.md) |
| Layout | [Section 5 of the write-up](docs/writeup.md#5-the-layout), [every open warning](docs/layout-margin.md) |
| Use of AI | [Section 6 of the write-up](docs/writeup.md#6-who-decided-and-who-built), [log of every session](docs/ai-log.md) |
| Decisions and limits | [Plan and decision log](docs/PLAN.md), [limitations](docs/limitations.md) |
| One subsystem at a time, in plain words | [Explainers](docs/explainers) |
| The day a chip arrives | [Self-test for the demo board](bringup/README.md), [a breakpoint on a virtual board](https://vigneshnagarajan.me/Chameleon-ASIC/board/#stopbus) |

## Judged by Software I Did Not Write

Linux asks a monitor for its name. GDB pauses the answer and changes it, and Linux reads `GDB was here`. I wrote neither end of this bus: Linux uses its own driver, and the monitor is part of QEMU ([how it works](demos/breakpoints/README.md#nothing-of-ours-on-the-bus)).

<p align="center">
  <img src="docs/images/monitor.gif" width="900" alt="A recorded run. Linux on the left asks a monitor for its name. GDB on the right stops the bus at each of twelve letters, changes them and the checksum, and Linux reads GDB was here.">
</p>

<p align="center"><i>A recorded run. GDB is a standard copy without a plugin, and the monitor has never heard of Chameleon.</i></p>

In the thermostat run, the processor core and GDB are not mine, but the program and the memory chip are. So I asked the same question twice more, first on a driver that somebody else wrote and then on programs that nobody chose:

- **Somebody else's driver.** The bus driver of [Zephyr](https://github.com/zephyrproject-rtos/zephyr), an operating system for small devices, runs unchanged. The few kernel functions that it calls are mine. A write runs over the end of a page, and GDB still finds the line ([the run](demos/wire-to-code/README.md#on-a-driver-we-did-not-write)).
- **Programs nobody chose.** A script writes 100 random C programs, and the compiler notes the true line of each bus call. GDB names it for 3,358 of 3,364 bytes. In the other six, the optimizer had removed the function.

## The Project

This is my solo entry in the [Jane Street protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/). It is written in Hardcaml, for a Tiny Tapeout shuttle on IHP's 130 nm process. I am a first-year college student and could not pay for a lab bench, so I built one from software: Linux, GDB, QEMU, OpenOCD and sigrok sit at the other end of the wires. [The digital bench](docs/bench.md) lists every part, who wrote it, and what such a bench cannot show you about a real chip.

## Try It

This needs only Python 3. It runs a UART program and an Ethernet program on the reference model of the chip. Then `zlib`, which knows nothing about this project, checks the checksum of the frame:

```bash
git clone https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC && cd Chameleon-ASIC
python3 scripts/quickstart.py
```

## Demos

Each demo is one command. The [packages](#run-it) are below, and [CI](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/demos.yaml) runs them all against the RTL.

| Demo | What happens |
|---|---|
| [Find&nbsp;the&nbsp;line](demos/wire-to-code/README.md) | The run at the top of this page, and the one on Zephyr's driver |
| [Stop&nbsp;a&nbsp;command](demos/serial-break/README.md) | One Linux machine types `rm -rf /data` to another. GDB changes it to `ls -rl /data` |
| [Ping&nbsp;the&nbsp;chip](demos/ping/README.md) | Linux pings the chip over 10BASE-T, and it answers 508 of 508 |

<details>
<summary><b>Six more</b></summary>

| Demo | What happens |
|---|---|
| [Stop&nbsp;an&nbsp;I2C&nbsp;bus](demos/breakpoints/README.md) | The run with the monitor. In another, a sensor sends 21 degrees and Linux reads 91 |
| [Go&nbsp;backwards](demos/breakpoints/README.md#who-wrote-this-value) | A value in an EEPROM is wrong. `reverse-continue` finds the write that did it |
| [Stop&nbsp;the&nbsp;Enter&nbsp;key](demos/usb-break/README.md) | A USB keyboard types `rm -rf /data`. In the cable, GDB turns Enter into Ctrl+C |
| [Be&nbsp;a&nbsp;USB&nbsp;keyboard](demos/usb/README.md) | The chip is the keyboard, and Linux reads the line it types |
| [Debug&nbsp;a&nbsp;RISC-V&nbsp;core](demos/jtag-gdb/README.md) | GDB loads, breaks and steps through the chip's JTAG |
| [Listen&nbsp;to&nbsp;devices](https://vigneshnagarajan.me/Chameleon-ASIC/#devices) | Recordings of a phone charger, a key fob and a TV, read by the chip on the website |
| [Run&nbsp;in&nbsp;a&nbsp;browser](https://vigneshnagarajan.me/Chameleon-ASIC/) | The same Hardcaml source, compiled to JavaScript, with [all 37 sealed protocols](https://vigneshnagarajan.me/Chameleon-ASIC/#exam) |

`python3 scripts/bench.py` lists the ones that run on your machine, and starts one or all of them.

</details>

## How It Works

<p align="center">
  <img src="docs/images/chameleon-block.svg" width="900" alt="Block diagram: the host MCU talks SPI to the host interface, which loads the shared program SRAM and feeds four engines that share one pipeline. The engines drive two lanes that do CRC, stuffing, line coding and clock recovery, and a crossbar routes engine pins and lane lines to 19 chip pins.">
</p>

- **Four engines** run framing, addressing, handshakes and timeouts. They are small processors with exact timing. They share 1,024 words of memory and take turns, so each one runs 15 million instructions per second.
- **Two lanes** do what would take an engine too long: checksums, extra bits, line codes, the sender's clock.
- **A crossbar** connects engines and lanes to 19 protocol pins, with open-drain outputs and glitch filters.

A protocol is a program and a few register values. To transmit CAN takes a CRC polynomial, a stuffing rule and 13 words of program. [Adding a protocol](docs/adding-a-protocol.md) takes six steps, and the website lets you try one without installing anything.

<p align="center">
  <img src="docs/images/floorplan.svg" width="900" alt="The routed chip layout. The program SRAM is the green block at the lower left. Red and purple rows of standard cells fill the rest.">
</p>

<p align="center"><i>The routed layout: 39,530 standard cells and the program SRAM on about 1.0 mm², the largest Tiny Tapeout size.</i></p>

## Protocols

- **Built first:** UART, SPI and I2C in both roles, low-speed USB, CAN, Ethernet with ping, JTAG, SWD and PS/2.
- **From the sealed list:** 37 more, from infrared remotes and RFID tags to LIN and USB Power Delivery.
- **From the public draw:** 16 of 19 signal formats, such as S/PDIF, and 55 of 56 command sets, such as SD cards.
- **Added last:** a pager transmitter, packet radio and the weather sensors of two makers.

[Protocols](docs/protocols.md) lists the roles, program sizes and judges, and [rates](docs/rates.md) the fastest speed of the common ones.

**The sealed list.** sigrok has 130 decoders. By written rules, 9 had a program already, 84 were set aside for a second round, and 37 were left. I published a fingerprint of that list, froze the hardware, and only then opened it. All 37 pass, on the design and on the finished layout, each in at most 319 of the 1,024 words ([rules and results](docs/prereg.md)). Before you trust that number, you should know three things about the list, the chip and the tests:

- It was the second freeze. That last change added loads and stores, which 19 of the 37 programs use. Git shows the order: their [specification](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/commit/013606a) was committed four hours before the [hash](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/commit/d234a18), and their hardware in the minute after it. So both were made at the same time, but the sessions that built the hardware were not given the list.
- A pass means that sigrok and the chip tests accept the pins. Only 6 programs were written with the standard open ([standards](docs/standards.md)). Eight have a [second judge](docs/second-judges.md), such as the Linux kernel or pymodbus.
- 23 of them are slow and were tested faster than in life, DCF77 60,000 times. Each also ran once at its [real rate](docs/real-rate.md).

**The public draw.** Three days after the freeze I tried the rest of the catalogue: 75 names that stand for something a chip can speak. A random number set their order ([rules, proof and results](docs/draw/README.md)). I never add its two groups into one number:

- **New signal formats: 16 of 19 pass**, from FlexRay to S/PDIF. 8 of the 16 are simple, such as a pulse.
- **Command sets for parts and links: 55 of 56 pass.** Most are new host data on a program that existed.

## Verification

AI agents wrote the code, so other agents checked it. One wrote the reference model and never read the RTL. Others went over firmware that had already passed. With data sheets, other judges and recordings of real devices, they found 77 faults. 75 are fixed, and 2 are limits that the pages of those programs name ([every fault and how it was found](docs/firmware-verification.md)).

The rules of each bus are written as assertions in SystemVerilog. They watch the pins on every clock while one chip speaks UART, SPI and I2C at once, with random traffic. This one, from [i2c_rules.sv](testbench/i2c_rules.sv), is the basic rule of I2C:

```systemverilog
// SDA moves while SCL is low. If it moves while SCL is high, that is a START or a
// STOP, and those only come between bytes
sda_stable: assert property (start || stop |-> bits <= 1)
  else `BROKEN("sda_stable");
```

<p align="center">
  <img src="docs/images/buses.svg" width="800" alt="Eight recorded wires over 100 microseconds: UART in both directions, an SPI transfer and an I2C transfer, all at the same time, with the value of each byte.">
</p>

| Check | Result |
|---|---|
| [Testbench](testbench/README.md) | 2,000 random rounds without an error, and each of 18 planted faults is noticed |
| [Recordings](docs/recordings.md) | In 373 of the 407 with a message, the chip hears all that sigrok hears |
| Engine&nbsp;against&nbsp;its&nbsp;spec | Proved for every instruction word, with two exceptions that nothing here meets |
| Engine&nbsp;against&nbsp;the&nbsp;model | 133.1 million random clocks, every output compared, no mismatch left |
| Chip&nbsp;tests&nbsp;at&nbsp;the&nbsp;pins | 457 of 457 on every push, 830 of 830 in the last full check |
| Formal&nbsp;tasks | 30 unbounded proofs, 24 bounded checks, 18 covers |
| [Firmware&nbsp;proofs](docs/explainers/21-proving-the-breakpoints.md) | On clean wires, the I2C breakpoint program loses or changes no data by itself |
| Planted&nbsp;faults | Proofs catch [527 of 527](docs/mutation-chip.md) around the engines and [155 of 160](formal/isa/faults.md) inside |
| Routed&nbsp;netlist | Proved equal to the RTL, around the SRAM. Passes 207 of 207 chip tests |
| Layout | Meets 60 MHz in the slow corner with nominal wires. No DRC or LVS errors |

The Tiny Tapeout precheck passes too, and every open warning of the layout is [explained](docs/layout-margin.md). The 5 faults inside the engines that slip through change nothing that a program can see. [Limitations](docs/limitations.md) lists what is known not to work.

## Run It

On Ubuntu 24.04 or 26.04, or in WSL, from a path without spaces. This tests one program at the pins of the simulated chip. Then it gives you a GDB prompt on a simulated bus, where you can stop a read and change it:

```bash
sudo apt install git make g++ iverilog verilator gdb python3-venv
python3 -m venv ~/chameleon-venv && source ~/chameleon-venv/bin/activate
pip install -r test/requirements.txt hypothesis
python3 scripts/check_jobs.py --no-ocaml --only ps2   # about 3 minutes
bash demos/breakpoints/play.sh
```

The demos with Linux need Ubuntu 26.04 and these packages. The first run downloads a kernel, about 190 MB:

```bash
sudo apt install bc qemu-system-x86 busybox-static zstd cpio openocd gdb-multiarch gcc-riscv64-unknown-elf iputils-ping iproute2
```

Every check and the layout need OCaml and the formal tools, which one script installs ([setup](docs/PLAN.md#10-environment-setup)):

```bash
bash scripts/setup_wsl.sh   # one-time toolchain install, no sudo
bash testbench/run.sh       # UART, SPI and I2C at once, in SystemVerilog
bash scripts/check.sh       # every check, RTL included
bash scripts/harden.sh      # LibreLane flow to GDS
```

*[Vignesh Nagarajan](https://github.com/vignesh-nagarajan-vn) designed Chameleon and directed its construction. AI agents, mostly Claude Code, wrote the RTL, tools, tests and docs. The [AI log](docs/ai-log.md) lists every session, what it built, and what went wrong.*
