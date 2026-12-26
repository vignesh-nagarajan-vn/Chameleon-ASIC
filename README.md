<h1 align="center"><img src="docs/logo.svg" height="40" alt=""> Chameleon ASIC</h1>

<p align="center"><b>I froze the chip. Then it learned 37 protocols I did not pick, and how to set a breakpoint on a wire.</b></p>

<h3 align="center"><a href="docs/writeup.md">Read the write-up</a></h3>

<p align="center">The idea, the chip, how it was checked and where it ends, in one page of this repository.<br><a href="#for-judges">Everything the competition asks for</a> is one click from here.</p>

<p align="center">
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/test.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/test.yaml/badge.svg"></a>
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/gds.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/gds.yaml/badge.svg"></a>
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/docs.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/docs.yaml/badge.svg"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-1a5fb4.svg"></a>
</p>

Chameleon is a **protocol emulator**: load a small program, and its pins speak that protocol. UART, USB, CAN and Ethernet are programs. So is the debugger below, written after the hardware was frozen.

An alarm should go off at 80 degrees. The thermostat reads a limit of 21 from its memory chip instead. Which line of code wrote the 21?

Chameleon sits on that wire and on the debug port of the processor. It pauses the bus with the wrong byte on it and halts the processor. GDB shows the code that is reading the byte, then goes back to the line that wrote it.

<p align="center">
  <img src="docs/images/wire-to-code.svg" width="800" alt="Three steps. On the wire, the memory chip answers 21 where 80 should be, and the chip holds the clock. Now, update_alarm at thermostat.c line 37 reads it. Before, log_reading at line 30 wrote it, as the third entry in a log for two.">
</p>

**[Find the line in your browser](https://vigneshnagarajan.me/Chameleon-ASIC/)** · **[Pause a bus](https://vigneshnagarajan.me/Chameleon-ASIC/#stop)** · **[Invent a protocol](https://vigneshnagarajan.me/Chameleon-ASIC/#invent)** · **[Write a protocol for the chip](https://vigneshnagarajan.me/Chameleon-ASIC/#try)** · **[Check the claims](docs/evidence.md)**

## In Seven Numbers

| | |
|---|---|
| **37 of 37** | protocols from a sealed list pass. I opened the list after the hardware was frozen ([rules and results](docs/prereg.md)) |
| **0** | lines of hardware changed since that freeze: `git diff rtl-freeze-2 -- hw src` prints nothing |
| **927 of 1,000** | protocols that a public random number invented run on the simulated chip, sender and receiver, with programs from a compiler. It refuses the other 73 as too fast. None fails ([rules and results](docs/random-protocols/README.md), [invent one](https://vigneshnagarajan.me/Chameleon-ASIC/#invent)). The chip also [translates between them](docs/translator/README.md): 471 of 500 random pairs |
| **233** | instruction words on the chip make the debugger above. Nothing in the hardware was made for it ([how it works](demos/wire-to-code/README.md)) |
| **3,358 of 3,364** | bytes on the bus, in 100 random C programs, traced to the right line of code ([how](demos/wire-to-code/README.md#random-programs)) |
| **122.9 million** | random clocks on which the engine core matches a model by an agent that never read the RTL |
| **527 of 527** | faults planted around the engines are caught by a proof ([method](docs/mutation-chip.md)) |

**Everything here is simulation.** Nothing is fabricated yet, and nothing has run on an FPGA. [Claims and evidence](docs/evidence.md) has the run behind each number and what it does not show.

## For Judges

| To read about | Open |
|---|---|
| **The whole project** | **[The write-up](docs/writeup.md)**. Its first page is a summary |
| Each claim, the run behind it and what it does not show | [Claims and evidence](docs/evidence.md) |
| Architecture and instruction set | [Architecture](docs/architecture.md), [instruction set](docs/isa.md), [host interface](docs/host-interface.md), [datasheet](docs/info.md) |
| Toolchain and example programs | [Adding a protocol](docs/adding-a-protocol.md), [assembler and tools](tools/chameleon), [programs](programs) |
| Verification | [How the chip is checked](docs/verification.md), [formal proofs](formal/proofs.md), [netlist checks](docs/netlist-checks.md) |
| Timing at the pins | [What the 10BASE-T receiver tolerates, proved](formal/timing/README.md), [what a slow input pin costs](docs/pin-delay.md) |
| Layout | [Section 6 of the write-up](docs/writeup.md#6-the-layout), [every open warning](docs/layout-margin.md) |
| Use of AI | [Section 8 of the write-up](docs/writeup.md#8-how-it-was-built), [log of every session](docs/ai-log.md) |
| Decisions and limits | [Plan and decision log](docs/PLAN.md), [limitations](docs/limitations.md) |
| One subsystem at a time, in plain words | [Explainers](docs/explainers) |
| The day a chip arrives | [Self-test for the demo board](bringup/README.md) |

## Judged by Software I Did Not Write

Linux asks a monitor for its name. GDB pauses the answer and changes it, and Linux reads `GDB was here`. I wrote neither end of this bus: Linux uses its own driver, and the monitor is part of QEMU ([how it works](demos/breakpoints/README.md#nothing-of-ours-on-the-bus)).

<p align="center">
  <img src="docs/images/monitor.gif" width="900" alt="A recorded run. Linux on the left asks a monitor for its name. GDB on the right stops the bus at each of twelve letters, changes them and the checksum, and Linux reads GDB was here.">
</p>

<p align="center"><i>A recorded run. GDB is a standard copy without a plugin.</i></p>

In the thermostat run, the program and the memory chip are mine. The processor core and GDB are not. So I asked the same question twice more:

- **On a driver I did not write.** The bus driver of [Zephyr](https://github.com/zephyrproject-rtos/zephyr), an operating system for small devices, runs unchanged. GDB still finds the line behind the wrong byte ([the run](demos/wire-to-code/README.md#on-a-driver-we-did-not-write)).
- **On programs nobody chose.** A script writes 100 random C programs, and the compiler notes the true line of each bus call. GDB names the same line for 3,358 of 3,364 bytes. The six misses are in optimized code, where the line is gone by the time the byte is on the wire.

## The Project

This is my solo entry in the [Jane Street protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/), written in Hardcaml for a Tiny Tapeout shuttle on IHP's 130 nm process.

I am a first-year college student and could not pay for a lab bench, so I built one from software: Linux, GDB, QEMU, OpenOCD and sigrok sit at the other end of the wires. [The digital bench](docs/bench.md) says what that can and cannot show.

## Try It

This needs only Python 3. It runs a UART and an Ethernet program on the reference model, and `zlib` checks the Ethernet frame:

```bash
git clone https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC && cd Chameleon-ASIC
python3 scripts/quickstart.py
```

## Demos

Each demo is one command. The [packages](#run-it) are below, and [CI](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/demos.yaml) runs them all against the RTL.

| Demo | What happens |
|---|---|
| [Find the line of code](demos/wire-to-code/README.md) | The run at the top of this page, and the one on Zephyr's driver |
| [Stop a command](demos/serial-break/README.md) | One Linux machine types `rm -rf /data` to another. GDB changes three letters on the way, and the other runs `ls -rl /data` |
| [Ping the chip](demos/ping/README.md) | Linux pings the chip over 10BASE-T, and it answers 508 of 508 |

<details>
<summary><b>Six more</b></summary>

| Demo | What happens |
|---|---|
| [GDB stops an I2C bus](demos/breakpoints/README.md) | The run with the monitor. In a second one, a thermometer sends 21 degrees and Linux reads 91 |
| [GDB runs the bus backwards](demos/breakpoints/README.md#who-wrote-this-value) | A value in an EEPROM is wrong. `reverse-continue` finds the write that did it |
| [GDB stops the Enter key](demos/usb-break/README.md) | A USB keyboard types `rm -rf /data`. GDB turns Enter into Ctrl+C in the cable, and the files survive |
| [Linux sees a USB keyboard](demos/usb/README.md) | The chip is the keyboard, and Linux reads the line it types |
| [GDB debugs a RISC-V core](demos/jtag-gdb/README.md) | GDB loads, breaks and steps through the chip's JTAG |
| [The chip in a browser](https://vigneshnagarajan.me/Chameleon-ASIC/) | The same Hardcaml source, compiled to JavaScript. Write a program, or run [any of the 37 sealed protocols](https://vigneshnagarajan.me/Chameleon-ASIC/#exam) |

`python3 scripts/bench.py` lists the ones that run on your machine.

</details>

## How It Works

<p align="center">
  <img src="docs/images/chameleon-block.svg" width="900" alt="Block diagram: the host MCU talks SPI to the host interface, which loads the shared program SRAM and feeds four engines that share one pipeline. The engines drive two lanes that do CRC, stuffing, line coding and clock recovery, and a crossbar routes engine pins and lane lines to 19 chip pins.">
</p>

- **Four engines** run framing, addressing, handshakes and timeouts. They share 1,024 words of memory and take turns, at 15 million instructions per second each.
- **Two lanes** do the work on every bit: CRC, bit stuffing, line codes and clock recovery. Registers configure them.
- **A crossbar** connects engines and lanes to 19 protocol pins.

A protocol is a program and a few register values. To transmit CAN takes a CRC polynomial, a stuffing rule and 13 words of program. [Adding a protocol](docs/adding-a-protocol.md) takes four steps.

<p align="center">
  <img src="docs/images/floorplan.svg" width="900" alt="The routed chip layout. The program SRAM is the green block at the lower left. Red and purple rows of standard cells fill the rest.">
</p>

<p align="center"><i>The routed layout: 39,530 standard cells and the program SRAM on about 1.0 mm² (8x4 tiles, the largest Tiny Tapeout size).</i></p>

## Protocols

- **Built first:** UART, SPI and I2C in both roles, low-speed USB, CAN, 10BASE-T Ethernet with ping, JTAG, SWD, PS/2 and WS2812.
- **From the sealed list:** 37 more, from infrared remotes to LIN and USB Power Delivery.
- **From the public draw:** the rest of sigrok's catalogue, from S/PDIF and FlexRay to SD cards and temperature sensors.
- **Added last:** a pager transmitter, packet radio and weather sensors.

[Protocols](docs/protocols.md) lists the roles, program sizes and judges, and [rates](docs/rates.md) the fastest speed each one passes.

**The sealed list.** Written rules cut sigrok's 130 decoders down to 37. I published the hash of the list, froze the hardware, and then opened it. All 37 pass at RTL and on the routed netlist, each in at most 314 of the 1,024 words ([rules and results](docs/prereg.md)). Two things to know:

- Loads and stores were specified before the hash and built between the hash and the freeze. 19 of the 37 programs use them. The sessions that built them were not given the list.
- A pass means that sigrok and the chip tests accept the pins. Only 6 programs were written with the standard open ([standards](docs/standards.md)). Eight have a [second judge](docs/second-judges.md), such as the Linux kernel.

**The public draw.** Three days after the freeze I took the rest of the catalogue, in an order set by a public random number ([rules, proof and results](docs/draw/README.md)). There are two groups:

- **New signal formats: 16 of 19 pass**, from FlexRay to S/PDIF. 8 of the 16 are simple, such as a pulse.
- **Command sets for parts and links: 55 of 56 pass.** Most are new host data on a program that existed.

## Verification

AI agents wrote the code, so other agents checked it. One wrote the reference model without reading the RTL. Others went over firmware that had already passed and found 68 faults that the first tests had missed. 66 are fixed and 2 are documented limits ([what they found](docs/firmware-verification.md)).

| Check | Result |
|---|---|
| Engine core against the model | 122.9 million random clocks, every output compared, no mismatch |
| Chip tests through the pins | 456 of 456 on every push, 817 of 817 in the last full check |
| Formal | 28 unbounded proofs, 24 bounded checks, 17 covers |
| Firmware [proofs](formal/proofs.md) | On clean wires, the I2C breakpoints hang no legal bus and stop the right byte, the serial ones pass on every byte once, and the USB ones lose no report. Four receivers have exact timing limits |
| Planted faults, [around the engines](docs/mutation-chip.md) | A proof catches 527 of 527. The chip tests alone catch 522 |
| Planted faults, [engine core](docs/mutation-core.md) | 148 of 150 sampled changes caught. The other 2 have no effect |
| Routed netlist | Proved equal to the RTL. Passes 207 of 207 chip tests, and 104 of 104 with slow-corner delays, without the longest ones |
| Layout | Meets 60 MHz with nominal wires, setup slack +0.890 ns, so 63.4 MHz is the maximum in the slow corner. 0 routing DRC, LVS and antenna errors. The Tiny Tapeout precheck passes. Every open warning is [explained](docs/layout-margin.md) |

Faults were planted in the firmware too, and showed holes in its tests, now closed ([firmware](docs/mutation-firmware.md)). [Limitations](docs/limitations.md) lists what is known not to work. USB and Ethernet are not compliance tested.

## Run It

On Ubuntu 24.04 or 26.04, or in WSL, from a path without spaces. This tests one program at the chip's pins, then gives you a GDB prompt on a simulated bus:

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

Every check and the layout, with OCaml and the formal tools ([setup](docs/PLAN.md#10-environment-setup)):

```bash
bash scripts/setup_wsl.sh   # one-time toolchain install, no sudo
bash scripts/check.sh       # every check, RTL included
bash scripts/harden.sh      # LibreLane flow to GDS
```

*AI agents, mostly Claude Code, wrote the RTL, tools, tests and docs. The owner, [Vignesh Nagarajan](https://github.com/vignesh-nagarajan-vn), made the design decisions.*
