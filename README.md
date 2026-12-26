<h1 align="center"><img src="docs/logo.svg" height="40" alt=""> Chameleon ASIC</h1>

<p align="center"><b>Set a breakpoint on a wire, and find the line of code behind the byte.</b></p>

<p align="center">
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/test.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/test.yaml/badge.svg"></a>
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/gds.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/gds.yaml/badge.svg"></a>
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/docs.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/docs.yaml/badge.svg"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-1a5fb4.svg"></a>
</p>

An alarm should go off at 80 degrees. The thermostat reads a limit of 21 from its memory chip instead. Which line of code wrote the 21?

Chameleon sits on that wire and on the debug port of the processor. It pauses the bus with the wrong byte on it and halts the processor. GDB shows the code that is reading the byte, then goes back to the line that wrote it.

<p align="center">
  <img src="docs/images/wire-to-code.svg" width="800" alt="The chip holds the clock of both sides low. Below it are the two call stacks that GDB shows: now, update_alarm at thermostat.c line 37 reads the wrong limit; in the past, log_reading at line 30 wrote it.">
</p>

It can do this because it is a **protocol emulator**: a chip that learns a protocol from a small program. A chip that speaks the protocol can stand in the middle of a conversation and pause it.

**[Pause a bus in your browser](https://vigneshnagarajan.me/Chameleon-ASIC/#stop)** · **[Write a protocol for the chip](https://vigneshnagarajan.me/Chameleon-ASIC/#try)** · **[Read the write-up](docs/writeup.md)** · **[Check the claims](docs/evidence.md)**

## Three Claims

| Claim | Proof |
|---|---|
| **It pauses a conversation between other devices** | Linux asks a monitor for its name. GDB pauses the answer and changes it, and Linux reads `GDB was here`. I wrote neither end: Linux uses its own driver, and the monitor is part of QEMU ([how it works](demos/breakpoints/README.md#nothing-of-ours-on-the-bus)) |
| **It learns protocols it was not designed for** | I froze the hardware and then opened a sealed list of 37 protocols. All 37 pass, with new programs and no change to the chip ([rules and results](docs/prereg.md)). Then I tried the rest of the same catalogue: 16 of 19 new signal formats and 55 of 56 command sets pass ([public draw](docs/draw/README.md)) |
| **Software I did not write is the judge** | Linux, GDB, OpenOCD and sigrok decide whether the pins are right ([claims and evidence](docs/evidence.md)) |

**Everything here is simulation.** Nothing is fabricated yet, and nothing has run on an FPGA. The thermostat's program and its memory chip are mine. The processor core is not.

<p align="center">
  <img src="docs/images/monitor.gif" width="900" alt="A recorded run. Linux on the left asks a monitor for its name. GDB on the right stops the bus at each of twelve letters, changes them and the checksum, and Linux reads GDB was here.">
</p>

<p align="center"><i>The first claim, recorded. GDB is a standard copy without a plugin.</i></p>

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
| [Find the line of code](demos/wire-to-code/README.md) | The run at the top of this page |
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

**The sealed list.** I did not pick the 37. Written rules cut sigrok's 130 decoders down to them. I published the hash of the list, froze the hardware, and then opened it. All 37 pass, each in at most 314 words ([rules and results](docs/prereg.md)). Two limits:

- Some hardware was built between the hash and the freeze. 19 of the 37 programs use its loads and stores. The sessions that built it were not given the list.
- Passing means that a sigrok decoder and the chip tests accept the pins. Only 6 programs were written with the standard open ([standards](docs/standards.md)). Eight protocols have a [second judge](docs/second-judges.md), such as the Linux kernel.

**The public draw.** The sealed list left out 84 decoders. Nine have nothing to emulate or had a program already, so 75 remained. The hardware had been frozen for three days, and a public random number set their order ([rules, proof and results](docs/draw/README.md)). I count two groups apart:

- **New signal formats: 16 of 19 pass.** 8 of the 16 are simple, such as a line code or a pulse. The other three: one runs below its real rate, one decoder misreads the standard, and one needs a missing library.
- **Command sets and message formats on a link that already had a program: 55 of 56 pass.** Most of them are new host data, not new programs.

A pass was not the end. New random data and a partner with a clock 1 % off showed faults in three programs, and the data sheets showed faults in five more. All eight programs are fixed.

## Verification

AI agents wrote the code, so other agents checked it. One wrote the reference model without reading the RTL. Others tested the finished firmware again and found 61 faults: 59 are fixed and 2 are documented limits ([what they found](docs/firmware-verification.md)).

| Check | Result |
|---|---|
| Engine core against the model | 81.9 million random clocks, every output compared, no mismatch |
| Chip tests through the pins | 327 of 327 on every push, 638 in the last full check |
| Formal | 28 unbounded proofs, 24 bounded checks, 17 covers |
| Firmware [proofs](formal/proofs.md) | On clean wires, the I2C breakpoints hang no legal bus and stop the right byte, the serial ones pass on every byte once, and the USB ones lose no report. Four receivers have exact timing limits |
| Planted faults, [around the engines](docs/mutation-chip.md) | The chip tests catch 522 of 527, and a proof rejects all 527 |
| Planted faults, [engine core](docs/mutation-core.md) | 148 of 150 sampled changes caught. The other 2 have no effect |
| Planted faults, [firmware](docs/mutation-firmware.md) | 247 of 330 sampled changes caught. 18 of the rest were holes in the tests, now closed |
| Routed netlist | Proved equal to the RTL. Passes 207 of 207 chip tests, and 104 of 104 with slow-corner delays, without the longest ones |
| Layout | Meets 60 MHz with nominal wires, setup slack +0.890 ns, so 63.4 MHz is the maximum in the slow corner. 0 routing DRC, LVS and antenna errors. The Tiny Tapeout precheck passes. Every open warning is [explained](docs/layout-margin.md) |

[Claims and evidence](docs/evidence.md) gives the source of each number and what its check does not cover. [Limitations](docs/limitations.md) lists the known faults. USB and Ethernet are not compliance tested.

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

## Read More

- **Design:** [architecture](docs/architecture.md), [instruction set](docs/isa.md), [host interface](docs/host-interface.md), [datasheet](docs/info.md), and [one plain-language note per subsystem](docs/explainers)
- **Verification:** [how the chip is checked](docs/verification.md), [netlist checks](docs/netlist-checks.md), [formal proofs](formal)
- **Process:** [plan and decision log](docs/PLAN.md), [AI usage log](docs/ai-log.md)
- **When a chip arrives:** [self-test for the demo board](bringup/README.md)

*AI agents, mostly Claude Code, wrote the RTL, tools, tests and docs. The owner, [Vignesh Nagarajan](https://github.com/vignesh-nagarajan-vn), made the design decisions.*
