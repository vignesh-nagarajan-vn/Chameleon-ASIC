<h1 align="center"><img src="docs/logo.svg" height="40" alt=""> Chameleon ASIC</h1>

<p align="center"><b>A debugger for wires. GDB stops a live bus, changes a byte, and goes back to the write that caused a bug.</b></p>

<p align="center">
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/test.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/test.yaml/badge.svg"></a>
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/gds.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/gds.yaml/badge.svg"></a>
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/docs.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/docs.yaml/badge.svg"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-1a5fb4.svg"></a>
</p>

<p align="center">
  <img src="docs/images/monitor.gif" width="900" alt="A recorded run. Linux on the left asks a monitor for its name. GDB on the right stops the bus at each of twelve letters, changes them and the checksum, and Linux reads GDB was here.">
</p>

Linux asks a monitor for its name over I2C. In the middle of the answer the bus stops. GDB changes twelve letters, one stop each, and corrects the checksum. Linux reads `GDB was here`.

I wrote neither end of that bus. Linux makes every clock edge with its own driver, the monitor belongs to QEMU, and GDB is a standard copy without a plugin. Between them sits Chameleon, a chip that runs a program of 230 words ([how it works](demos/breakpoints/README.md#nothing-of-ours-on-the-bus)). I2C lets a slow device hold the clock line, so the chip holds it, and both sides wait. The chip has no breakpoint hardware and knows no protocol. Other programs do the same on a [serial line](demos/serial-break/README.md) and in a [USB keyboard's cable](demos/usb-break/README.md).

GDB can also go back. When a value on the bus is wrong, `reverse-continue` [finds the write that did it](demos/breakpoints/README.md#who-wrote-this-value).

**[Stop the bus yourself, in the browser](https://vigneshnagarajan.me/Chameleon-ASIC/)** · **[Write a protocol for the chip there](https://vigneshnagarajan.me/Chameleon-ASIC/#try)** · **[Read the write-up](docs/writeup.md)** · **[Check the claims](docs/evidence.md)**

## No Lab, So I Built One

I am a first-year college student, and I could not pay for a lab bench. So I built one from software I did not write. Linux, GDB, QEMU, OpenOCD and sigrok sit at the other end of the wires and decide whether the chip is right. AI agents wrote the code, so other agents checked it, and found 54 faults in programs that had already passed.

**Nothing is fabricated yet, and nothing here has run on hardware, not even on an FPGA.** Everything is simulation, and [the digital bench](docs/bench.md) says what that can and cannot show.

Chameleon is my solo entry in the [Jane Street protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/). It is written in Hardcaml and laid out for Tiny Tapeout on IHP's 130 nm process at 60 MHz. The RTL went from first commit to final freeze in about a week (14 to 22 December 2026).

| 37 of 37 | 51.2 million | 522 of 527 | 63.4 MHz |
|:---:|:---:|:---:|:---:|
| protocols from a sealed list pass, in firmware only | random clocks match a model written without reading the RTL | faults planted in the RTL around the engines are caught by the chip tests | maximum clock in the slow corner with nominal wires; the target is 60 |

## Judge It in 60 Seconds

With Python 3 and nothing else, this runs a UART and an Ethernet program on the reference model. `zlib` judges the Ethernet frame:

```bash
git clone https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC && cd Chameleon-ASIC
```

```bash
python3 scripts/quickstart.py
```

## Why It Is Different

1. **No protocol in the hardware.** A protocol is a program and a few register values. To transmit CAN takes a CRC polynomial, a stuffing rule and 13 words of program.
2. **A sealed exam.** I did not pick the protocols. Written rules cut sigrok's 130 decoders down to 37. Of the other 93, 59 only add messages on top of another protocol, 13 are not protocols, 9 were already built, 10 are too fast or too wide for the chip, and 2 are other cases ([all 130](docs/prereg/list.txt)). I committed to the list by its hash, froze the hardware, then opened it. All 37 pass, from infrared remotes to LIN and USB Power Delivery, in at most 313 of the 1,024 program words ([rules and results](docs/prereg.md)). Two things to know:
   - Loads, stores and a second CRC setting were specified before the hash and built after it, and a bug was fixed. 19 of the 37 programs use loads or stores. The sessions that built them were not given the list.
   - Passing means that a sigrok decoder and the chip tests accept the pins. Only 6 of the 37 were written with the standard open ([standards](docs/standards.md)).
3. **Outside judges.** Linux, GDB, OpenOCD, sigrok, scapy and zlib decide whether the pins are right. None of them was written for this project. Eight of the sealed protocols have a second judge besides sigrok: the Linux kernel's infrared decoders, pymodbus, python-dali, rtl_433 and multimon-ng ([second judges](docs/second-judges.md)).
4. **Agents that check each other.** AI agents wrote the hardware. Another, which never read it, wrote the model it is compared with on every clock. Others tested the finished firmware again, most of them without opening it. Of the 54 faults, 52 are fixed and 2 are documented limits ([what they found](docs/firmware-verification.md)).

## Eight Demos

The first seven need Linux with QEMU, GDB or OpenOCD ([packages](#run-it)). Each is one command, and `python3 scripts/bench.py` lists them. [CI](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/demos.yaml) runs them against the RTL.

| Demo | What happens |
|---|---|
| [GDB stops a live I2C bus](demos/breakpoints/README.md) | The run above, `bench.py monitor`. In a second one, `sensor`, a thermometer sends 21 degrees and Linux reads 91 |
| [GDB runs the bus backwards](demos/breakpoints/README.md#who-wrote-this-value) | A limit in an EEPROM is wrong and nobody saw it happen. `reverse-continue` finds the write that did it, in the bytes that passed |
| [GDB stops a serial line](demos/serial-break/README.md) | A Linux laptop types `rm -rf /data`. GDB changes three letters on the wire, and the server runs `ls -rl /data` |
| [GDB stops the Enter key](demos/usb-break/README.md) | QEMU's own USB keyboard types `rm -rf /data` at a Linux shell. GDB turns Enter into Ctrl+C in the cable, and the files survive |
| [Linux sees a USB keyboard](demos/usb/README.md) | The chip is the keyboard. Linux binds `usbhid` and reads the line it types |
| [GDB debugs a RISC-V core](demos/jtag-gdb/README.md) | GDB loads, breaks and single-steps. One engine makes all of the about 577,000 JTAG clocks |
| [Linux pings the chip](demos/ping/README.md) | Two programs answer ARP and ping over 10BASE-T: 508 of 508, 500 of them in a flood |
| [The chip in a browser](https://vigneshnagarajan.me/Chameleon-ASIC/) | The same Hardcaml source, compiled to JavaScript. [Write a program](https://vigneshnagarajan.me/Chameleon-ASIC/#try) and see the pins, or [run any of the 37 sealed protocols](https://vigneshnagarajan.me/Chameleon-ASIC/#exam) on recorded inputs |

## How It Works

<p align="center">
  <img src="docs/images/chameleon-block.svg" width="900" alt="Block diagram: the host MCU talks SPI to the host interface, which loads the shared program SRAM and feeds four engines that share one pipeline. The engines drive two lanes that do CRC, stuffing, line coding and clock recovery, and a crossbar routes engine pins and lane lines to 19 chip pins.">
</p>

Small cycle-exact state machines, like the RP2040's PIO, have no CRC unit and no bit stuffer. At USB rates most of that work goes back to the CPU. Chameleon splits the work:

- Four **engines** run framing, addressing, handshakes and timeouts from a shared memory of 1,024 words. They take turns on one pipeline, 15 million instructions per second each.
- Two **lanes** do the work on every bit: CRC, stuffing, line codes, clock recovery. Registers configure them.
- A **crossbar** connects any engine pin or lane line to the 19 protocol pins: 5 inputs, 6 outputs and 8 that do both.

<p align="center">
  <img src="docs/images/floorplan.svg" width="900" alt="The routed chip layout. The program SRAM is the green block at the lower left. Red and purple rows of standard cells fill the rest.">
</p>

<p align="center"><i>The routed layout, about 1.0 mm² (8x4 tiles, the largest Tiny Tapeout size). It holds 39,530 standard cells, at 56.1% utilization, and the 0.140 mm² program SRAM. The first try <a href="docs/explainers/06-making-it-route.md">did not route</a>.</i></p>

## Protocols

UART, SPI and I2C in both roles, low-speed USB, CAN at up to 1 Mbit/s, 10BASE-T Ethernet with ARP and ping, JTAG, SWD, PS/2 and WS2812. Then the sealed 37, and since then a pager transmitter, packet radio and weather sensors. One test runs four at once. [Protocols](docs/protocols.md) has the roles, program sizes and judges, [rates](docs/rates.md) the fastest setting that still passes, and [adding a protocol](docs/adding-a-protocol.md) the four steps to a new one.

## Results

[Claims and evidence](docs/evidence.md) gives each number's source and what its check does not cover. The main ones:

| Check | Result |
|---|---|
| Timing at 60 MHz | Met in all corners with nominal wires: setup slack +0.890 ns, hold slack +0.091 ns ([CI run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51630964140)). In the slow corner the wires may be 9% worse, in the typical one more than 40% ([margin](docs/layout-margin.md)) |
| Layout | 0 routing DRC, LVS and antenna errors. Tiny Tapeout precheck passes. Open warnings: 32 slew, 7 capacitance, 5 fanout, 23 Magic overlaps at the SRAM, where the precheck's KLayout rules find nothing |
| Routed netlist | Proved equivalent to the RTL. Passes 207 of 207 chip tests, and 99 of 99 with slow-corner delays, without the longest ones ([netlist checks](docs/netlist-checks.md)) |
| Chip tests | 322 of 322 through the pins on every push, 631 in the full check. They reach every line of the RTL |
| Engine core against the model | 51.2 million random clocks, every output compared, no mismatch |
| Formal | 45 SymbiYosys tasks: 16 unbounded proofs, 24 bounded checks, 5 covers ([formal](formal)) |
| Mutation testing | [Firmware](docs/mutation-firmware.md): 247 of 330 sampled changes caught, 64 of the others have no effect by one reader's verdict, 18 were holes in the tests and are closed. [Engine core](docs/mutation-core.md): 148 of 150 sampled changes caught, the other 2 have no effect. [Rest of the chip](docs/mutation-chip.md): 522 of 527 caught by tests. An equivalence proof rejects all 527. Its reference reuses the chip's SPI and crossbar blocks, each proved separately |

USB and Ethernet are not compliance tested, and a sigrok decoder can be more tolerant than a standard. Known faults and limits are in [limitations](docs/limitations.md).

## Run It

On Ubuntu 24.04 or 26.04, or in WSL, from a path without spaces. This tests one program at the chip's pins, then gives you a GDB prompt on a simulated bus:

```bash
sudo apt install git make g++ iverilog verilator gdb python3-venv
python3 -m venv ~/chameleon-venv && source ~/chameleon-venv/bin/activate
pip install -r test/requirements.txt hypothesis
python3 scripts/check_jobs.py --no-ocaml --only ps2   # about 3 minutes
bash demos/breakpoints/play.sh
```

The demos with Linux in them need Ubuntu 26.04 and these:

```bash
sudo apt install bc qemu-system-x86 busybox-static zstd cpio openocd gdb-multiarch gcc-riscv64-unknown-elf iputils-ping iproute2
```

The first run downloads an Ubuntu kernel, about 190 MB. After that a demo takes 10 seconds to 2 minutes. The JTAG demo also fetches the RISC-V core it debugs from GitHub.

Every check, with OCaml and the formal tools, and then the layout ([setup](docs/PLAN.md#10-environment-setup)):

```bash
bash scripts/setup_wsl.sh   # one-time toolchain install, no sudo
bash scripts/check.sh       # every check, RTL included
bash scripts/harden.sh      # LibreLane flow to GDS
```

## Read More

- **Design:** [architecture](docs/architecture.md), [ISA](docs/isa.md), [host interface](docs/host-interface.md), [datasheet page](docs/info.md)
- **Plain-language notes:** [explainers](docs/explainers), one per subsystem
- **Verification:** [how the chip is checked](docs/verification.md), [AI usage log](docs/ai-log.md)
- **Decisions:** [plan](docs/PLAN.md), with the decision log
- **When a chip arrives:** [self-test for the demo board](bringup/README.md)

*AI agents, mostly Claude Code, wrote the RTL, tools, tests and docs. The owner, [Vignesh Nagarajan](https://github.com/vignesh-nagarajan-vn), made the design decisions.*
