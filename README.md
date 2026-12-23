<h1 align="center"><img src="docs/logo.svg" height="40" alt=""> Chameleon ASIC</h1>

<p align="center"><b>A chip judged by software it did not write, built by AI agents that check each other</b></p>

<p align="center">
Chameleon is a protocol emulator ASIC. It learns digital protocols after fabrication, from firmware: UART, SPI and I2C in both roles, low-speed USB in both directions, JTAG, SWD, PS/2, CAN, WS2812 LEDs and 10BASE-T Ethernet (Linux can ping it), several at once.
Four cycle-exact engines run the control flow. Two protocol-neutral lanes do the bit work (CRC, bit stuffing, line coding, clock recovery) on every clock.
</p>

<!--- Status --->
<p align="center"><sub><b>Status:</b></sub></p>
<p align="center">
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/test.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/test.yaml/badge.svg"></a>
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/gds.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/gds.yaml/badge.svg"></a>
  <a href="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/docs.yaml"><img src="https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/docs.yaml/badge.svg"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-1a5fb4.svg"></a>
</p>

<!--- Design, silicon and verification --->
<p align="center"><sub><b>Design, silicon & verification:</b></sub></p>
<p align="center">
  <img src="https://img.shields.io/badge/Hardcaml-1F2937?style=for-the-badge">
  <img src="https://img.shields.io/badge/OCaml-%23EC6813.svg?style=for-the-badge&logo=ocaml&logoColor=white">
  <img src="https://img.shields.io/badge/python-3670A0?style=for-the-badge&logo=python&logoColor=ffdd54">
  <img src="https://img.shields.io/badge/Tiny%20Tapeout-IHP%20130nm-0B7285?style=for-the-badge">
  <img src="https://img.shields.io/badge/LibreLane-OpenROAD-2B8A3E?style=for-the-badge">
  <img src="https://img.shields.io/badge/cocotb-Verilator-C92A2A?style=for-the-badge">
  <img src="https://img.shields.io/badge/SymbiYosys-5F3DC4?style=for-the-badge">
  <img src="https://img.shields.io/badge/sigrok-E67700?style=for-the-badge">
</p>

<!--- Tooling --->
<p align="center"><sub><b>Tooling:</b></sub></p>
<p align="center">
  <img src="https://img.shields.io/badge/Claude%20Code-D97757?style=for-the-badge&logo=claude&logoColor=white">
  <img src="https://img.shields.io/badge/GitHub%20Actions-%232671E5.svg?style=for-the-badge&logo=githubactions&logoColor=white">
  <img src="https://img.shields.io/badge/WSL2-Ubuntu-E95420?style=for-the-badge&logo=ubuntu&logoColor=white">
</p>

## Judge it in 60 seconds

Python 3 and nothing else. This runs two protocol programs on the golden model and decodes the pins; `zlib` judges the Ethernet frame:

```bash
git clone https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC && cd Chameleon-ASIC
```

```bash
python3 scripts/quickstart.py
```

Then:

- **[Claims and evidence](docs/evidence.md):** every headline number, the CI run or report behind it, and what the check does not cover. A script writes the page.
- **[Playground](https://vigneshnagarajan.me/Chameleon-ASIC/):** the Hardcaml chip in your browser.
- **[Write-up](docs/writeup.md):** the whole project for a first-time reader, with the detail in [protocols](docs/protocols.md), [verification](docs/verification.md) and [limitations](docs/limitations.md).
- **`scripts/check.sh`:** the full check, RTL included ([setup](#run-it)).

The project rests on three things:

1. **Protocol-neutral hardware.** No protocol is named in the engines, lanes or crossbar. A protocol is a program and a few register values.
2. **Outside judges.** The Linux USB and network stacks, GDB and OpenOCD, sigrok, scapy and zlib decide whether the pins are right.
3. **Agents that check each other.** One AI agent wrote the hardware. Another, which never read it, wrote the model that the hardware is compared with on every clock. A third tested every program from the protocol standards alone and [found 11 faults](docs/firmware-verification.md) in firmware that had passed everything. Every disagreement is [logged](docs/ai-log.md), with the bugs it found on both sides.

<p align="center">
  <img src="docs/images/chameleon-block.svg" width="900" alt="Block diagram: the host MCU talks SPI to the host interface, which loads the shared program SRAM and feeds four engines that share one pipeline. The engines drive two lanes that do CRC, stuffing, line coding and clock recovery, and a crossbar routes engine pins and lane lines to 19 chip pins.">
</p>

## Five demos

- **GDB stops a live bus.** Chameleon sits on the I2C wires between Linux and a temperature sensor. A watchpoint in stock GDB freezes the read on the wire, changes 21 to 91 and lets it go on. Linux reports 91 degrees and no error ([demos/breakpoints](demos/breakpoints/README.md)).
- **Linux enumerates Chameleon as a USB keyboard.** Ubuntu in QEMU, through a usbredir bridge to the simulated chip, binds `usbhid` and reads a line the chip types. Linux picks every control request itself ([demos/usb](demos/usb/README.md)).
- **GDB debugs a RISC-V core through Chameleon's JTAG.** OpenOCD drives a simulated Hazard3 core, and one of Chameleon's engines generates every JTAG clock. GDB loads, breaks and single-steps ([demos/jtag-gdb](demos/jtag-gdb/README.md)).
- **Linux pings the chip over 10BASE-T.** Two programs on the chip answer ARP and ping with no host involved. The Linux network stack checks the answers: 500 of 500 in a flood, and packets up to 1,500 bytes ([demos/ping](demos/ping/README.md)).
- **The Hardcaml chip runs in a browser.** The same source, compiled to JavaScript, loads programs and shows the pins: [vigneshnagarajan.me/Chameleon-ASIC](https://vigneshnagarajan.me/Chameleon-ASIC/).

## What it is

A protocol emulator has to speak protocols nobody listed when the chip was made. The RP2040's PIO shows that small cycle-exact state machines get you far, but every bit costs instructions, so CRC, bit stuffing and NRZI at USB rates are out of reach.

Chameleon splits the work. **Engines** run framing, addressing, handshakes and timeouts from a shared 1024-word SRAM, with an ALU, pattern waits with timeouts and cross-engine event flags. **Lanes** handle the bit level every clock, and are configured by registers, not by protocol: a CRC polynomial, a stuff rule, a line code, a sync pattern. CAN, for example, is a CRC15 polynomial, a 5-identical-bits stuff rule and a 13-word program. A **crossbar** puts any engine pin or lane line on any of the 19 protocol pins.

The RTL was first frozen on 2026-12-20 (tag [`rtl-freeze`](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/releases/tag/rtl-freeze)). Protocols added after it are firmware only. The RTL was then reopened once, for two bug fixes and ISA v1.4 (`LD`, `ST` and a second CRC preset, decision D-28): `git log rtl-freeze.. -- src/chameleon.v` lists every change.

## Protocols

| Protocol | Roles | Bit work done by | Program |
|---|---|---|---|
| UART | TX, RX with framing errors | engine, or a lane | [uart_tx](programs/uart_tx), [uart_rx](programs/uart_rx), [lane_uart](programs/lane_uart) |
| SPI | controller, target (any length), streaming | engine | [spi_controller](programs/spi_controller), [spi_target](programs/spi_target) |
| I2C | controller and target: reads, writes, repeated START | engine | [i2c_controller](programs/i2c_controller), [i2c_target](programs/i2c_target) |
| USB low-speed | TX (token, data, handshake), RX (data packets) | lane: NRZI, stuffing, CRC5 and CRC16, clock recovery | [usb_ls](programs/usb_ls) |
| CAN 2.0B | full node: TX, RX, ACK, arbitration, retry (after the freeze) | lanes: CRC15, stuffing, clock recovery; engine: bit checks, retry | [can](programs/can) |
| WS2812 LEDs | TX, frame buffer in program memory (after the freeze) | engine | [ws2812](programs/ws2812) |
| JTAG | controller (after the freeze) | engine | [jtag](programs/jtag) |
| SWD | controller (after the freeze) | engine: ACK branch, parity check and generation | [swd](programs/swd) |
| PS/2 | device (after the freeze) | engine: open drain, odd parity, host inhibit | [ps2](programs/ps2) |
| 10BASE-T Ethernet | TX and RX at 10 Mbit/s, both at once (after the freeze). RX tolerates 8.3 ns of edge jitter; the standard asks for 13.5 | lane: Manchester, CRC-32, clock recovery, line states; engine: `LD`, `ST` | [10base_t](programs/10base_t) |
| ARP and ping | answers requests on its own (after the second freeze) | lanes: as 10BASE-T; engine: header checks, reply built in place | [ping](programs/ping) |
| I2C breakpoints | between a controller and its devices: stops on a byte, shows it, changes it (after the second freeze) | engine: clock stretching on both sides, `LD`, `ST` | [i2c_break](programs/i2c_break) |
| **37 more, from a sealed list** | drawn by a rule and sealed by a hash before the final hardware, opened after it: **37 of 37 pass** ([results](docs/prereg.md)) | engine, and a lane for some | [programs](programs) |
| Capture and replay | any 8 input pins, then any 8 output pins | engine: `ST` and `LD` on program memory | [capture_replay](programs/capture_replay) |

Every protocol has a test on the full chip through its pins. sigrok's decoders, or a reference encoder or target model written separately in Python, judge the waveforms. One more test runs USB, UART in both directions and WS2812 on four engines and both lanes at the same time. Another puts the chip between two UART devices: it sniffs the traffic through the crossbar, then rewrites it in transit.

The [rate table](docs/rates.md) gives the fastest setting at which each program still passes its test: SPI controller 5 Mbit/s, CAN transmit 3.16 Mbit/s, a full CAN node 1 Mbit/s, JTAG and SWD 3.75 MHz, UART through a lane 30 Mbit/s. The [lane matrix](docs/lane-matrix.md) shows which lane features each protocol reuses.

## Results

[Claims and evidence](docs/evidence.md) has every number with its source and its limits. The main ones:

| Check | Result | Evidence |
|---|---|---|
| Timing at 60 MHz | setup met in all corners (slow +0.897 ns), hold met (fast +0.092 ns); 63.4 MHz worst-corner maximum | CI [gds run 50992173614](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/50992173614) on tag `rtl-freeze-2` |
| Layout | 0 routing DRC, 0 LVS, 0 antenna errors; 56.1% standard-cell use; Tiny Tapeout precheck passes | same run |
| The netlist is the RTL | routed netlist proved equivalent, all 4,414 state bits matched (Yosys EQY); 115 of 115 chip tests pass on it without delays, 73 of 73 with slow-corner delays | [netlist-checks.md](docs/netlist-checks.md) |
| Chip tests (RTL) | 299 tests through the pins in every check, 130 of them for the sealed list and 54 written from the standards by a session that did not open the firmware ([11 findings](docs/firmware-verification.md), 9 fixed), 100 second tests of the sealed-list programs (10 faults, still open), and 15 longer ones on demand; they reach every line of the RTL and 81.3% of toggle directions | [test/](test), [docs/coverage](docs/coverage) |
| Lockstep with the golden model | every output on every clock: 30.7 million random clocks, no mismatch; a nightly run takes new seeds | [test/lockstep](test/lockstep) |
| Formal | 45 SymbiYosys tasks: 16 unbounded proofs (among them: everything on the chip outside the engine core matches the spec), 24 bounded checks, 5 covers | [formal/](formal) |
| Mutation testing | core with lanes: 148 of 150 killed, 2 proven equivalent; engine block: 45 of 48; the rest of the chip: 522 of 527, every operator | [mutation-core.md](docs/mutation-core.md), [mutation-chip.md](docs/mutation-chip.md), [mutation.md](docs/mutation.md) |
| Independent verification | a separate agent that never read the RTL wrote the model, lockstep and the crossbar and host SPI proofs; 53 rulings on the spec | [ai-log.md](docs/ai-log.md) |

Open warnings on the layout to submit: 32 slew (slow corner), 7 capacitance and 5 fanout. Setup and hold are met there.

## Run it

Linux tools run in WSL from a space-free path (setup in [PLAN section 10](docs/PLAN.md)):

```bash
scripts/setup_wsl.sh   # one-time toolchain install, no sudo
scripts/check.sh       # generation, expect tests, lint, chip tests, pytest, lockstep, formal (about 23 minutes on 4 cores)
scripts/harden.sh      # LibreLane flow to GDS
scripts/precheck.sh    # Tiny Tapeout precheck on the last harden
scripts/gl.sh          # gate-level simulation of the hardened netlist
```

## Docs

- [Write-up](docs/writeup.md): the whole project for a first-time reader
- [Architecture](docs/architecture.md), [ISA](docs/isa.md), [host interface](docs/host-interface.md)
- [Adding a protocol](docs/adding-a-protocol.md): the four steps every post-freeze protocol took, with PS/2 as the example
- [Explainers](docs/explainers): engines and lanes, golden model, lockstep, host interface, crossbar, making it route, a CAN bus, answering a ping, the shell proof, the second reader, after the freeze (blind challenge and mutation testing)
- [AI usage log](docs/ai-log.md): how the work was split between agents, and every spec dispute
- [Plan](docs/PLAN.md): status, decision log, schedule and risks
- [Datasheet page](docs/info.md): pinout and quick start

## Competition

- **Competition:** [Jane Street Protocol Emulator ASIC Competition](https://blog.janestreet.com/protocol-emulator-asic-competition/)
- **Competitor:** Vignesh Nagarajan ([vignesh-nagarajan-vn](https://github.com/vignesh-nagarajan-vn)), solo entry
- **Target:** Tiny Tapeout IHP SG13CMOS5L, 8x4 tiles, 60 MHz, top module `tt_um_vignesh_nagarajan_vn_chameleon`
- **AI use:** Claude Code wrote the RTL, tools, tests and docs; the owner made the design decisions. Details in the write-up and the AI usage log.
