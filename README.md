<h1 align="center"><img src="docs/logo.svg" height="40" alt=""> Chameleon ASIC</h1>

<p align="center"><b>A chip that learns protocols after it is made. It can stop a live bus on a breakpoint.</b></p>

<p align="center">
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/test.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/test.yaml/badge.svg"></a>
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/gds.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/gds.yaml/badge.svg"></a>
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/docs.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/docs.yaml/badge.svg"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-1a5fb4.svg"></a>
</p>

<p align="center">
  <img src="docs/images/breakpoint.gif" width="900" alt="One I2C read, recorded on both sides of the chip. The sensor sends 21. GDB stops the bus for 3.5 ms and sets the byte to 91. Linux receives 91 and prints 91000.">
</p>

Linux asks a temperature sensor for a reading. A watchpoint in GDB stops the bus in the middle of the answer. I change 21 to 91 and let it go on, and Linux reports 91 degrees and no error. GDB and the Linux driver are standard copies. Between them sits Chameleon, running a program of 196 words ([how it works](demos/breakpoints/README.md)). Another 97 words do the same [on a serial line](demos/serial-break/README.md), where `rm` becomes `ls` between two Linux machines.

Chameleon is a solo entry in the [Jane Street protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/): one reprogrammable chip, written in Hardcaml, laid out for Tiny Tapeout on IHP's 130 nm process at 60 MHz. Nothing is fabricated yet, so everything here is simulation or layout.

**[Stop the bus yourself, in the browser](https://vigneshnagarajan.me/Chameleon-ASIC/)** · **[Read the write-up](docs/writeup.md)** · **[Check the claims](docs/evidence.md)**

## Judge It in 60 Seconds

Python 3 and nothing else. This runs two protocol programs on the reference model and decodes the pins. `zlib` judges the Ethernet frame:

```bash
git clone https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC && cd Chameleon-ASIC
```

```bash
python3 scripts/quickstart.py
```

## Why It Is Different

1. **No protocol in the hardware.** The engines, lanes and crossbar name none. A protocol is a program and a few register values. CAN, for example, is a CRC polynomial, a stuffing rule and a short program.
2. **A sealed exam.** A rule took 37 protocols from sigrok's catalogue, and a hash sealed the list before the final hardware. All 37 pass, in firmware only ([rules and results](docs/prereg.md)).
3. **Outside judges.** Linux, GDB, OpenOCD, sigrok, scapy and zlib decide whether the pins are right. I wrote none of them.
4. **Agents that check each other.** One AI agent wrote the hardware. Another, which never read it, wrote the model it is compared with on every clock. A third tested the firmware from the standards alone and found faults in programs that had passed everything ([what it found](docs/firmware-verification.md)).

## Six Demos

The first five are one command each (`python3 scripts/bench.py` lists them), and [CI](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/demos.yaml) runs them.

| Demo | What happens |
|---|---|
| [GDB stops a live I2C bus](demos/breakpoints/README.md) | The run above, plus a write to an EEPROM changed on its way. In a second run Linux makes the edges itself and the device is QEMU's: a monitor that Linux then calls `GDB was here` |
| [GDB stops a serial line](demos/serial-break/README.md) | A Linux laptop types `rm -rf /data`. GDB changes three letters on the wire, and the server runs `ls -rl /data` |
| [Linux sees a USB keyboard](demos/usb/README.md) | Linux enumerates the chip, binds `usbhid` and reads the line it types |
| [GDB debugs a RISC-V core](demos/jtag-gdb/README.md) | An engine makes every JTAG clock. GDB loads, breaks and single-steps |
| [Linux pings the chip](demos/ping/README.md) | Two programs answer ARP and ping over 10BASE-T: 500 of 500 in a flood |
| [The chip in a browser](https://vigneshnagarajan.me/Chameleon-ASIC/) | The same Hardcaml source, compiled to JavaScript. Stop a bus and change the byte yourself |

## How It Works

<p align="center">
  <img src="docs/images/chameleon-block.svg" width="900" alt="Block diagram: the host MCU talks SPI to the host interface, which loads the shared program SRAM and feeds four engines that share one pipeline. The engines drive two lanes that do CRC, stuffing, line coding and clock recovery, and a crossbar routes engine pins and lane lines to 19 chip pins.">
</p>

Small cycle-exact state machines, like the RP2040's PIO, get far. But every bit costs instructions, so CRC, bit stuffing and line coding at USB rates are out of reach. Chameleon splits the work:

- Four **engines** run framing, addressing, handshakes and timeouts from a shared memory of 1,024 words.
- Two **lanes** do the work on every bit: CRC, stuffing, line codes, clock recovery. Registers configure them.
- A **crossbar** puts any engine pin or lane line on any of the 19 protocol pins.

## Protocols

UART, SPI and I2C in both roles, low-speed USB, CAN, 10BASE-T Ethernet with ARP and ping, JTAG, SWD, PS/2 and WS2812, several at once. Then the 37 of the sealed list. [Protocols](docs/protocols.md) has the roles, program sizes and judges, [rates](docs/rates.md) the fastest setting that still passes, and [adding a protocol](docs/adding-a-protocol.md) the four steps to a new one.

## Results

[Claims and evidence](docs/evidence.md) lists every number with its source and what the check does not cover. A script writes that page. The main ones:

| Check | Result |
|---|---|
| Timing at 60 MHz | Setup and hold met in all corners ([CI run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/50992173614)) |
| Layout | 0 routing DRC, LVS and antenna errors. Tiny Tapeout precheck passes. Open warnings: 32 slew, 7 capacitance, 5 fanout |
| Netlist | Proved equivalent to the RTL, and passes the chip tests ([netlist checks](docs/netlist-checks.md)) |
| Chip tests | 309 through the pins. They reach every line of the RTL |
| Lockstep with the model | 30.7 million random clocks, every output on every clock, no mismatch |
| Formal | 45 SymbiYosys tasks, 16 of them unbounded proofs ([formal](formal)) |
| Mutation testing | 148 of 150 injected bugs caught in the core, and the other 2 change nothing ([report](docs/mutation-core.md)) |

Known faults and limits are in [limitations](docs/limitations.md). [The digital bench](docs/bench.md) says which parts around the chip are ours, and what a simulation cannot show.

## Run It

The tools run on Linux or in WSL, from a path without spaces ([setup](docs/PLAN.md)):

```bash
scripts/setup_wsl.sh   # one-time toolchain install, no sudo
scripts/check.sh       # every check, RTL included
scripts/harden.sh      # LibreLane flow to GDS
```

## Read More

- **Design:** [architecture](docs/architecture.md), [ISA](docs/isa.md), [host interface](docs/host-interface.md), [datasheet page](docs/info.md)
- **Plain-language notes:** [explainers](docs/explainers), one per subsystem
- **Verification:** [how the chip is checked](docs/verification.md), [AI usage log](docs/ai-log.md) with every dispute between the agents
- **Decisions:** [plan](docs/PLAN.md), with the decision log

Claude Code wrote the RTL, tools, tests and docs. The owner, [Vignesh Nagarajan](https://github.com/vignesh-nagarajan-vn), made the design decisions.
