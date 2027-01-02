# Chameleon: Project Plan

A reprogrammable protocol emulator ASIC for the Jane Street protocol emulator ASIC competition, built on the Tiny Tapeout IHP 130 nm shuttle.

| | |
|---|---|
| Plan version | 2.0, revised 2026-12-20 (sprint 2, D-28 to D-31) |
| Sprint 1 | 2026-12-14 to 2026-12-20, done: chip hardened, precheck green, first freeze (tag `rtl-freeze`) |
| Sprint 2 | **2026-12-21 to 2026-12-31**: ISA v1.4 hardware window, headline demos, verification numbers, write-up |
| RTL freeze 2 | **2026-12-22** (commit `4f2eff7`, tag `rtl-freeze-2`; planned Dec 24) |
| Fully done | **2026-12-31** |
| Internal submit target | As soon as Jane Street posts the form, **no later than 2027-01-16** |
| Competition deadline | **2027-01-18, 11:59pm AoE** (Anywhere on Earth) |
| Top module | `tt_um_vignesh_nagarajan_vn_chameleon` |
| Tile size | 8x4 (the maximum) |
| HDL | Hardcaml (OCaml), emitting Verilog for the Tiny Tapeout flow |
| Target clock | 60 MHz |

## How to read this document

This file is the single source of truth for what we are building, why, and in what order. It is written for two audiences:

- **Humans** (the owner, reviewers, judges reading the history): start with [Owner priorities](#1-owner-priorities), [Design goals](#4-design-goals-and-evidence) and [Schedule](#9-schedule-and-gates).
- **Agents** (Claude Code sessions working in this repo): read [Agent operating rules](#13-agent-operating-rules) and [Status](#16-status) first, then the section for the task at hand. Treat the [Decision log](#14-decision-log) as binding. Do not reopen a decided item without new evidence.

Words like "v0" or "draft" mark designs that are expected to change. Everything else is a commitment until the decision log says otherwise.

---

## 1. Owner priorities

Ranked. When two priorities conflict, the higher one wins.

**1. Get selected for tapeout.** About four designs will be fabricated. Every choice is judged by whether it moves the design up the judges' list. The judging order, as stated by Jane Street, is flexibility first, then protocols demonstrated, unique architecture, design and verification approach, and the write-up, which they weigh heavily.

**2. Ship a clean, passing design on time.** A green Tiny Tapeout precheck by the deadline beats a brilliant design that does not harden. Scope is cut before the deadline moves. A passing GDS build must exist at every point after gate G1 (Dec 15).

**3. Take the road less traveled, with a reason.** The owner wants an implementation that differs from the typical entry (Hardcaml, protocol-neutral building blocks, reverse-engineering features, unusual verification). Novelty is never added for its own sake: each unusual choice must also strengthen one of the judging criteria.

**4. The owner designs and directs, AI builds.** The owner designed Chameleon and directs its construction. Every system and design decision is the owner's, mostly made from one question with a recommendation attached. AI agents, mostly Claude Code, write the RTL, software, tests and documentation. The competition allows AI tools and requires describing their use, so the write-up will describe the method in full.

**5. The owner can explain every major decision.** This is also a hiring channel for Jane Street. Each subsystem gets a plain-language explanation the owner can study and defend.

House conventions that follow from these:

- Commits are authored by the owner and carry **no AI co-author trailers**. AI usage is disclosed in the write-up, not in commit metadata.
- The repo is **public** since 2026-12-20 (D-07, changed by the owner). Every push is published.
- The working copy lives in the owner's Windows `Projects` folder, in a directory named `Jane Street ASIC Comp` (the GitHub repo itself is `Chameleon-ASIC`). Linux tools run through WSL2, from a space-free symlink to that directory (section 10.1).

## 2. The competition, condensed

Source: [Jane Street blog post](https://blog.janestreet.com/protocol-emulator-asic-competition/) (published 2026-09-10, with FAQ). There is no separate rules page. Questions go to `asic-competition@janestreet.com`.

### 2.1 The task

Design an open-source, general-purpose **protocol emulator ASIC**: a chip that can be **reprogrammed after fabrication** to speak digital protocols "within its timing and I/O constraints". Fixed UART, SPI or I2C blocks are explicitly not the goal. Inspirations named: the RP2040 PIO and the TI Sitara PRU, "and consider what you'd do differently". A CPU is not required; an embedded FPGA fabric or several engines are also allowed.

- Baseline protocols: UART, SPI, I2C.
- Stretch protocols: low-speed USB, 10 Mbit Ethernet. Also suggested: JTAG, SWD, PS/2, CAN.
- For USB and Ethernet, more of the protocol done on chip (line coding, CRC, clock recovery) is better.
- Supporting several protocols at once, and both controller and target roles, is a plus.
- The program-loading path is part of the design. The demo board's microcontroller is the natural host.

### 2.2 Physical constraints

| Item | Value | Notes |
|---|---|---|
| Process | IHP SG13CMOS5L, 130 nm | Via Tiny Tapeout, template `ttihp-verilog-template` |
| Area | 8x4 tiles = 32 tiles | About 202 x 155 um per tile, about 1.0 mm² total |
| Logic budget | About 1K cells per tile | Roughly 32K cells, before clock tree and routing margin |
| Pins | 8 in, 8 out, 8 bidirectional | Plus `clk` and `rst_n`. No analog pads |
| I/O speed | About 66 MHz max out | About 10 ns round trip through pads and mux (TT estimates) |
| Clock | Our choice | 60 MHz confirmed OK by Tiny Tapeout |
| Supply | 1.2 V core, 3.3 V demo board I/O | |
| Reset | `rst_n`, active low | Flops do not power up at 0. Deselected designs lose state |
| Memory | IHP SRAM macros allowed | No limit beyond area. Power-pin issues need `ExtendPowerStripes` |
| Power | No limit stated | |

Demo board clock: the RP2350 runs at 120 MHz from a 12 MHz crystal and divides by 2 to give 60 MHz, measured at 50% duty and +92 ppm on one board. 10BASE-T needs ±100 ppm, so Ethernet would want a dedicated oscillator.

### 2.3 Judging

"There's no fixed weighting." The criteria in the order Jane Street lists them:

1. **Flexibility**: can it be reprogrammed for protocols it was not designed for?
2. **Protocols demonstrated.**
3. **Unique architecture capabilities.**
4. **Design and verification approach.** They mention Hardcaml, formal methods, constrained random testing and AI-assisted verification.
5. **Write-up**, weighed heavily, for readability and for clearly explaining new techniques or flows.

They also state that "a design with fewer protocols but a strong architecture and verification approach can definitely be competitive." Each winner gets a full 8x4 slot, so designs that use the area well are favored.

### 2.4 Deliverables

A public repo containing:

- [x] RTL and tests
- [x] A passing GDS build and precheck from the Tiny Tapeout flow (again for `rtl-freeze-2`)
- [x] Architecture and instruction-set documentation
- [x] An assembler or toolchain with example programs
- [x] A verification write-up (draft; final in sprint 2)
- [ ] Optional: video or demo (browser playground and the Linux USB demo in sprint 2)

Gate-level simulation is strongly recommended. AI tool use must be described in the write-up. After the deadline, Jane Street may ask winners for small non-functional fixes such as re-hardening on a newer flow.

### 2.5 Dates and prize

- Deadline: 2027-01-18, 11:59pm AoE. The [submission form](https://docs.google.com/forms/d/e/1FAIpQLSedL7exSkltl9oOoXaoSXMcSUmv0WwTRk4mNAC9xCSn_HaEyQ/viewform) is posted (seen 2026-12-24); the answers are in [submission-form.md](submission-form.md).
- Winners announced early February 2027.
- About four designs taped out on the March 2027 CMOS5L shuttle. Winners receive a fabricated chip on a Tiny Tapeout demo board.
- Sign-up form (updates only, not a commitment): <https://docs.google.com/forms/d/e/1FAIpQLSeF7fq756MegxZRQxotBwUJYZx-cL9MrGjxV0z4uD_J0sADxQ/viewform>

### 2.6 Useful links

| Resource | URL |
|---|---|
| Verilog template | <https://github.com/TinyTapeout/ttihp-verilog-template> |
| SRAM example | <https://github.com/TinyTapeout/ttihp-cmos5l-sram-example> |
| SRAM macro walkthrough | <https://kdp1965.github.io/ihp-um-janestreet-prism/ihp_sram_macro.html> |
| Local hardening guide | <https://www.tinytapeout.com/guides/local-hardening/> |
| Pinout conventions | <https://tinytapeout.com/specs/pinouts/> |
| Demo board | <https://tinytapeout.com/specs/pcb-etr/> |
| Demo board MicroPython SDK | <https://github.com/TinyTapeout/tt-micropython-firmware> |
| Custom clock / SDC FAQ | <https://tinytapeout.com/faq/#how-can-i-map-an-additional-external-clock-to-one-of-the-gpios> |
| Hardcaml | <https://hardcaml.org/> |
| Tiny Tapeout Discord | <https://discord.gg/rMmn8kXJng> |

---

## 3. Prior art

Jane Street names two inspirations.

- **RP2040 PIO.** Small state machines sharing 32 instructions, with shift registers, FIFOs, side-set and a fractional divider. Pin timing is exact. Limits: no arithmetic, and every bit costs instructions. Corrected on 2026-12-27: this line said that CRC, stuffing and NRZI at USB rates do not fit. [Pico-PIO-USB](https://github.com/sekigon-gonnoc/Pico-PIO-USB) does full-speed USB: PIO moves and decodes the bits, the processor computes the CRC and prepares what is sent. The limit is that it needs the processor.
- **TI Sitara PRU.** A full 32-bit core with fast GPIO and deterministic timing. Limits: most protocols are bit-banged in software, so the line rate is bounded by instructions per bit.

Chameleon keeps PIO's cycle-exact pin model, adds an ALU, 1024 words of shared memory with loads and stores, and moves bit-level work (CRC, stuffing, line codes, clock recovery) into two protocol-neutral lanes. Write-up section 2 has the comparison.

---

## 4. Design goals and evidence

Each goal serves a judging criterion (section 2.3) and has evidence a reader can check.

| # | Goal | Criterion | Evidence |
|---|---|---|---|
| A | Protocols added after the design, in firmware only | Flexibility | Two freeze tags (`rtl-freeze`, `rtl-freeze-2`). A protocol list sealed by hash before it was opened (D-31). Every later protocol is a program plus a chip test with an outside decoder and a check that must fail |
| B | Protocol-neutral building blocks | Flexibility, architecture | Helper-by-protocol matrix (architecture.md 4.4). No block names a protocol |
| C | Judged by software we did not write | Protocols, verification | sigrok decoders on every protocol. A Linux kernel enumerating Chameleon as a USB device in simulation. OpenOCD and GDB debugging a RISC-V core through it (D-30) |
| D | Cycle-exact engines with an ALU, fractional dividers, timed waits, events, loads and stores | Architecture | isa.md. Capture and replay in firmware. Mailboxes between engines |
| E | Spec-isolated, dual-agent verification | Verification | The verification agent never reads the RTL. Disagreements and rulings in `docs/ai-log.md` |
| F | Measured test strength | Verification | Formal proofs, RTL-to-netlist equivalence, coverage, mutation score with every survivor explained (section 7.2) |
| G | Hardcaml from RTL to browser | Design approach | Hardcaml RTL with expect tests. The same source compiled with js_of_ocaml runs in the browser playground |
| H | A write-up that reads like a good engineering blog post | Write-up | Diagrams, schematics, waveforms and results tables, each number traced to its source (section 11) |
| I | Ready for silicon | All | Demo-board driver and a built-in self-test, so the chip can be checked the day it arrives |

### 4.1 Scope tiers (sprint 2)

**Must:**
- ISA v1.4 in RTL, model and assembler; `rtl-freeze-2` with green GDS, precheck and gate level, or the fallback to `rtl-freeze` (G6)
- Lanes in the golden model and in lockstep
- sigrok checks running in CI
- I2C reads and repeated START, UART framing errors, multi-byte SPI target
- The write-up rebuilt around the figure set in section 11

**Should:**
- H1: a Linux kernel enumerates Chameleon as a USB keyboard (QEMU, a usbredir bridge, RTL and gate level)
- H3: the Hardcaml chip in the browser (js_of_ocaml, Bonsai) on GitHub Pages
- The verification targets of section 7.2
- Blind challenge v2: 20 or more preregistered protocols (D-31)
- Capture and replay demo
- Demo-board MicroPython driver and built-in self-test

**Could:**
- H2: OpenOCD and GDB debug a Hazard3 RISC-V core through Chameleon's JTAG
- A PS/2 keyboard to USB bridge inside the chip
- 4-deep FIFOs, only if the harden stays clean (D-28)
- Chameleon programs a simulated AVR (simavr)
- A narrated video built from simulations

When the schedule slips, cut from the bottom of "Could" upward. Never cut "Must".

---

## 5. Architecture v0 (historical)

The day-0 draft, kept for the record. The built design is in [architecture.md](architecture.md), [isa.md](isa.md) and [host-interface.md](host-interface.md), which win wherever they differ from this section.

### 5.1 Block diagram

```mermaid
flowchart LR
  HOST[Demo board RP2350<br/>host SPI] --> HIF[Host interface<br/>SPI target + regs + debug]
  HIF --> IMEM[(Program SRAM)]
  HIF --> CFG[Config registers]
  HIF <--> FIFO[TX/RX FIFOs]
  subgraph ENG[4 engines]
    E0[Engine 0] --- E1[Engine 1] --- E2[Engine 2] --- E3[Engine 3]
  end
  IMEM --> ENG
  FIFO <--> ENG
  ENG <--> EV[Event flags]
  ENG <--> HLP[Helper pool<br/>CRC/LFSR, stuffer, codecs, DPLL]
  HLP <--> XBAR[Pin crossbar<br/>OE, open-drain, filters]
  ENG <--> XBAR
  XBAR <--> PINS[24 pins<br/>8 in, 8 out, 8 bidir]
  XBAR --> CAP[Capture unit] --> DMEM[(Data SRAM)]
  DMEM <--> HIF
```

### 5.2 Engines

Four identical engines (decision D-04 confirms the count after the area study). Each engine has:

| Element | v0 spec | Why |
|---|---|---|
| Program counter | Up to 10 bits, inside a per-engine window of program SRAM | Far more program space than PIO's 32 instructions |
| OSR / ISR | 32-bit output and input shift registers. Shift direction, auto-pull and auto-push thresholds configurable | Bit-serial data movement |
| X, Y | 16-bit general registers | Counters and scratch |
| ALU | ADD, SUB, AND, OR, XOR, shifts, compare on X, Y and small immediates | PIO cannot do arithmetic; protocols need lengths and checks |
| Call stack | 2 entries | Reusable subroutines (start bit, ACK) |
| Clock divider | 16.8 fixed-point fractional divider, giving a tick enable | Exact baud rates from 60 MHz (115200 is not an integer divisor) |
| Timeout counter | 16 bits, armed by WAIT | Bus recovery and protocol errors without deadlock |
| Timing contract | Every instruction takes exactly 1 tick plus its delay field, unless it waits | Cycle-exact, provable with formal (section 7) |
| Pin windows | OUT, SET, side-set and IN bases into the 24-pin virtual space | Same program runs on any pins |
| Debug | Halt, single-step, breakpoint, read PC and registers from the host | Toolchain and test visibility |

### 5.3 ISA v0 (draft)

32-bit instruction word. Proposed field layout:

| Bits | Field | Meaning |
|---|---|---|
| 31:27 | opcode | Up to 32 operations |
| 26:22 | delay | 0 to 31 extra ticks after the instruction |
| 21:18 | side-set | Up to 4 pins driven alongside any instruction (enable configured per engine) |
| 17:0 | operands | Opcode-specific |

Instruction classes:

| Class | Instructions | Notes |
|---|---|---|
| Pins | `SET`, `OUT`, `IN`, `DIR` | `OUT pins, n` shifts n bits from OSR to pins |
| Waits | `WAIT pin/edge`, `WAIT pattern mask,value`, `WAIT flag`, `WAIT fifo` | Optional timeout; timeout sets a flag that `JMP` can test |
| Flow | `JMP cond`, `CALL`, `RET`, `LOOP` | Conditions: always, X/Y zero, X/Y decrement, X != Y, pin, OSR empty, flag, timeout, ALU zero/carry |
| Data | `MOV`, `PUSH`, `PULL` | `MOV` with invert and bit-reverse; blocking and non-blocking FIFO ops |
| ALU | `ADD`, `SUB`, `AND`, `OR`, `XOR`, `SHL`, `SHR`, `CMP` | 16-bit on X and Y |
| Helpers | `CRC feed/reset/read`, `LANE cfg` | Feeds bits to a helper or reads its result |
| Events | `SIG`, `CLR`, `IRQ` | 8 shared event flags; `IRQ` raises the host interrupt |
| Time | `STAMP` | Reads the free-running cycle counter, for timestamps |
| Control | `NOP`, `HALT` | |

The exact encoding is fixed in `docs/isa.md` on day 1 (Dec 15) and reviewed by the owner before RTL starts.

Example, UART transmit (8N1, LSB first), draft syntax:

```asm
; uart_tx.cham: engine tick = 1 bit time (divider set by the host)
.program uart_tx
.side_set 1                       ; TX pin is side-set pin 0
.wrap_target
    pull   block        side 1    ; idle high until the host queues a byte
    set    x, 7         side 0    ; start bit
bitloop:
    out    pins, 1                ; data bit
    jmp    x--, bitloop
    nop                 side 1    ; stop bit
.wrap
```

Example, USB low-speed packet transmit using helpers, draft syntax:

```asm
.program usb_ls_tx
    lane   tx, stuff=6/0, nrzi=on, crc=usb16   ; configure the transmit lane once
    pull   block
    out    pins, 8                ; SYNC byte (CRC off)
    crc    reset
packet:
    pull   noblock
    jmp    !osre, send
    crc    emit                   ; append the CRC16, still bit-stuffed and NRZI-coded
    set    pins, se0  [2]         ; end of packet: two bit times of SE0
    set    pins, j
    jmp    done
send:
    out    pins, 8    crcfeed
    jmp    packet
done:
    irq    0
```

### 5.4 Pin plan v0

Follows Tiny Tapeout pinout conventions so the demo board's USB-UART and standard Pmods work without rewiring.

| Pin | v0 role | Note |
|---|---|---|
| `ui_in[0..2]` | Protocol inputs P_IN0..2 | |
| `ui_in[3]` | Protocol input P_IN3 | TT convention: UART RX from the demo board RP2 |
| `ui_in[4]` | Protocol input P_IN4 | |
| `ui_in[5]` | HOST_MOSI | Host interface |
| `ui_in[6]` | HOST_SCK | Host interface |
| `ui_in[7]` | HOST_CS_N | Host interface |
| `uo_out[0..3]` | Protocol outputs P_OUT0..3 | `uo_out[0]` alternative UART TX |
| `uo_out[4]` | Protocol output P_OUT4 | TT convention: UART TX to the demo board RP2 |
| `uo_out[5]` | Protocol output P_OUT5 | |
| `uo_out[6]` | HOST_IRQ | Host interrupt |
| `uo_out[7]` | HOST_MISO | Host interface |
| `uio[0..7]` | Protocol bidirectional P_IO0..7 | SPI, I2C and UART Pmods map onto `uio[0..3]` and `uio[4..7]` |

That leaves 19 protocol pins (5 in, 6 out, 8 bidirectional). Decision D-05 decides whether a "host release" bit can hand the 5 host pins back to the crossbar after loading.

The crossbar gives every pin: source select (any engine output, helper output, passthrough from another pin, or constant), output-enable source, open-drain emulation (drive low or release, for I2C and 1-Wire), inversion, a 2-flop synchronizer, and a configurable glitch filter.

### 5.5 Host interface v0

SPI target, mode 0, SCK up to about 10 MHz (oversampled by the 60 MHz clock). Frames: one command byte, a 16-bit address, then data.

| Command | Effect |
|---|---|
| `WRITE_REG` / `READ_REG` | Config and status registers |
| `WRITE_MEM` / `READ_MEM` | Program SRAM and data SRAM, with auto-increment |
| `FIFO_PUSH` / `FIFO_POP` | Stream data to and from engines |
| `STATUS` | Engine states, FIFO levels, flags, IRQ cause |
| `DEBUG` | Halt, step, run, set breakpoint, read PC and registers |

Memory map v0 (16-bit addresses):

| Range | Contents |
|---|---|
| `0x0000-0x0FFF` | Program SRAM (per-engine windows) |
| `0x1000-0x10FF` | Engine control blocks (0x40 each): control, PC, divider, pin bases, shift config, X, Y, status, breakpoint |
| `0x1100-0x11FF` | Crossbar, one entry per pin |
| `0x1200-0x12FF` | Helper configuration |
| `0x1300-0x13FF` | FIFO data ports |
| `0x1400-0x14FF` | Event flags, IRQ mask and status, cycle counter |
| `0x1500-0x15FF` | Capture configuration |
| `0x2000-0x3FFF` | Data SRAM window (capture buffer, packet buffers) |

After reset every engine is halted and SRAM contents are undefined. The host loads programs, configures, then starts engines. Because a deselected Tiny Tapeout design loses state, the host driver always reloads after selecting the design.

### 5.6 Helper pool

Shared units that any engine can claim through a lane configuration. Each is generic.

| Helper | Parameters | Protocols it serves |
|---|---|---|
| CRC / LFSR | Polynomial up to 32 bits, init value, reflect in and out, final XOR, bit-serial feed | USB CRC5 and CRC16, CAN CRC15, Ethernet CRC32, SMBus and 1-Wire CRC8, PRBS generation |
| Bit stuffer / destuffer | Run length N, stuffed value, which bit counts (ones, zeros or identical) | USB (6 ones), CAN (5 identical), HDLC (5 ones) |
| Line codec | NRZ, NRZI, Manchester (both conventions), differential pair drive | USB, 10BASE-T, IR, DALI, many RF links |
| Edge-tracking DPLL | Nominal bit period (fractional), resync window, mid-bit sample strobe | UART RX, USB RX, CAN resync, Manchester RX |
| Pattern matcher | Mask and value over 8 pins | Start conditions, SYNC detect, triggers |

Pool size v0: 2 of each, so two complex protocols can run at once. Final count after the area study.

### 5.7 Reverse-engineering features

**Capture.**
 sample a selected group of up to 8 pins into data SRAM every tick (configurable divider). Trigger on a pin pattern, an edge or an engine event. Configurable pre- and post-trigger depth. Optional change-only mode stores a value and a timestamp only when pins change, which multiplies effective depth on slow buses.
**Sniff.**
 an engine decodes a bus it only listens to, for example logging I2C transactions between two other devices.
**Passthrough with override (Could tier).**
 the crossbar forwards input pins to output pins with one cycle of latency, and an engine can substitute bits in flight. This turns the chip into a man-in-the-middle for SPI or UART.

### 5.8 Clock and timing

- Target 60 MHz (`CLOCK_PERIOD` 16.667 ns in `src/config.json`, `clock_hz: 60000000` in `info.yaml`). The demo board provides exactly this.
- Why 60 MHz: it divides into the important rates. 10BASE-T Manchester gets 3 cycles per half-bit, USB low-speed 40 cycles per bit, USB full-speed 5.
- Fallback: if timing does not close at 60 MHz by gate G2, drop to 50 MHz and accept losing 10BASE-T.
- Reset: `rst_n` passes through a 2-flop synchronizer. Every register has a defined reset value.

| Protocol | Rate | Cycles per bit at 60 MHz | Feasibility |
|---|---|---|---|
| UART | 9600 baud to 3 Mbaud | 6250 to 20 | Easy |
| SPI controller | Up to about 15 MHz SCK | 4 | Easy |
| SPI target | External SCK up to about 10 MHz | 6 | Easy with oversampling |
| I2C | 100 kHz, 400 kHz, 1 MHz | 600, 150, 60 | Easy; needs open-drain emulation and external pull-ups |
| CAN | 125 kbit/s to 1 Mbit/s | 480 to 60 | Easy with stuffer and DPLL |
| 1-Wire, WS2812, DShot, PS/2, IR NEC, DMX512 | Low rates | 75 or more | Easy |
| JTAG, SWD | Up to several MHz | 10 or more | Easy; SWD needs turnaround on a bidirectional pin |
| USB low-speed | 1.5 Mbit/s | 40 | Good; the stated stretch goal |
| USB full-speed | 12 Mbit/s | 5 | Works in simulation only, both ways, with 3 engines and both lanes. No board or real host has tried it ([experiment](../experiments/usb_full_speed/README.md)) |
| 10BASE-T | 10 Mbit/s | 6 (3 per half-bit) | Transmit, receive and link pulses work in firmware; receive takes 8.3 ns of edge jitter against 13.5 ns in the standard; needs external magnetics and a ±100 ppm oscillator |

### 5.9 Area budget (engine block measured 2026-12-14)

Yosys synthesis to IHP SG13CMOS5L cells, typical corner, `scripts/area.sh`; reports in `docs/area/`. Detail in `docs/architecture.md` section 8.

| Block | Cells | Notes |
|---|---|---|
| Engine block (4 time-sliced contexts, pipeline, config, debug, host ports) | 12,840 | Measured. 0.172 mm² |
| FIFOs, 8 x (2 x 32 bits) in flops | 2,504 | Measured. 0.045 mm² (D-20; 4 deep was 5,296 cells, 0.088 mm²) |
| 2 lanes | 5,000 | Estimate |
| Crossbar and pin logic | 4,311 | Measured against the fixed pin map. 0.055 mm² |
| Host interface (SPI target, register map, pin registers) | 365 | Measured as the chip core minus the engine block. 0.017 mm² |
| Capture unit | 1,000 | Estimate |
| **Logic total** | **about 26,000** | Against a guide of about 32,000. The engine block (15,344 cells, 0.217 mm²) is still 30% above its estimate |
| Program SRAM | `1P_1024x32` macro, 0.140 mm² | D-15 |
| Data SRAM | IHP macro | For capture and packet buffers |

The v0 estimate was 22,500 logic cells, with 10,000 for four independent engines. Each estimate above is replaced by a measured number when its block is built.

---

## 6. Software and toolchain

| Component | Language | Where | Purpose |
|---|---|---|---|
| ISA definition | Python | `tools/chameleon/isa.py` | Single table of opcodes and fields, used by the assembler and model |
| Assembler | Python, MicroPython-compatible subset | `tools/chameleon/asm.py` | `.cham` source to binary image. Runs on a PC and on the demo board itself |
| Golden model | Python | `tools/chameleon/model.py` | Cycle-accurate model of engines, FIFOs, helpers and pins. Written from the spec, independently of the RTL |
| Simulator CLI | Python | `tools/chameleon/sim.py` | Run a program against the model, dump VCD |
| Protocol library | `.cham` programs | `programs/` | One directory per protocol, each with a README and a test |
| Host driver | Python and MicroPython | `tools/chameleon/host.py`, `tools/micropython/` | Load, configure, stream data. Same API in cocotb tests and on the demo board |
| Examples | Markdown and code | `docs/examples/` | Worked walkthroughs, including "write a new protocol in 20 lines" |

The demo board runs the Tiny Tapeout MicroPython SDK (`DemoBoard` class: drive `ui_in`, read `uo_out`, set `uio` direction, set the project clock, reset, select a project). Our MicroPython driver sits on top of it and bit-bangs or PIO-drives the host SPI.

---

## 7. Verification plan

Layered so that each layer catches a different class of bug, and so that no layer checks code against itself.

| Layer | Tool | What it proves | Runs |
|---|---|---|---|
| L1 Unit expect tests | Hardcaml Cyclesim, `ppx_expect`, waveterm | Each block behaves as specified, with waveforms in the test output | Every commit |
| L2 Lockstep differential | cocotb + Verilator on generated Verilog, Python golden model | RTL and model agree on pins and architectural state every cycle, over constrained-random programs and pin stimulus | Every commit (short), nightly (long) |
| L3 Formal | SymbiYosys on generated Verilog; `hardcaml_verify` for equivalence | Properties hold for all inputs (list below) | Every commit |
| L4 Protocol oracle | sigrok-cli protocol decoders on simulation VCDs; cocotbext BFMs for UART, SPI and I2C | A third-party decoder reads our waveforms correctly; real bus partners talk to us | Every commit |
| L5 Gate-level simulation | cocotb + Icarus on the post-layout netlist | The physical netlist behaves like the RTL | Every GDS build |
| L6 Coverage | Functional coverage of opcode, condition and helper modes; Verilator line and toggle coverage | We exercised what we claim | Nightly, reported in the write-up |
| L7 Mutation testing | Script that injects bugs into generated Verilog | The tests are strong enough to notice bugs | Nightly from day 5, reported in the write-up |
| L8 Outside software (sprint 2) | Linux kernel in QEMU through a usbredir bridge; OpenOCD and GDB; sigrok | Real software that we did not write accepts Chameleon as a USB device, a JTAG probe and a bus partner | Every commit (sigrok), nightly (Linux, GDB) |
| L9 Netlist equivalence (sprint 2) | Yosys `eqy` on the RTL against the hardened netlist, SRAM as a black box | The layout netlist computes the same function as the RTL, for all inputs | Every GDS build |

Formal property list v0:

- Timing contract: an instruction with delay d and no wait retires exactly 1 + d ticks after issue.
- FIFOs never overflow or underflow, preserve order, and report levels correctly.
- The CRC helper equals a reference CRC function for every polynomial configuration (bounded).
- The bit stuffer followed by the destuffer is the identity, and the stuffer output never has a run longer than N.
- No register holds an unknown value after reset completes.
- The host SPI decoder never writes outside the addressed range.
- A halted engine never changes pins or state except through debug commands.
- Open-drain pins never drive high.

Added in sprint 2, all written by the verification agent from the spec:

- `LD` and `ST` take exactly two ticks and touch memory only in the engine's own fetch clock.
- No other engine and no host access ever delays a running engine's fetch.
- Each CRC preset equals a reference CRC.
- NRZI encode then decode is the identity.
- The crossbar routes each source to the selected pin with the documented latency.
- The host SPI frame decoder writes only the addressed register.

### 7.1 AI-assisted verification method (differentiator D6)

- The **RTL agent** works from `docs/architecture.md` and `docs/isa.md` and writes the Hardcaml code.
- The **verification agent** works from the same documents but is never given the RTL source. It writes the golden model, the cocotb tests and the formal properties.
- When they disagree, the spec is ambiguous or one side is wrong. The fix is a spec change the owner approves, recorded in `docs/ai-log.md`, followed by a fix on the wrong side.
- The write-up reports how many disagreements this found and of what kind. That is evidence about AI-assisted verification, which Jane Street named as an interest.

### 7.2 Sprint 2 targets (G8, Dec 29)

| Metric | At `rtl-freeze` | Target |
|---|---|---|
| Formal proof and cover tasks | 1 (FIFO) | 30 or more: lanes, crossbar, host SPI, engine properties from the spec, `LD`/`ST` |
| RTL against netlist | gate-level tests only | `eqy` equivalence passes on the final harden |
| Coverage | not measured | Verilator line and toggle coverage reported; functional coverage of every opcode, condition, `WAIT` source, stall source and lane mode |
| Mutation | 39 of 50, engine block | 300 or more mutants across the whole chip, lanes included, at least 95% caught, every survivor explained |
| Lockstep | engine block, lanes stubbed in the model | engine block with lanes and `LD`/`ST`; long seeded runs nightly |
| Chip tests | 23 RTL, 23 gate level | 60 or more, every one also at gate level, plus SDF-annotated runs at the slow corner |
| Protocols | 6 added after the first freeze | 20 or more preregistered (D-31), each with an outside decoder and a check that must fail |

---

## 8. Repository layout (target)

The Tiny Tapeout flow requires `info.yaml`, `src/`, `test/` and `docs/info.md` at the top level. Everything else is ours.

```
.
├── README.md                 Project front page (becomes the write-up summary)
├── LICENSE                   Apache-2.0
├── info.yaml                 Tiny Tapeout project metadata (8x4, 60 MHz, pinout)
├── .gitattributes            Forces LF line endings (Windows checkout, Linux tools)
├── docs/
│   ├── PLAN.md               This file
│   ├── info.md               Tiny Tapeout datasheet page
│   ├── architecture.md       Architecture reference
│   ├── isa.md                Instruction set reference and encoding
│   ├── host-interface.md     SPI protocol, memory map, registers
│   ├── verification.md       Verification method and results
│   ├── writeup.md            The submission write-up
│   ├── ai-log.md             AI usage log, spec disputes, decisions
│   ├── explainers/           Plain-language notes for the owner
│   └── img/                  Diagrams, waveforms, GDS renders
├── hw/                       Hardcaml source (dune project)
│   ├── dune-project
│   ├── src/                  engine.ml, alu.ml, crossbar.ml, crc.ml, stuffer.ml,
│   │                         codec.ml, dpll.ml, fifo.ml, host_spi.ml, capture.ml, top.ml
│   ├── bin/generate.ml       Emits Verilog into ../src/
│   └── test/                 Expect tests
├── src/                      Input to the Tiny Tapeout flow
│   ├── chameleon.v           GENERATED from hw/. Never edit by hand
│   ├── sram_wrappers.v       Hand-written wrappers around IHP SRAM macros
│   └── config.json           LibreLane configuration
├── tools/
│   ├── chameleon/            Python package: isa, asm, model, sim, host
│   └── micropython/          Demo board driver
├── programs/                 Protocol library, one folder per protocol
├── test/                     cocotb: Makefile, tb.v, test_*.py, oracle/ (sigrok scripts)
├── formal/                   SymbiYosys .sby files and property wrappers
├── scripts/                  setup_wsl.sh, env.sh, gen.sh, check.sh, harden.sh, mutate.py
└── .github/workflows/        gds.yaml, test.yaml, hw.yaml, formal.yaml, docs.yaml
```

Generated Verilog is committed, because the Tiny Tapeout GitHub action does not run OCaml. CI regenerates it and fails if the committed copy is stale.

---

## 9. Schedule and gates

### 9.1 Sprint 1: Dec 14 to 20 (done)

| Gate | Planned | Result |
|---|---|---|
| G1 Hardcaml to GDS and precheck | Dec 15 | Met Dec 14 (tag `gate-g1`) |
| G2 8x4 harden at 60 MHz | Dec 17 | Met Dec 19, after the routing fixes of D-26 |
| G3 UART, SPI, I2C verified in both roles | Dec 18 | Met Dec 19, including gate level |
| G4 USB low-speed in simulation | Dec 19 | Met Dec 20 in both directions (receive in firmware after the freeze) |
| RTL freeze | Dec 19 | Dec 20, tag `rtl-freeze`. Then CAN, WS2812, JTAG, SWD, PS/2 and USB receive in firmware |

### 9.2 Sprint 2: Dec 21 to 31 (D-29)

```mermaid
gantt
  dateFormat YYYY-MM-DD
  title Chameleon sprint 2
  section Hardware window
  Spikes, sealed protocol list, CI fixes   :s1, 2026-12-21, 1d
  Gate G5 spikes answered                  :milestone, 2026-12-21, 0d
  v1.4 RTL, model, assembler, CI harden    :s2, 2026-12-22, 2d
  Gate G6 rtl-freeze-2 or fallback         :milestone, 2026-12-24, 0d
  section Demos and evidence
  H1 Linux enumerates Chameleon            :d1, 2026-12-24, 3d
  Gate G7 H1 on RTL, lanes in lockstep     :milestone, 2026-12-27, 0d
  Formal, coverage, mutation, eqy          :d2, 2026-12-24, 5d
  Preregistered protocols                  :d3, 2026-12-25, 5d
  H3 playground on Pages                   :d4, 2026-12-26, 4d
  Gate G8 numbers and playground           :milestone, 2026-12-29, 0d
  section Write-up
  Figures and write-up                     :w1, 2026-12-27, 4d
  Owner review                             :w2, 2026-12-30, 1d
  Gate G9 done                             :milestone, 2026-12-31, 0d
```

| Date | Work | Gate |
|---|---|---|
| Dec 20 | Owner approved ISA v1.4 (D-28). Specs updated: isa.md, architecture.md, host-interface.md | |
| Dec 21 | sigrok in CI. One-day spikes (G5). Seal the protocol list (D-31). RTL agent starts v1.4. Verification agent starts the v1.4 model, assembler and lanes in the model | G5 |
| Dec 22 to 23 | v1.4 RTL with expect tests. Model and lockstep agree. CI harden of v1.4 | |
| Dec 24 | Tag `rtl-freeze-2`, or fall back to `rtl-freeze` | G6 |
| Dec 25 to 27 | H1: USB device firmware, the usbredir bridge, Linux enumerates Chameleon. Open the protocol list. Formal push | G7 (Dec 27) |
| Dec 28 to 29 | H3 playground on Pages (owner turns Pages on). Coverage, `eqy`, mutation at scale. Protocols. Capture and replay. Demo-board driver and self-test | G8 (Dec 29) |
| Dec 30 | Write-up and figures complete. Owner review | |
| Dec 31 | Owner's fixes. Final CI on the last commit. Done | G9 |
| Jan 1 to 16 | Slack only: weekly precheck, more preregistered protocols, submit when the form is posted | |

### 9.3 Workstreams

Sprint 2 runs several Claude Code sessions in parallel, one per workstream, each in its own git worktree. Merges into `main` go through `scripts/check.sh`.

| Stream | Session | Reads RTL | Owns |
|---|---|---|---|
| RTL | RTL agent | yes | `hw/`, `src/`, hardens |
| Verification | Verification agent | never (D6) | `tools/chameleon` model and assembler, lockstep, formal properties, mutation |
| H1 USB demo | Codex (`codex-gl-usb`) | ports and docs only | `demos/usb/`, its Verilator harness and firmware |
| H2 debug demo and playground | Second Claude session (`h2-gdb`) | ports and docs only | `demos/jtag-gdb/`, `playground/`, the Pages workflow |
| Protocols | Protocol agent | no | `programs/`, protocol chip tests, the preregistration |
| Figures, netlist checks, bring-up | Codex (`codex-s2`, merged) | reads netlists | `scripts/figures/`, `eqy/`, `bringup/`, `docs/images/`, `docs/netlist-checks.md` |
| Write-up | Docs agent, from Dec 27 | yes | `docs/writeup.md` |
| Integration | Planner session | yes | merges into `main`, `docs/PLAN.md`, tags with owner approval |

Limits: one udocker harden at a time on the owner's machine, so hardens go to the CI `gds` workflow where possible. WSL sees about 7 GB of RAM.

### 9.4 How the sprint runs

- **Daily gate.** Each gate is checked on its date. A missed gate takes its fallback the same day, so the next day starts from a known state.
- **Background hardening.** Each harden takes about 2 hours in CI. Agents keep working while it runs.
- **Owner asks are scheduled.** Two planned asks: turn on GitHub Pages by Dec 28, review the write-up on Dec 30. Other decisions come one at a time with a recommendation. If the owner is away, agents take the default and mark it provisional (rule 8).
- **Usage limits.** If a Claude usage limit is hit, work resumes in the next window. Dec 31 still has a few hours of margin; Jan 1 to 16 is the real buffer.

### 9.5 Gates summary

| Gate | Date | Pass condition | If it fails |
|---|---|---|---|
| G5 | Dec 21 | Each spike has an answer: a USB device reply within 7.5 bit times on the model; QEMU with usbredir runs without sudo; the Hardcaml design compiles with js_of_ocaml; Hazard3 and OpenOCD build | Drop the demo whose spike fails, the same day |
| G6 | Dec 24 | v1.4 lockstep clean, chip tests pass, CI `gds` green (timing, precheck, gate level). Tag `rtl-freeze-2` | Revert `hw/` and `src/` to `rtl-freeze` and run the demos on v1.3 |
| G7 | Dec 27 | Linux enumerates Chameleon on the RTL. Lanes in lockstep | Ship H1 against a host model written from the USB spec, and say so |
| G8 | Dec 29 | Section 7.2 targets met. Playground live. 20 or more preregistered protocols pass | Report what was reached; cut "Could" items |
| G9 | Dec 31 | Write-up reviewed, CI green on the final commit, checklist (section 17) done except the form | Use Jan 1 to 16 |
| Ship | When the form is posted, by Jan 16 | Submitted | Jan 17 and 18 are emergency buffer |

---

## 10. Environment setup

Everything below is free software. No physical hardware is needed: all validation is in simulation and gate-level simulation.

### 10.1 Layout on the owner's machine

- Repo: `C:\Users\<you>\Projects\Jane Street ASIC Comp` on Windows. The GitHub repo is `vignesh-nagarajan-vn/Chameleon-ASIC`; only the local directory name differs.
- Inside WSL it is `/mnt/c/Users/<you>/Projects/Jane Street ASIC Comp`.
- The directory name contains spaces, which break Make, many shell scripts and some EDA tools. So inside WSL, always work through a symlink with no spaces, created once:

  ```bash
  ln -s "/mnt/c/Users/<you>/Projects/Jane Street ASIC Comp" ~/chameleon
  ```

  Every script, Makefile and command in this plan runs from `~/chameleon`. Scripts must still quote paths they build, and must not resolve the symlink (avoid `realpath` and `pwd -P`), because that brings the spaces back.
- Claude Code (desktop app) edits files directly on the Windows side and runs Linux tools with `wsl.exe -d Ubuntu bash -lc "<command>"`. The distro is named `Ubuntu` and runs Ubuntu 26.04 LTS (checked 2026-12-04).
- Tools and the Python virtual environment live inside WSL under `~/asic/`.

Line endings must be LF everywhere, or shell scripts break inside WSL:

```bash
git config core.autocrlf false
```

`.gitattributes`:

```
* text=auto eol=lf
*.png binary
*.gds binary
```

### 10.2 One-time Windows steps (owner)

1. WSL2 with the `Ubuntu` distro (installed: Ubuntu 26.04 LTS, 16 CPUs, about 7 GB RAM visible to WSL). If tool packages are missing for 26.04, fall back to the OSS CAD Suite binaries, which do not depend on the distro version.
2. Docker Desktop with WSL integration turned on for `Ubuntu` (Settings, Resources, WSL integration). Check with `docker run --rm hello-world` inside WSL.
3. GitHub CLI signed in (`gh auth status`).

### 10.3 WSL packages

```bash
sudo apt update
sudo apt install -y build-essential git make curl unzip pkg-config \
  python3 python3-venv python3-pip \
  opam libgmp-dev libffi-dev zlib1g-dev \
  sigrok-cli gtkwave librsvg2-bin pngquant
```

### 10.4 OSS CAD Suite (Yosys, SymbiYosys, Icarus, Verilator, solvers)

Download the latest Linux x64 release from <https://github.com/YosysHQ/oss-cad-suite-build/releases> and unpack it:

```bash
mkdir -p ~/asic/tools && cd ~/asic/tools
curl -L -o oss-cad-suite.tgz "<URL of the latest linux-x64 .tgz>"
tar -xzf oss-cad-suite.tgz && rm oss-cad-suite.tgz
```

Add its `bin` to `PATH` in `~/asic/env.sh` (below). Activate the Python virtual environment after it, so our Python stays in front of the one the suite bundles.

### 10.5 Python environment

```bash
python3 -m venv ~/asic/venv
source ~/asic/venv/bin/activate
pip install --upgrade pip
pip install cocotb pytest hypothesis pyyaml numpy \
  cocotbext-uart cocotbext-spi cocotbext-i2c
```

Pin exact versions in `test/requirements.txt` once they work. If a cocotbext package is unavailable, write a small bus model in the test suite instead.

### 10.6 OCaml and Hardcaml

```bash
opam init -y --bare --disable-sandboxing
opam switch create chameleon 5.3.0      # use the newest version the Hardcaml release accepts
eval $(opam env --switch=chameleon)
opam install -y dune core ppx_jane ppx_expect \
  hardcaml hardcaml_waveterm ppx_hardcaml hardcaml_verify hardcaml_circuits \
  ocaml-lsp-server ocamlformat
```

If the solver rejects the compiler version, step down one minor version and retry. Any optional package that fails to install is dropped and noted in the decision log.

### 10.7 Tiny Tapeout tools and LibreLane (local hardening)

From the repo root inside WSL:

```bash
git clone https://github.com/TinyTapeout/tt-support-tools tt   # tt/ is git-ignored
pip install -r tt/requirements.txt
export PDK_ROOT=~/asic/pdk
export PDK=ihp-sg13cmos5l
export LIBRELANE_TAG=3.1.0.dev4   # or the librelane-version default in tt-gds-action's action.yml
pip install librelane==$LIBRELANE_TAG
```

Hardening commands (Docker must be running):

```bash
./tt/tt_tool.py --pdk $PDK --create-user-config   # rerun after any info.yaml change
./tt/tt_tool.py --pdk $PDK --harden
./tt/tt_tool.py --pdk $PDK --print-warnings
```

Gate-level test on IHP (uses the unpowered `nl` netlist):

```bash
cd test
TOP_MODULE=$(cd .. && ./tt/tt_tool.py --pdk $PDK --print-top-module)
cp ../runs/wokwi/final/nl/$TOP_MODULE.nl.v gate_level_netlist.v
make -B GATES=yes
```

Viewing: `--open-in-klayout`, `--open-in-openroad`, and `--create-png` for a GDS render. If a GUI cannot reach the display, run `xhost +local:docker`.

### 10.8 `~/asic/env.sh`

```bash
export PATH="$HOME/asic/tools/oss-cad-suite/bin:$PATH"
source "$HOME/asic/venv/bin/activate"
eval $(opam env --switch=chameleon)
export PDK_ROOT="$HOME/asic/pdk"
export PDK=ihp-sg13cmos5l
export LIBRELANE_TAG=3.1.0.dev4
```

Every script in `scripts/` sources this first.

### 10.9 Smoke test

```bash
source ~/asic/env.sh
yosys -V && sby --help >/dev/null && iverilog -V | head -1 && verilator --version
sigrok-cli --version | head -1
dune --version && ocamlfind list 2>/dev/null | grep -E '^hardcaml '
python -c "import cocotb; print(cocotb.__version__)"
docker run --rm hello-world | head -2
```

### 10.10 GitHub configuration

- Actions enabled. The template's `gds.yaml` uses `TinyTapeout/tt-gds-action@ttihp27a` with `pdk: ihp-sg13cmos5l`. Keep that tag unless Tiny Tapeout announces a newer one.
- **The repo is public since 2026-12-20**, so Actions minutes are free and GitHub Pages is available. The owner turns Pages on (Settings, Pages, Source: GitHub Actions) by Dec 28; then the `viewer` job is re-enabled and the playground deploys there.
- **History, while the repo was private:** GitHub Free gives private repos 2,000 Actions minutes per month, and GitHub Pages (used by the template's `viewer` job) is not available. So:
  - Disable the `viewer` job until the repo goes public.
  - Run hardening locally for day-to-day work; run the GDS action only at gates and before merges that touch RTL.
  - Keep `test.yaml`, `hw.yaml` and `formal.yaml` fast (minutes, not hours).
- When the repo goes public at submission, re-enable `viewer` and set Pages to deploy from GitHub Actions.
- Custom GDS flow is only needed if hardening exceeds the 6-hour Actions limit. Then harden locally and use the custom GDS action at the `ttihp27a` release.

### 10.11 Daily commands (target, created on day 1)

| Command | Does |
|---|---|
| `scripts/gen.sh` | Builds the Hardcaml project and regenerates `src/chameleon.v` |
| `scripts/check.sh` | Generation, OCaml expect tests, cocotb tests, sigrok oracle, formal. Must pass before every commit |
| `scripts/harden.sh` | Local LibreLane harden plus precheck, prints area and timing summary |
| `scripts/gl.sh` | Gate-level simulation of the last hardened netlist |
| `scripts/mutate.py` | Mutation testing run and report |

---

## 11. The write-up (outline)

`docs/writeup.md`, mirrored into `README.md` at submission and published on GitHub Pages with the playground. Jane Street weighs the write-up heavily, so it gets the same care as the RTL: written for an engineer who has never seen the project, readable in 20 minutes, with every claim one click from its evidence.

**Rules for the write-up**

- Every number cites the run, report or test it comes from. A number with no source is removed, not rounded.
- Every figure is generated by a script in the repo from real runs (`scripts/figures/`), except the hand-drawn block diagrams and schematics, which are SVG sources in `docs/images/`. Regenerating the figures is one command.
- Each section opens with one plain sentence that says what it shows. Short sentences, no marketing words, no em dashes (house style).
- Limits are stated where they apply, not hidden at the end.

**Sections**

| # | Section | Contents | Figures |
|---|---|---|---|
| 1 | Summary | What Chameleon is, the headline results, where each deliverable is | F1 |
| 2 | Why this architecture | PIO and PRU, where they stop, what we changed | Comparison table |
| 3 | Architecture walkthrough | Engines, pipeline, lanes, crossbar, host interface, memory | F2, F3, F4, F5, F6 |
| 4 | ISA and worked programs | The ISA in one page, UART transmit, a USB packet, a capture loop with `ST` | Annotated listings |
| 5 | Protocol-neutral building blocks | Helper-by-protocol matrix | Matrix figure |
| 6 | Protocols demonstrated | Every protocol, role, rate and the outside judge that checked it | F8 |
| 7 | Judged by software we did not write | Linux enumerates Chameleon; GDB debugs a RISC-V core through it; sigrok on every bus | F9, F14 |
| 8 | The blind protocol challenge | Two freeze tags, the sealed list and how it was opened, results per protocol | F12 |
| 9 | Reverse-engineering features | Sniffing, man-in-the-middle, capture and replay | F13 |
| 10 | Verification | The two-agent method, the layers, every number, what is not proved | F10, F11 |
| 11 | Physical design | Floorplan, area, timing per corner, SRAM integration, what made it route | F7, F11 |
| 12 | Try it | Browser playground, the toolchain in 5 commands, the demo board on day one | Playground screenshot |
| 13 | How it was built | The owner's decisions and what was delegated to AI, the session log, what worked and what did not | Timeline |
| 14 | Limitations and future work | | |

**Figure set**

| ID | Figure | Kind | Source |
|---|---|---|---|
| F1 | Chip block diagram, v1.4 | Diagram | `docs/images/chameleon-block.svg` (update for `LD`/`ST`) |
| F2 | Engine pipeline: 4 slots, fetch, decode, execute, the `LD`/`ST` access clock | Timing diagram | WaveDrom source, rendered to SVG |
| F3 | Engine datapath: context ring, decoder, ALU, shifters, FIFOs | Schematic | SVG |
| F4 | Lane datapath: TX chain and RX chain with the CRC presets | Schematic | SVG |
| F5 | Crossbar pin cell: source mux, inversion, open drain, output enable, synchronizer, filter | Schematic | SVG |
| F6 | Host SPI frame | Timing diagram | WaveDrom |
| F7 | Layout render with the floorplan annotated (SRAM, logic regions, power stripes) | Render | `scripts/render_gds.py` on the final GDS |
| F8 | Decoded waveforms: UART, SPI, I2C, USB, CAN, JTAG, SWD and more | Waveform with sigrok annotations | Generated from simulation VCDs |
| F9 | USB enumeration: Linux, bridge, chip, with the `dmesg` lines | Sequence diagram and log excerpt | Generated from the H1 run |
| F10 | Verification flow: spec, two agents, model and RTL, lockstep, formal, outside judges | Diagram | SVG |
| F11 | Results charts: mutation score, coverage, timing slack per corner, area by block | Charts | Generated from reports |
| F12 | Blind challenge timeline: freeze tags against protocol commits | Timeline | Generated from git history |
| F13 | Capture and replay: an unknown device recorded and imitated | Waveform | Generated from simulation |
| F14 | GDB session through Chameleon (if H2 ships) | Transcript and diagram | Generated from the H2 run |

The owner reviews the full draft on Dec 30.

---

## 12. Risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| The v1.4 harden fails timing or routing | Medium | High | CI harden by Dec 23; gate G6 falls back to `rtl-freeze` on Dec 24 |
| A USB device cannot answer within the turnaround time | Medium | High | Spike on the model first (G5); fall back to a host model written from the USB spec (G7) |
| Tools need sudo (QEMU, OpenOCD, a RISC-V toolchain) | Medium | Medium | micromamba and conda-forge packages; one `apt` line for the owner as the last resort |
| Simulation too slow for Linux timeouts | Low to medium | Medium | Verilator; the usbredir host controller in QEMU does not run in real time |
| Parallel sessions collide | Medium | Medium | One worktree and one owner per directory (section 9.3); `scripts/check.sh` before every merge |
| Freeze evidence is weaker after reopening the RTL | Certain | Low | Two tags; every v1.3 program runs unchanged; the sealed list is opened only after `rtl-freeze-2` |
| Owner review latency | Medium | Medium | Two scheduled asks only (Pages Dec 28, write-up Dec 30) |
| Claude usage limits during the sprint | Medium | Medium | Work resumes in the next window; Jan 1 to 16 is buffer |
| Flow or action version changes before the deadline | Low | Medium | Weekly precheck in January |
| Windows line endings break scripts | Medium | Low | `.gitattributes` and `core.autocrlf false` |
| Spaces in the local directory name break tools | Medium | Medium | Work through the `~/chameleon` symlink in WSL |
| No physical hardware for validation | Certain | Medium | Gate-level and SDF simulation, outside software as judges, a day-one self-test; state the limit honestly |
| Judging is subjective | Certain | High | Evidence for each goal (section 4), a strong write-up |

---

## 13. Agent operating rules

For any Claude Code session working in this repo.

| # | Rule | Detail |
|---|---|---|
| 1 | Start here | Read [Status](#16-status) and the [Decision log](#14-decision-log) before doing anything. Then read the section for your task. |
| 2 | Spec first | Architecture or ISA changes go into `docs/architecture.md` or `docs/isa.md` before code. Spec changes that alter behavior need owner approval. |
| 3 | Generated code is generated | Never hand-edit `src/chameleon.v`. Change `hw/` and run `scripts/gen.sh`. |
| 4 | Keep verification independent | An agent acting as the verification agent does not read `hw/src/` or `src/chameleon.v`. It works from the docs only. |
| 5 | Test with every change | No behavior change without a test that would fail without it. Run `scripts/check.sh` before every commit. |
| 6 | Keep a green build | Never leave `main` with a failing precheck after gate G1. If a change breaks hardening, fix or revert it before anything else. |
| 7 | Commits | Small, focused, imperative subject lines. Authored as the owner. **No `Co-Authored-By` or other AI attribution trailers** (owner preference). AI usage is recorded in `docs/ai-log.md` instead. |
| 8 | Ask the owner only for decisions | Present one question with a recommendation and its tradeoff. Record the answer in the decision log. If the owner is unavailable and work would stall, proceed on the recommended default and mark it "provisional". |
| 9 | Measure, do not guess | Area and timing claims come from synthesis or hardening reports, with the run noted. |
| 10 | Report honestly | Failing tests, skipped checks and unproven claims are written down, in the status section and in the write-up. |
| 11 | Explain for the owner | Each new subsystem gets a short plain-language note in `docs/explainers/`. |
| 12 | Update status | At the end of each work session, update [Status](#16-status): what changed, what is next, what is blocked. |
| 13 | Windows specifics | Edit files on the Windows side. Run Linux tools through `wsl.exe -d Ubuntu bash -lc "source ~/asic/env.sh && cd ~/chameleon && <command>"`, where `~/chameleon` is the space-free symlink to `Projects\Jane Street ASIC Comp` (section 10.1). Run long jobs (hardening) in the background. |
| 14 | Other entries are inspiration, not a source (D-36) | Study public entries for ideas, then build Chameleon's own version with a twist that serves the thesis. No verbatim copying of their text or figures. Code reuse only for generic tooling, with its Apache-2.0 notice kept and credit in `docs/ai-log.md`. Do not name other entries in public files except in such a credit |
| 15 | One stream per session | In sprint 2 each session owns the directories of its stream (section 9.3) and works in its own worktree. The verification agent's rule 4 still holds |

---

## 14. Decision log

| ID | Decision | Status | Date | Notes |
|---|---|---|---|---|
| D-01 | Project name **Chameleon**, top module `tt_um_vignesh_nagarajan_vn_chameleon` | Decided | 2026-12-04 | Owner choice |
| D-02 | HDL: **Hardcaml**, emitting Verilog | Decided, gated | 2026-12-04 | Fallback to Verilog if gate G1 fails on Dec 15 |
| D-03 | Clock target **60 MHz** | Decided | 2026-12-04 | 50 MHz fallback at gate G2 |
| D-04 | Engine count: **4** | Decided | 2026-12-14 | Settled by D-15 (four time-sliced contexts) and the area study |
| D-05 | Host pins permanently reserved | Decided (default) | 2026-12-19 | Built that way; 19 protocol pins |
| D-06 | Program memory: one `1P_1024x32` SRAM macro | Decided | 2026-12-14 | Settled by D-15. From v1.4 it is also the data memory (D-28) |
| D-07 | Repo **private until submission**; changed: **public from 2026-12-20** | Decided, changed | 2026-12-20 | Owner made the repo public on 2026-12-20, after the RTL freeze, so GitHub Actions runs while the account's billing is blocked |
| D-08 | Standalone boot from SPI flash | Decided (default no) | 2026-12-20 | Not built. The host loads every program |
| D-09 | Stretch protocol order | Superseded | 2026-12-04 | CAN, JTAG, SWD, WS2812 and PS/2 were built after the first freeze. Later protocols follow the preregistration of D-31 |
| D-10 | Working copy in `Projects\Jane Street ASIC Comp`, tools in WSL2 | Decided | 2026-12-04 | Owner kept the local name with spaces; WSL works through the `~/chameleon` symlink (section 10.1) |
| D-11 | Commits without AI co-author trailers; AI use disclosed in the write-up | Decided | 2026-12-04 | Owner preference |
| D-12 | Golden model, assembler and host driver in Python | Decided | 2026-12-04 | Independent from the Hardcaml RTL; assembler also runs in MicroPython on the demo board |
| D-13 | ISA v1 encoding | Decided | 2026-12-14 | Owner accepted `docs/isa.md` v1 as the baseline. Changes follow the spec-first rule |
| D-14 | Compressed schedule: sprint Dec 15 to 20, fully done by Dec 24, submit by Jan 16 | Decided, changed by D-29 | 2026-12-04 | Owner commits full Claude usage to the sprint. Sprint 1 ended on Dec 20 (section 9.1) |
| D-15 | Engine execution model: 4 engine contexts time-sliced on one pipeline, one issue slot per engine every 4 clocks (15 M instructions/s each) | Decided | 2026-12-14 | Measured: one `1P_1024x32` macro is 0.140 mm², four `1P_256x32` are 0.198 mm² (`docs/architecture.md` section 2). Trade: area and a shared program pool against 4x per-engine instruction rate. Bit-rate work moves to lanes either way. Owner chose time-slicing |
| D-16 | Helpers grouped into 2 identical lanes (CRC, stuffer, codec, DPLL, sync each) instead of a free pool | Decided | 2026-12-14 | Simpler routing and verification; still protocol neutral (`docs/architecture.md` section 4) |
| D-17 | Toolchain installed in user space (micromamba, opam binary, OSS CAD Suite), no sudo | Decided | 2026-12-14 | Owner chose not to run `apt` or set up Docker before going away. `scripts/setup_wsl.sh` |
| D-18 | GDS action runs on manual dispatch and on `gate-*`, `harden-*`, `rtl-freeze` tags only; `viewer` job disabled | Decided | 2026-12-14 | Private repo Actions budget (section 10.10). Owner approved pushing and using Actions for G1 |
| D-19 | ISA v1.1 rulings R1 to R13 on gaps both agents found (faults have no effect; `DIV` below 1.0 acts as 1.0; sampling on every tick; and others) | Decided | 2026-12-14 | `docs/isa.md` section 8. Resolves V-01 to V-14 and the RTL agent's gap list |
| D-20 | TX and RX FIFOs are 2 entries deep, not 4 | Decided | 2026-12-14 | Engine block measured 50% over estimate. Chosen over SRAM FIFOs (more design work, shares the memory port) and fewer engines (costs flexibility). The host refills more often; `FIFO_LINK` bridges keep working. Deeper FIFOs return if area is left at the end |
| D-21 | ISA v1.2 rulings R14 to R19 on engine commands (V-15 to V-20): start keeps pins and output enables; pending commands by fixed priority start, stop, resume; and four others | Decided | 2026-12-14 | `docs/isa.md` section 8. V-16 was a real disagreement, ruled for the RTL. V-18 changes both sides |
| D-22 | R20 and R21: resume of a running engine costs one tick; resume after a fault keeps the stall state | Decided | 2026-12-19 | Owner away and asked not to be asked for an hour. Defaults keep what both sides already built. Owner delegated the decision on 2026-12-19; confirmed as built |
| D-23 | Host interface v0.1 (`docs/host-interface.md`): two commands (READ, WRITE), 32-bit word addressing, memory-mapped engine control and FIFO ports, SCK at most 5 MHz | Decided | 2026-12-19 | Owner away. 5 MHz instead of PLAN's 10 MHz because MISO lags a falling SCK by about 4 clocks of synchronizer and output register. Owner delegated the decision on 2026-12-19; confirmed as built |
| D-24 | SRAM macro power through the `Project.ExtendPowerStripes` LibreLane step, `pdn_cfg.tcl` without the macro grid, and PDN stripes matched to the macro's columns, from TinyTapeout/ttihp-cmos5l-sram-example (Apache-2.0) | Decided | 2026-12-16 | Owner approved fetching and running the example's flow code. Its `odb_stripes.py` was read first: it only edits the layout database. Its `pdn_cfg.tcl` differs from LibreLane 3.1.0rc1's only by the removed macro grid |
| D-25 | Crossbar details (`docs/architecture.md` 5.1, `docs/host-interface.md` 3.4): register layout, reset map equal to the earlier fixed pin map, `oe_src` picks an engine pin's output enable, passthrough after the synchronizer (3 clocks, not the 1 of section 5.7) | Decided | 2026-12-19 | Fills gaps the accepted architecture left to the RTL. Owner delegated the decision on 2026-12-19; confirmed as built |
| D-26 | Engine contexts and config as a rotating ring instead of muxed registers; asynchronous reset on the flops' reset pin; area-driven synthesis (`SYNTH_STRATEGY`) instead of the PDK default `DELAY 4`; R22: start clears `IRQ_CODE` (V-24) | Decided | 2026-12-19 | Owner delegated open decisions on 2026-12-19. Fixes the Metal3 congestion that blocked gate G2 without giving up engines or clock speed. `docs/architecture.md` section 2 |
| D-27 | Lanes in the chip: host lane config at `0x1200 + 0x80 l`, write-only; crossbar `XL` register at `0x1114` picks each lane input from the input pins, reset to no pin; lane flops on the asynchronous reset of D-26 | Decided, accepted 2026-12-24 | 2026-12-20 | Owner asked for a one-hour finish sprint. Write-only config saves a read mux; a separate lane input select keeps the engine input selects unchanged |
| D-28 | **Hardware window, ISA v1.4.** Reopen the RTL until Dec 24. Items: `LD` and `ST` on the program memory, two ticks each, in the engine's own fetch clock (isa.md 4.7). A second CRC preset per lane, picked by `crc reset` bit 2 (isa.md 4.5). 4-deep FIFOs only if area and routing allow (spec first if attempted). Refreeze as tag `rtl-freeze-2` (gate G6). Fallback: revert to tag `rtl-freeze`, which stays | Decided | 2026-12-20 | Owner approved the ISA change. Every v1.3 program runs unchanged. `LD`/`ST` give on-chip tables and descriptors, so a USB device can enumerate without the host in the loop. They also give capture and replay in firmware, jump tables and mailboxes between engines. They replace the cut capture unit and the never-built `FIFO_LINK`. A second SRAM macro was rejected: new floorplan and power stripes, too much risk for the time |
| D-29 | **Sprint 2 schedule:** Dec 21 to 31, fully done by Dec 31; submit when the form is posted, by Jan 16 | Decided | 2026-12-20 | Owner's date. Replaces the dates of D-14. Several sessions in parallel, one per workstream (section 9.3) |
| D-30 | **Headline demos.** H1: a Linux kernel in QEMU enumerates Chameleon as a USB keyboard, through a usbredir bridge to the simulated chip (RTL and gate level). H3: the Hardcaml design, compiled with js_of_ocaml, runs in a Bonsai page on GitHub Pages. H2: OpenOCD and GDB debug a Hazard3 RISC-V core through Chameleon's JTAG (cut first) | Decided | 2026-12-20 | Owner approved the plan. Theme: judged by software we did not write. Each demo needs its G5 spike to pass. The owner has no hardware, so all of it runs in simulation |
| D-31 | **Blind challenge v2:** commit the SHA-256 of a sealed protocol list on Dec 21, open it only after `rtl-freeze-2`. Every protocol gets a program, a chip test, an outside decoder and a check that must fail. Method and list format in `docs/prereg.md` | Decided (method) | 2026-12-20 | Owner approved the plan. Makes "not designed for" checkable from git history. Details of the list are the protocol agent's first task |
| D-32 | **G6 spec rulings:** accept RTL-01 to RTL-03 as proposed; the spec follows the RTL on V-32 (`RX_IDLE` resets to 0), V-35 (DPLL edge window in whole clocks) and V-37 (first sample ceil(floor(`LDIV`) / 2) clocks after an edge) | Decided | 2026-12-21 | Owner. Spec text in architecture.md 3.1, 3.4 and 4.5 and isa.md 4.7. No RTL change |
| D-33 | **Late sprint 2 priorities** after a review of public entries: 10BASE-T in firmware on the lanes; coverage-driven chip tests; a config-only harden to clear the slew and capacitance warnings, adopted only if clean; a separate verification session (never reads the RTL) for crossbar and host-SPI proofs; Pages from GitHub Actions; no FPGA board | Decided | 2026-12-21 | Owner. Other entries are not a source (rule 14) and are not named in the repo |
| D-34 | **Slew and capacitance:** keep the current `src/config.json`. A config-only harden with design repair after global routing and 30% slew and cap margins (branch `claude/epic-ramanujan-i0uvej`, gds run 50899436615) cut capacitance violations from 40 to 24 but left 209 slow-corner slew violations (was 206) and cut setup slack from +0.253 to +0.075 ns. Not clean, so not adopted (D-33) | Decided | 2026-12-21 | Measured in CI. Clean otherwise: 0 DRC, 0 LVS, 0 antenna; precheck and gate level passed |
| D-35 | **Master plan for the finish.** Thesis to lead with: a chip judged by software it did not write, built by AI agents that check each other. Aim to beat the best public bar on every criterion in a way that supports the thesis. Submission-ready by **Dec 31**; Jan 1 to 18 is grace time only. Phases: A, hardware window to G6 (long-run lockstep triage, a long lockstep CI job, one config-only timing harden, `rtl-freeze-2`); B, flexibility and depth (open the 37-protocol sealed list with parallel protocol sessions and attempt all of it by Dec 31, 10BASE-T receive, demo-board MicroPython driver and self-test tested against the RTL, measured rate table, lane reuse figure); C, evidence and presentation (judge quickstart, claim-to-evidence page from CI, coverage closure with reasons or proofs, mutation survivors traced, write-up around the thesis at about 4,500 words, a 3 to 4 minute video). Rule 14 changed by D-36 | Decided | 2026-12-22 | Owner agreed on the thesis and the Dec 31 date |
| D-36 | **Finish rules.** Commit cap for the finish raised to 100 (was 30). The RTL may be reopened and refrozen before Dec 31 when the gain is worth the risk: every reopening is logged here with its reason, and the refreeze needs `check.sh`, a clean CI harden, precheck and gate level. Rule 14 is now inspiration with a twist: study other entries, build our own version that serves the thesis, no verbatim copying of their text or figures | Decided | 2026-12-22 | Owner direction |
| D-37 | **Spec rulings V-41, V-45, V-46, V-48 and V-50 to V-52:** the spec takes the behavior measured on the RTL, or says a setting is not supported. V-41: `STUFF_N` 1 with an identical-bits kind is not supported. V-45: changing a glitch filter while it counts is not specified | Decided, accepted 2026-12-24 | 2026-12-22 | Owner away. Default from D-32: the spec follows the RTL where it was silent. No RTL change and no program affected. Text in architecture.md 4.5 and 5.1 and host-interface.md 1 |
| D-38 | **Adopt the config-only harden** of `23b3a1d` (gds run 50956439588). `DESIGN_REPAIR_MAX_WIRE_LENGTH` 400, `DESIGN_REPAIR_MAX_SLEW_PCT` 50, `DESIGN_REPAIR_MAX_CAP_PCT` 40. Against run 50853495624 on the same RTL: setup slack slow corner +0.253 to +0.897 ns, hold fast corner +0.088 to +0.092 ns, slew violations 206 to 32, capacitance 40 to 7, fanout 29 to 5, Magic overlaps 48 to 23; 0 DRC, 0 LVS, 0 antenna in both. Cost: 762 more cells (+2.0%) | Decided, accepted 2026-12-24 | 2026-12-22 | Owner away. Supersedes D-34, which rejected a different setting. The cause, from the STA report: 32 driver pins carried all 206 slew violations, because repair used placement estimates that were shorter than the routed wires. The last harden experiment: the remaining warnings stay |
| D-39 | **Gate G6 met, two days early: hardware frozen at `4f2eff7`**, the commit that adopts D-38. Tag `rtl-freeze-2` goes on that commit. The owner pushed it the same day, because a cloud session may push branches only. The hardware window of D-28 is closed. Criteria: `check.sh` green; lockstep clean on 16 seeds, 20.5 million clocks; timing, precheck and gate level green on this RTL and configuration; the netlist proved equivalent and run with slow-corner delays | Decided (owner delegated the tag for this run) | 2026-12-22 | From here `hw/` and `src/` change only for logged bugs, made by a session that has not seen the sealed list. The owner now sends the sealed folder |
| D-40 | **Sealed protocols are scored by a script, committed before the opening.** `scripts/blind_score.py` applies `docs/prereg.md` section 4 to the CI results and writes section 6; no test may be skipped, and a give-up note cannot hide or make a pass. Their gate-level runs go through `blind.yaml`, one job per protocol on the netlist of the tagged commit, because the `gds` job runs tests in series and stops at 6 hours | Decided, accepted 2026-12-24 | 2026-12-22 | The criteria are unchanged. Written by a session that has not seen the list |
| D-41 | **A fourth headline demo, H4: Linux pings the chip over 10BASE-T** (`demos/ping`). Firmware on two engines answers ARP and ICMP echo with no host involved; the Linux network stack judges through a TAP device. In CI with H1 and H2 | Decided, accepted 2026-12-24 | 2026-12-22 | Owner away. One more outside judge that was never told about the chip, and the first protocol above the link layer. Firmware only, after `rtl-freeze-2`. The line in the demo is ideal, and says so |
| D-42 | **Bug B-03 stays in the chip and in the spec.** A read of eight reserved addresses returns `HOST_STATUS` instead of 0. The spec documents it, the proof carries it as its one listed exception, and `hw/` stays at `rtl-freeze-2` | Decided, accepted 2026-12-24 | 2026-12-22 | Owner away. The read has no side effect and nothing uses the addresses. A fix would mean a third freeze, a new layout and new sign-off runs for a cosmetic gain |
| D-43 | **The sealed list is worked in parallel.** The first session keeps numbers 1 to 4 and merges; eight more take 5 to 37, dealt in list order (worker 1: 5, 13, 21, 29, 37; worker 2: 6, 14, 22, 30; and so on), each on its own machine and branch. Passing is still decided by `scripts/blind_score.py` from CI runs on `main` | Decided, accepted 2026-12-24 | 2026-12-22 | The owner asked for more agents and a finish the same day. Dealing in order keeps anyone from picking the easy ones; nothing is dropped for lack of time |
| D-44 | **The memorable idea is "Breakpoints for Wires", and it leads the write-up, website and video.** `programs/i2c_break` puts one engine between an I2C controller and its devices and freezes a matching byte with clock stretching; `demos/breakpoints` gives it to a stock GDB while Linux uses the bus. It becomes headline demo H5 | Decided, accepted 2026-12-24 | 2026-12-22 | The owner asked for one idea that no other entry has and agreed to lead with the 21-to-91 demo. The spike passed the criteria in TODO section 1 the same day. Firmware and host software only, no change to `hw/` or `src/`. Before it is called unique in public, the search of other entries is repeated |
| D-45 | **Breakpoints also on a serial line.** `programs/uart_break` takes two engines in one direction of a UART link with flow control; `demos/serial-break` puts it between two Linux guests, and stock GDB turns `rm -rf /data` into `ls -rl /data` on the wire. It is the second half of H5. The 21-to-91 read stays the opening | Decided, accepted 2026-12-24 | 2026-12-23 | One bus could be a trick of I2C; two show that the idea belongs to a programmable chip. The bytes behind the stop can be read and changed too, which the I2C version cannot do. Firmware and host software only. Breakpoints on both directions at once were dropped: with four engines running the host cannot reach the memory |
| D-46 | **An I2C run with no bus model of ours.** `SCENE=monitor` in `demos/breakpoints`: Linux makes the edges itself (`i2c-parport` on a parallel port card that the bench offers through vfio-user), and the device is the monitor of a paused QEMU's graphics card. The 21-to-91 run with our models stays the opening | Decided, accepted 2026-12-24 | 2026-12-23 | Our own controller, sensor and EEPROM were the weakest point of H5: a wrong reading of I2C could be in the models and in the chip. No new download, no change to Linux, GDB or QEMU. The opening keeps the sensor because a temperature is understood at once |
| D-47 | **Breakpoints in a USB cable.** `programs/usb_break` puts the chip between a computer and a low-speed device, with one lane as the device and one as the host; `demos/usb-break` holds the Enter key behind `rm -rf /data`, and stock GDB makes it Ctrl+C. It is the third part of H5. The 21-to-91 read stays the opening | Decided, accepted 2026-12-24 | 2026-12-23 | TODO section 1 named NAK as USB's way to wait, and nothing had tried it. It is the first program in which each lane both sends and receives. The limits are real: low speed, reports only, and a host port that is a model of ours. The keyboard is QEMU's own. Firmware and host software only |
| D-48 | **GDB runs a bus backwards.** The chip reports every byte that passes and makes the bus wait instead of losing one; the host keeps the last 65,536, and `gdbstub.py` answers GDB's `reverse-continue` and `reverse-stepi` from them. The live bus stays held. `SCENE=reverse` of `demos/breakpoints` finds the write that spoiled a value. Part of H5. The 21-to-91 read stays the opening | Decided, accepted 2026-12-24 | 2026-12-23 | It answers a question that a breakpoint alone cannot, with GDB's own commands, in firmware and host code only |
| D-49 | **The write-up describes the layout of LibreLane 3.1.0.** Tiny Tapeout moved its action from 3.1.0rc1 to 3.1.0, so that version makes the layout that gets submitted. The sources are the same. The old layout stays in [netlist-checks.md](netlist-checks.md) as history | Decided, accepted 2026-12-24 | 2026-12-24 | A judge who opens the submitted layout should find the numbers of the write-up in it. The two layouts differ by one cell and 0.007 ns |
| D-50 | **The lane details of the spec are final** ([architecture.md](architecture.md) sections 3.1, 4.4 and 4.5, and the lane commands in [isa.md](isa.md)). The RTL agent chose them where the text left points open. They keep their wording and lose the mark "provisional, RTL day 3" | Decided | 2026-12-24 | Owner. The frozen hardware behaves this way, and lockstep and the chip tests run on it. No RTL change |
| D-51 | **The monitor run opens everything, and the project is told as "a debugger for wires, and no lab to test it in".** The write-up, README, video and form open with `SCENE=monitor`, then `reverse-continue`, then the sealed list. This replaces "the 21-to-91 read stays the opening" in D-44 to D-48; that run is the second example. The reason for having no hardware is said once near the top: a first-year student who could not pay for a lab bench. No boards will be bought (D-33) | Decided | 2026-12-24 | Owner. The monitor run has no bus model of ours, so it is the strongest proof. Another public entry now stops an I2C sensor read from GDB, with its chip as one end of the bus, so the sensor run no longer sets this one apart. The write-up says so, and names older work that holds or changes a bus |
| D-52 | **The search goes on from the wire into the program: `demos/wire-to-code`.** One Chameleon sits on the I2C bus and on the JTAG port of a microcontroller. It holds the clock line, so the program is still inside the call that moves the byte when the processor halts. GDB shows the line of C that reads a wrong byte and, after `reverse-continue`, the one that wrote it. The monitor run still opens everything (D-51); this is the second thing told, in place of the plain `reverse-continue` run in the form | Decided, accepted with D-53 | 2026-12-25 | Built because stopping a bus from GDB is no longer ours alone. Reuses `jtag` and `i2c_break` unchanged. Rejected: the same in front of QEMU's own GDB port, which needs no JTAG and would show less of the chip |
| D-53 | **Every page opens with a problem, not with a trick.** README, write-up, website, video and form open with one sentence ("Set a breakpoint on a wire, and find the line of code behind the byte"), the thermostat with the wrong limit, and the figure of `demos/wire-to-code`. Then come three claims with one proof each: it pauses a conversation between other devices (the monitor run), it learns protocols it was not designed for (the sealed list), and software of others is the judge. This replaces the order in D-51. The student without a lab comes after the claims | Decided | 2026-12-25 | Owner. A reader saw GDB rename a monitor before knowing what it is good for, the pages opened with different runs, and the README listed nine demos at the same level. The program with the bug is ours, so each page says so near the figure, and the monitor run follows as the proof without a model of ours |
| D-54 | **A second round on the rest of the catalogue, the public draw** ([draw/README.md](draw/README.md)). All 75 decoders that the sealed list left out and that have something to emulate, in an order set by a drand round that did not exist when the rules were pushed. Two groups, fixed before the draw: 16 of 19 new signal formats and 55 of 56 command sets pass. The groups are never one number, and neither is added to the 37 | Decided | 2026-12-25 | Owner asked for the round. It closes the gap of round one, where hardware was built after the hash. Counting host data on an existing program like a new signal format would claim too much, so the pages show both numbers and what did not pass |
| D-55 | **The headline is flexibility, and the debugger is its proof.** "I froze the chip. Then it learned 37 protocols I did not pick, and how to set a breakpoint on a wire." The README follows with the thermostat, then six numbers (37 of 37, 0 hardware changes, 233 words, 508 of 508, 81.9 million, 527 of 527), then the line that everything is simulation. Weaker counts, such as 522 of 527 for the chip tests alone and 247 of 330 for the firmware tests, stay public on their own pages. This replaces the sentence and the three claims of D-53 | Decided | 2026-12-25 | Owner. The judges' post says that flexibility is the main thing, and D-53 answered it second. The write-up, video and website follow |
| D-56 | **A third round in which nobody chooses the protocols** ([random-protocols/README.md](random-protocols/README.md)). A drand round that did not exist when the compiler was pushed invents 1,000 one-wire protocols, and the compiler writes a sender and a receiver for each. 927 pass, 0 fail, 73 are refused as too fast. The first complete run counts. The number is never added to the 37 or to the draw, and each page says that the space of protocols is ours | Decided | 2026-12-26 | The owner left the choice to the session, which kept the number on the README. Owner asked for more flexibility, "more protocols or a number". Another hand-picked list would prove little after 112 protocols. A compiler shows that flexibility is a property of the chip and not of the patience of an agent. Rejected: more protocols by hand; a language for general protocols, too large for the time left |
| D-57 | **The chip as a translator between two protocols** ([translator/README.md](translator/README.md)). Receiver of one data sheet, sender of another, and a third engine that repacks the bits. A second drand round makes 500 pairs: 471 pass, 0 fail, 29 are refused. On the README it is part of the number of D-56 and gets no row of its own | Decided, accepted 2026-12-29 | 2026-12-26 | It gives the random protocols a use: two devices that were never meant to meet. Nothing new in the compiler, so the first result stands. Rejected: both directions at once, which takes six programs, and the chip has four engines |
| D-58 | **A SystemVerilog testbench, and a write-up told as a story** ([testbench/README.md](../testbench/README.md)). One chip speaks UART, SPI and I2C at once under random traffic, the rules of each bus are assertions, and 18 planted faults must be noticed. The write-up introduces each idea in plain words before it uses it, and its sections have new numbers: the layout is section 7 | Decided, accepted 2026-12-29 | 2026-12-26 | The owner asked for verification in another language that a judge sees at first glance, for a narrative write-up, and for pages without short last lines. The check is new in kind: the four engines had never run three of the main protocols together under written bus rules. Rejected: a C++ copy of an existing test, which would add no new check. Accepted for the testbench. How the write-up is told follows D-75 and D-79 now |
| D-59 | **Every page opens with the wrong byte, and the 37 protocols come right behind it.** "A wrong byte crosses a wire. Chameleon finds the line of code that wrote it." The second sentence, on the same screen, says what the chip is: a protocol emulator, frozen first, that then learned 37 protocols I did not pick. The thermostat is introduced before the question is asked. This replaces the order of D-55. README, write-up, website, form, video script and the GitHub description follow | Decided, by delegation | 2026-12-26 | The owner left it to the session. Other public entries now stop an I2C read from GDB and pass sealed or random lists. A survey of 443 public READMEs on the same night found none that goes from a byte on a wire to the line of the program behind it. Trace tools can line up pins and code by time on a processor that records its steps, and the write-up says so. Rejected: keeping flexibility first, because it no longer sets this entry apart by itself |
| D-60 | **Bugs B-04 and B-05 stay in the chip, as B-03 does.** [isa.md](isa.md#where-the-frozen-chip-differs) names all three next to what is right. `hw/` stays at `rtl-freeze-2` | Decided, accepted 2026-12-29 | 2026-12-27 | Owner away. Both need a program word that is replaced under a stalled or faulted engine, and no program in the repository does that. A fix would mean a third freeze and a new layout |
| D-61 | **Faults of sigrok's decoders get a page and seven drafted reports. Nobody has sent one** ([decoder-faults.md](decoder-faults.md)). Each fault is shown without the chip, from the document of the part, with the real `sigrok-cli`. No score changes: the rule was that sigrok decides | Decided, accepted 2026-12-29 | 2026-12-27 | The judge of most results should be examined too. The owner decides whether to send the reports. Rejected: changing the two failed results (`mlx90614`, `lpc`) to passed, because that would change the rule after the result. Whether to send the reports is still open |
| D-62 | **Recordings of real devices from sigrok's public collection are played into the simulated chip** ([recordings.md](recordings.md)): 416 of them, for 31 programs. For I2C, SPI and MDIO the chip answers in place of the device. sigrok reads the same recording and is the judge | Decided, accepted 2026-12-29 | 2026-12-27 | All tests so far had a partner that was written from a document. Six programs failed (FV-76 to FV-81) and are fixed. The protocols they belong to are scored again. Rejected: counting recordings as contact with real hardware. They do not react |
| D-63 | **A second judge, built as hardware.** One pair of circuits for each data sheet, generated by Hardcaml in a session that had seen neither the compiler nor the first judge ([judge/](../judge/README.md)) | Decided, by delegation | 2026-12-27 | The first judge was written by the session that wrote the compiler. Rejected: a second judge in Python, which would show less |
| D-64 | **A second public random number, never added to the first** ([rules and result](../judge/second-number/README.md)): 938 of 1,000 run, 0 fail. Pairs: 456 of 500 | Decided, by delegation | 2026-12-27 | The first thousand were known when the second judge was built. Nobody could prepare for a new number |
| D-65 | **The virtual board is the one with an RP2040** ([board/](../board/README.md)) | Decided, by delegation | 2026-12-27 | No emulator of the RP2350 was found that runs the board's firmware. The Python that drives the chip is the same |
| D-66 | **The FPGA build is published with "never run on a board" in its first lines** ([fpga/](../fpga/README.md)) | Decided, by delegation | 2026-12-27 | No hardware is bought or rented. A file that somebody can load is worth more than none, if it says what it is |
| D-67 | **The breakpoint also runs from the Python prompt of the demo board** ([stopbus.py](../board/examples/stopbus.py)) | Decided, by delegation | 2026-12-27 | It needs one sensor and no Linux, so it can be repeated on the first day with a real chip. Rejected: a second Linux machine on the virtual board |
| D-68 | **A longer first-day test, made of random programs with a checksum each** ([gates/](../board/gates/README.md#a-longer-first-day-test)) | Decided, by delegation | 2026-12-27 | The self-test notices 21% of stuck gates. Rejected: scan chains, because the hardware is frozen |
| D-69 | **Real driver bugs, with the fix as the answer key** ([demos/real-bugs](../demos/real-bugs/README.md)) | Decided, accepted 2026-12-29 | 2026-12-27 | Readers said that the bug in the main demo is ours. So the bugs come from Zephyr's public history, by a rule that was pushed before the first run. Rejected: choosing the bugs that look best, and changing the scoring after the first misses |
| D-70 | **The README keeps the still picture and folds the film of 52 seconds under it**; the website has the film with controls | Decided, accepted 2026-12-29 | 2026-12-27 | Three readers got one version each or both. All could say what the project does. The one who compared wanted the still in its place, because a film in a loop is met in the middle ([first-look.md](first-look.md)). Rejected: the film instead of the picture. Accepted for the website. The README follows D-76 now |
| D-71 | **The opening says that the first bug is the author's own, and gives the result on real bugs with the strict score next to it** | Decided, accepted 2026-12-29 | 2026-12-27 | It answers the doubt that every round of readers had. 6 of 18 looks weak next to 14 of 18, but leaving it out would be the kind of count this project does not make. Three of the bugs are on the website, and one of them is a miss by the strict score |
| D-72 | **The chip learns a protocol from the wire, with the learner on the host**, and the result is a page of its own ([learning](learning/README.md)) | Decided | 2026-12-28 | Owner, for the write-up. The work was done by an agent on its own, by the owner's brief. Rules and learner were pushed as `learn-first` before the random number existed. 875 of 1,000 learned, 64 gave up, 7 wrong, 54 refused. Sheets are never compared, only the wire is judged, because several sheets describe the same wire. Rejected: a learner on the chip, because the hardware is frozen and the search needs far more than 1,024 words, and codes with 16 words, because 24 frames do not say which word means what |
| D-73 | **The write-up tells what went wrong and what the author took from it, in a few places**, thanks the two organizers by name, starts with three badges and a line of links to its sections, and may have 4,900 words (was 4,100). D-72 is kept for work in another session | Decided | 2026-12-27 | Owner. The stories come from the log and the explainers: the layout that did not route, the glitch filter that was off, bus models of our own, short queues, the second freeze, a first-day test that noticed 21% of stuck gates. The badge for the video leads to the film of 52 seconds until the film with the voice is published |
| D-74 | **The write-up is shorter again: 4,800 words at most.** Details moved to the pages behind it, such as [getting to 60 MHz](explainers/06-making-it-route.md#getting-to-60-mhz) and [the debugger without the chip](explainers/22-from-the-wire-to-the-code.md#without-the-chip). The picture of the chip next to 1,000 circuits stays on [the page of the second judge](../judge/README.md#7-results) only. The badges are buttons, and the DOI is 10.5281/zenodo.25703353 | Decided | 2026-12-27 | Owner. The picture shows one number that a sentence says as well |
| D-75 | **The judged write-up is half as long: 2,800 words at most, in eight sections.** The version of D-74 stays as the [full version](writeup-full.md), linked from the opening. The sealed list comes second now, right after the chip. The short version keeps the table of rates, the breakpoints on serial and USB, and the glitch filter that was off. It has no line of links to its sections | Decided | 2026-12-27 | Owner, after a comparison of both versions. It takes about ten minutes to read, not nineteen, and has 60% of the numbers. No new number came in with it, and the learning result (D-72) was added to both afterwards. Rejected: the long version as the judged one, and a short one without those three parts |
| D-76 | **The README has two sections and about 680 words** (was 2,850): what makes the chip special, with one picture and seven results, and a table of links. Buttons for the write-up, the video, the website and the frozen hardware are at the top. It opens with flexibility, not with the wrong byte, so D-59 and D-70 no longer hold for the README. The write-up and the website keep their order. The commands moved to [running.md](running.md) | Decided | 2026-12-28 | Owner, who saw it before the commit. Flexibility is the first thing that the judges name, and the longer text is in the write-up |
| D-77 | **The frozen design runs on real FPGA boards that [fpgas.online](https://fpgas.online/) lends over the internet** ([fpga/acorn](../fpga/acorn/README.md)). Nothing in `hw/` or `src/` changes for it, and the rules were pushed before the first board was loaded. The pages now say "no chip has been made" instead of "everything here is simulation". They always say that the chip plays the devices and that a Raspberry Pi is the other side. The one real part is the flash memory of the cards. The chip only reads it, and a guard in the FPGA stops every other command. Changes D-66 | Decided | 2026-12-28 | Owner. Readers named the missing hardware as the largest hole, and nothing had to be bought. Several boards, because one good board can be luck. All work on boards ends on 2027-01-08 |
| D-78 | **The learning exam also ran over real wires**, with 1,000 new protocols on five FPGA boards ([rules and results](../fpga/acorn/README.md#what-counts-for-learning-from-a-real-wire-written-before-its-number)). The README leads with 859 of 1,000 from the boards and gives the 875 of the simulation next to it. The two are never added | Decided, by delegation | 2026-12-29 | The largest claim that was simulation only. The pass criteria are those of D-72. Rejected: counting the four misses that every repeat learns, because the rule said one run |
| D-79 | **The write-up opens with flexibility, and the debugger comes second.** Its title is "Chameleon: A Chip That Learns New Protocols After It Is Made", and its story is "the hardware never changed, and it kept learning". The boards have a section of their own. The five exams stand in one table that says what each leaves out, and the 48 seconds between the hash and the hardware for loads and stores are in the text. The [full version](writeup-full.md) and the [form](submission-form.md) follow. D-59 now holds only for the website and the video. The limit of D-75, 2,800 words, stays | Decided | 2026-12-29 | Owner. The judges name flexibility first, and the README has opened with it since D-76. Taken as defaults while the owner was away: the comparison with the PIO became a paragraph, and the glitch filter that was off is only in the full version. Not done: a second protocol for the comparison of engine and lanes, because a new program would change the counts of 134 and 156 on every page |
| D-80 | **The write-up may have 2,900 words**, not 2,800 (D-75). The page now gives the 11,759 recorded runs on five boards in its opening and as a table that says what the sum contains, the 938 of 1,000 of the second public number, the translator with 471 of 500, the 2,000 rounds of three buses at once, and the proof as all 4 billion instruction words | Decided | 2026-12-29 | Owner. The numbers were in the repository and missing on the page that is judged. Left out, and in the full version only: the 9,270 further rounds of the random protocols, the 13 million states of the I2C breakpoint program and the 320 infrared keys |
| D-81 | **Zenodo gets version 1.0 on 2026-12-29, and the submitted version later as a new version of the same record.** The tag is `zenodo-v1`, and the DOI is 10.5281/zenodo.25703353. Zenodo gives each version a DOI of its own, and one more that always leads to the newest. After the first version is out, the badges and `CITATION.cff` get that second one, so nothing changes in the repository when the submitted version follows. The owner does every step at Zenodo | Decided | 2026-12-29 | Owner. The badge led nowhere until now. Published on the same day by local time, and the DOI of all versions is 10.5281/zenodo.25703352. Zenodo's help says that the text of a record can be changed after publishing, and that other files need a new version, apart from small corrections in the first weeks |
| D-82 | **The frozen chip meets a real Ethernet part** ([fpga/arty](../fpga/arty/README.md)), on a Digilent Arty that [fpgas.online](https://fpgas.online/) lends. Only wires are between the chip and the PHY, a TI DP83848J. The programs for MII stay in `fpga/arty/firmware/`, so the counts of 134 and 156 do not change. Its runs are not added to the 11,759. It is never called 10BASE-T from the chip's own pins, because the PHY makes the signals on the cable | Decided | 2026-12-30 | Owner. The one real part so far was a flash memory, and the chip only read it. Nothing had to be bought |
| D-83 | **The top of the website shows the finished layout at work,** drawn from the routes of the final DEF and from the nets that switched in a simulation of the same netlist. A page of its own, "Look inside", shows 40 recordings, all 37 sealed protocols among them. It is not in the README or the write-up. The owner decides that |
| D-84 | **Every program with a pull-up line was tested with slow edges** ([slow-wires.md](slow-wires.md)), by rules pushed before the run. Six programs had a fault (FV-85 to FV-90), and all six are repaired. No hardware changed. `ps2_device` runs at 15.7 kHz now, not 16.7. Four of the six belong to the sealed list, so their scores were made again. The owner had the work put on `main` before the checks were done |
| D-85 | **The second reader's tests also ran on the frozen netlist:** 366 of 366 passed ([netlist-checks.md](netlist-checks.md)). The 366th came with FV-85 and ran a day later than the others |
| D-86 | **`ir_irmp` of the public draw is finished,** five days after the others, when its decoder could be built in CI. The signal formats are 17 of 19, and the page says that this one came late |
| D-87 | **The write-up teaches, and has about a third of its numbers.** It names the lanes in its first paragraph and shows one lane with the settings of three protocols. The debugger stands there as the best proof of flexibility, because no hardware was made for it. Section 1 is the four decisions of the owner, with what each one cost: one memory, two lanes, shorter queues in place of fewer engines, and the second freeze. Section 5 is about breaking the project's own checks. 54 numbers are left of 153. The table of the 11,759 runs, the table of rates, the second public number and the 71.7 million clocks are in the [full version](writeup-full.md) only. Changes D-79 and D-80 | Decided | 2026-12-30 | Owner. The judges' last contests favored write-ups that teach, results on real hardware, and entrants who tried to break their own tools. Not taken over: that a lane handles any line code. It knows three kinds, and the page says so in its limits |
| D-88 | **The video shows the real hardware in its third section, and the line of code on a real wire.** Section 3 goes from no lab, to a lab of software, to borrowed boards, the fault that a real wire found, and the pings over a real cable. Section 5 ends with the 942 and then 1,000 of 1,000 bytes in Linux, and with the 18, the 14 and the 6 of the bugs that others made. Section 8 ends on the gap between the wire and the code. The 508 simulated pings and the 100 random programs left the pictures, and 3,358 of 3,364 stays in the table of claims. The script has about 920 words | Decided | 2026-12-30 | Owner, before the voice was recorded. The old section said that almost everything is simulation, and named the boards only at the end |
| D-89 | **The website is a documentation site.** One frame on 27 pages in five groups: a sidebar with search, "On This Page", light and dark, previous and next. Each demo has an address of its own, and 15 pages are built from the Markdown files, so a text has one source. "From Byte to Code" stands above "Try It". Our own builder in Python ([frame.py](../playground/frame.py), [site.py](../playground/site.py)) with one library, `markdown-it-py` 4.0.0 (MIT). Nothing comes from another server. Subheadings are in title case by one tested function. Every old address still leads to its place, by a test. The Overview opens on the stopped wire, because a first reader said that headline and picture told different stories | Decided | 2026-12-31 | Owner: the goal, the map and the rules. The details are the session's |
| D-90 | **The debugger has one name, From Byte to Code, and one figure of before and after** ([byte-to-code.svg](images/byte-to-code.svg)). The question changes from "what is on the wire?" to "which line put it there?". On the bugs of others the 14 of 18 comes first, and the 6 follows in the same paragraph with its reason: a driver sends most bytes through one small function, so the call stack is the answer and not only its last line. The host software is told as a choice. [real-hardware.md](real-hardware.md) is the one page about boards and parts, ordered by who was on the other side of the wire. No number was added, and no limit was removed | Decided | 2026-12-31 | Owner. The order of README and write-up stays as in D-79 |
| D-91 | **The speed tool agrees with 24 of 26 measured limits, and says why not with the other two.** The PS/2 program was repaired on 2026-12-30 (FV-85 to FV-90) and its test now allows a low time of 34 µs. The tool still had 31, so `check` would have failed. It has the new limit now and predicts `DIV` 63.5 for the slow end. The test ends at 59.5, because it stops listening before the last clock edge. No rule was bent to make them equal: the rules file names this end, and a test shows the reason on the golden model | Decided | 2026-12-31 | Owner allowed the change in `tools/chameleon/speed` |
| D-92 | **From Byte to Code gets a kit for a board** ([fpga/debugger](../fpga/debugger/README.md)). One FPGA holds the frozen chip, the RISC-V microcontroller of the JTAG demo, and a model of the device on the bus. Only the simulator is replaced: `main.cpp` answers the commands of the simulation, so debugger, judges and scoring run as they are. The rules and the prediction for each of the 20 bugs were pushed before any board. The bus is inside the FPGA, and the four wires to the Pi only record it. Its runs are never added to the 12,203 | Decided | 2026-12-31 | Owner set the goal and the rules. The details are the session's. Accepted by the owner on 2027-01-02 |
| D-93 | **The chip runs at 60 MHz on that board, and the microcontroller at 30.** Placed together, the best of 24 seeds gave 48 MHz. So the chip is placed alone first, its places are kept, and the microcontroller goes around it. Of 160 seeds, one reaches 61.63 MHz. A lower clock was not needed | Decided | 2026-12-31 | Session. Accepted by the owner on 2027-01-02 |
| D-94 | **A spoiled run is repeated only for one of four causes that a script finds in the logs:** no answer over JTAG, pins in use, the recorder did not start, the recorder lost samples. The spoiled run stays in the file. Everything else is a result | Decided | 2026-12-31 | Session. The person at the board should not have to decide. Accepted by the owner on 2027-01-02 |
| D-95 | **The debugger with JTAG has run on a board, and the pages say so with its limits** ([results](../fpga/debugger/README.md#results)). Wherever the run is named, the chip, the processor and the devices share one FPGA, and the devices are models. It is the same test as in simulation, so 14 and 6 of 18 stay one result and are not counted twice. The 13 replays of the repaired programs stand apart too. Neither is in the 12,203 | Decided | 2026-12-31 | Owner |
| D-96 | **The timing claim is for 160 of 161 programs, and the faults it found are listed and not repaired** ([formal/ontime](../formal/ontime/README.md)). Each page with the result says that the chip cannot refuse a program. The 26 places where a late host does harm are not added to the 84 faults. Whether a wait is allowed is a reading with a source, and "unknown" stays an answer. The rule "no new proofs" was lifted by the owner for this task only | Decided | 2027-01-01 | Session. A changed program loses its saved scores, so the owner decides which faults to repair before the submission. Accepted by the owner on 2027-01-02 |
| D-97 | **The answer to D-96: the 26 late-host places stay as they are, and each program's README says what the host has to do in time.** `maple_rx` is the one program that is repaired, because its fault needs no late host (FV-91). The pages of eleven sealed programs changed, so `blind` runs once more for them, and `draw` for `maple_bus`. Both ran on this day and passed: 37 of 37, and the draw as it was | Decided | 2027-01-01 | Session, by the owner's task of this day. Accepted by the owner on 2027-01-02 |
| D-98 | **Who computed a byte is asked of a second run of the program, on the host, with the recorded bytes as its input** ([demos/author](../demos/author/README.md)). If one byte of the second run differs, there is no answer. The second run may use another build of the same source, because the recording decides if that is allowed | Decided | 2027-01-01 | Session. Accepted by the owner on 2027-01-02 |
| D-99 | **The exam for that has 24 bugs: 15 of Zephyr by the unchanged rule of the first list, and 9 of NuttX and esp-idf-lib by a rule pushed before they were read.** One session made the list without seeing the tool, and another made the tool without running the list. The four known misses of the first exam are for developing only and are in no result | Decided | 2027-01-01 | Session. Accepted by the owner on 2027-01-02 |
| D-100 | **A repair can stay in the wire without a host** ([demos/live-repair](../demos/live-repair/README.md)): the host puts up to 12 instructions behind a slot of `i2c_break`, and `monitor repair` does it from GDB. Scored on the 24 bugs of D-99 and by Linux | Decided | 2027-01-01 | Session. Accepted by the owner on 2027-01-02 |
| D-101 | **An engine gets another program in the middle of a transfer** ([demos/live-swap](../demos/live-swap/README.md)). The old program stops itself with SCL low at one of four places, so no second engine and no extra wire is needed | Decided | 2027-01-01 | Session. Accepted by the owner on 2027-01-02 |
| D-102 | **The line of C behind a value in an invented protocol** ([demos/author/invented](../demos/author/invented/rules.md)): only protocols whose payload is bytes and that a processor can send by hand, ten of them, the others counted | Decided | 2027-01-01 | Session. Accepted by the owner on 2027-01-02 |
| D-103 | **A stand-in for a device that dies** ([demos/live-standin](../demos/live-standin/README.md)) keeps a byte only after the device has answered once more, so that no broken byte is kept. It serves old values, and its page says first when that is wrong to use | Decided | 2027-01-01 | Session. Accepted by the owner on 2027-01-02 |
| D-104 | **A visitor's own driver** ([demos/your-driver](../demos/your-driver/README.md)) runs with one command, or with a workflow in the visitor's fork. The workflow starts only by hand and can only read, so nobody's code runs here or with our tokens | Decided | 2027-01-01 | Session. Accepted by the owner on 2027-01-02 |
| D-105 | **Four strangers write a program each** ([experiments/strangers](../experiments/strangers/README.md)), for protocols that a public random number picks from a pool of twelve. They stay out of the library and of all counts | Decided | 2027-01-01 | Session. Accepted by the owner on 2027-01-02 |
| D-106 | **The thread that waits for a transfer, and not the processor, says who sends a byte** when an I2C block moves it ([demos/i2c-block](../demos/i2c-block/README.md)). The debugger reads it from the kernel's memory. Where nobody waits it names nobody. A stop warns before the patience of the controller ends, and that number is measured | Decided | 2027-01-01 | Session. Accepted by the owner on 2027-01-02 |
| D-107 | **`suspect` looks for the first byte that is not as in a good run** ([demos/suspect](../demos/suspect/README.md)). Its false stops stand next to its hits. So the sentence "Chameleon does not find bugs" stays on our pages: it needs a run that was right | Decided | 2027-01-01 | Session. Accepted by the owner on 2027-01-02 |
| D-108 | **The test for whether the tool is needed has five cases, four of them made by us** ([demos/needed](../demos/needed/README.md)). It is published whatever it says | Decided | 2027-01-01 | Session. Accepted by the owner on 2027-01-02 |
| D-109 | **A rule after a spoiled run of the invented protocols** ([demos/author/invented](../demos/author/invented/rules.md#a-second-run)): the first run stays in the file and on the page, with its 167 of 351, and a second one has a new key | Decided | 2027-01-01 | Session. Accepted by the owner on 2027-01-02 |

---

## 15. Responsibilities

| Owner | Claude Code |
|---|---|
| Fill the sign-up form | All RTL, in Hardcaml |
| Install WSL2 and Docker Desktop (admin rights) | Golden model, assembler, host drivers, protocol programs |
| Answer decisions from section 14 | Tests, formal properties, oracles, CI workflows |
| Review the ISA (done Dec 14 and Dec 20) and the write-up (Dec 30) | Hardening runs, area and timing reports |
| Email Jane Street with any rules questions | Architecture docs, ISA reference, explainers, write-up drafts |
| Study the explainers enough to defend the design | Status and decision log upkeep |
| Turn on GitHub Pages (by Dec 28) | Playground, figures and the Pages site |
| Submit through Jane Street's form (repo public since Dec 20) | Submission checklist and final checks |

What Claude Code cannot do: test real silicon or physical boards, make the judgment calls reserved for the owner, fill in forms on the owner's behalf, or guarantee a win. Judging is subjective; the plan maximizes evidence for each criterion.

---

## 16. Status

**The owner accepted all provisional decisions, 2027-01-02.** These are D-92 to D-94 and D-96 to D-109, and none is provisional any more. Older entries of this page still call them so. With D-97, the 26 places where a late host does harm stay as they are, and no program is repaired. The voice of the video comes later, and the submission comes last.

**Who computed the byte, I2C blocks, and the gaps, 2027-01-01 (D-97 to D-109).** No change to `hw/` or `src/`. All results of this entry are simulation, and nothing ran on a board.

- **Who computed it** ([demos/author](../demos/author/README.md)): in 23 of 24 other fixed bugs the repaired code is in the chain of lines behind the wrong byte. In 342 of 399 values of protocols that were invented and then learned by listening, the line is right, below the prediction of 94%, after a first run that my bench spoiled.
- **A bus made by an I2C block** ([demos/i2c-block](../demos/i2c-block/README.md)): the thread that waits leads to the right line for 719 of 731 bytes, with Zephyr's own kernel, by polling, with interrupts and with DMA. A kit for the Pi's and a microcontroller's own controller is in [fpga/acorn/controller](../fpga/acorn/controller/RUN.md). It had not run on a board then, and did on 2027-01-02.
- **Which byte is wrong** ([demos/suspect](../demos/suspect/README.md)): 17 of 20 and 19 of 24 against a good run, with false stops after a warm start.
- **Is it needed?** ([demos/needed](../demos/needed/README.md)): 10 of 10 readers with the debugger, 7 of 10 with the source alone. I had expected 3.
- **Strangers** ([experiments/strangers](../experiments/strangers/README.md)): four AI agents wrote a program each with the guide alone, and a judge read the right values from the pins of all four.
- **The chip at work under Linux:** it [repairs a byte](../demos/live-repair/README.md), gets [another program](../demos/live-swap/README.md) in the middle of a transfer, and [answers for a dead sensor](../demos/live-standin/README.md).
- **Also:** a gate before loading in [bringup](../bringup/README.md), [recordings of remotes](../test/remotes/README.md), 198 of 244 read right, and [your own driver](../demos/your-driver/README.md).

**Who can make it late, 2027-01-01 (D-96).** No change to `hw/` or `src/`, to a program or to a test of the chip. [formal/ontime](../formal/ontime/README.md) follows every path of every program and says which edges can come late, who can cause it, and by when the host must answer. 160 of 161 programs are followed completely, and a checker from another author accepts all 160 certificates. The rules and the 902 predicted deadlines were pushed first. On the model 780 are right to the clock, 56 hold with room to spare, 66 were not measured and none is wrong, after a first run with 14 wrong ones that were faults of the measurement. On the RTL 63 of 66 programs are right to the clock and 3 hold. 14 of 14 sets of programs on one link behaved as predicted. Of 300 changed programs the explorer notices 193 and the checker 244, and the checker rejects 84 of 100 changed certificates. The programs of the 927 random protocols that the compiler accepts were followed too: a late host can only delay the start of a frame. The first run said 925, by a fault of the check. A late host makes programs do harm in silence in 26 places, and `maple_rx` has one more fault without a late host. None is repaired: that is a question for the owner.

**The debugger with JTAG on a board, 2026-12-31 (D-95).** No change to `hw/` or `src/`, to a program or to a test of the chip. On `pi-sw2-p43`, one FPGA held the frozen chip at 60 MHz, a RISC-V processor and models of the devices. All 30 steps of [fpga/debugger](../fpga/debugger/README.md#results) passed: 18 of 18 wrong bytes stopped, the changed code on the call stack in 14 and in the innermost line in 6, as the simulation had predicted for each of the 20 bugs. 7 of 7 scenes of the thermostat passed, and 2 of 2 planted faults were noticed. The two planted steps ran twice, because the script had judged them too early ([notes](../fpga/debugger/results/p43-notes/README.md)). On the same board 13 of 13 recordings of the six repaired programs showed no difference in 1,057,625,869 clocks, with 40 of 40 planted errors noticed ([again](../fpga/debugger/again/README.md)). None of it is in the 12,203. `all.sh again` is repaired, and CI tries it. README, both write-ups, form, limits, questions, demo pages and video script say it. **Open for the owner:** file 5 of the voice has a longer sentence, and D-92 to D-94 are provisional.

**The judges' reason, the Hardcaml flow and a shorter README, 2026-12-31.** No change to `hw/` or `src/`, and no new measurement. README, write-up, full version, form, Overview and video script say once what the competition's post wants such a chip for, and which part does it: From Byte to Code is the hardware debugging, the learner the reverse engineering. The post itself could not be opened from this session, so it is paraphrased and not quoted. The [write-up](writeup.md) has a new section 6 about Hardcaml, so the layout is section 7 there, and it has 3,049 words. Three more AI readers read the README and the write-up, and what they found wrong or missing is corrected on every page that said it ([first-look.md](first-look.md#a-twelfth-round-the-shorter-readme-and-the-write-up)). The README has five results, not nine. The [form](submission-form.md) names the pings over a real cable. **Open for the owner:** compare that one sentence with the post, and rebuild the blog post.

**The repaired programs on a board again, 2026-12-31.** No change to `hw/` or `src/`, or to a program. On one borrowed board, by rules that were pushed first, `i2c_break` and `am230x_sensor` ran in `gdb-i2c`, `gdb-history`, `gdb-process`, `humidity` and C programs, next to the other tests of `all.sh`: 44 of 44 tests passed, and GDB named the right line for 998 of 1,000 bytes of new C programs. The two misses came from the compiler. With `-Os` it had joined two equal calls into one instruction, so the program no longer said which line it was. `-fno-crossjumping` keeps both. A second run, with 200 other programs compiled so, got all 1,000, 1,000 with the whole call stack. The boards have 12,203 recorded runs now. The other four repaired programs and all replays had not run again then ([results](../fpga/acorn/again/RESULTS.md)).

**A kit for the debugger on a real board, 2026-12-31 (D-92 to D-94).** No change to `hw/` or `src/`, to a program or to a test of the chip. [fpga/debugger](../fpga/debugger/README.md) puts the frozen chip, a microcontroller and a model of the device into one FPGA, at 60 MHz for the chip. One script runs the thermostat, the 20 bugs of others and two planted faults, and another one runs the repaired programs again. All of it had passed in simulation only when this was written. The run on a board is the first entry of this section.

**A documentation site, and a clearer case for the debugger, 2026-12-31 (D-89, D-90).** No change to `hw/` or `src/`, to a program or to a test of the chip, and no new measurement. The [website](https://vigneshnagarajan.me/Chameleon-ASIC/) has 27 pages with a sidebar, search, and light and dark. The debugger is called From Byte to Code everywhere, with one figure of before and after. [Real hardware](real-hardware.md) is a page of its own. Three AI readers and a fact checker read the new words ([first-look.md](first-look.md#an-eleventh-round-from-byte-to-code)). **Open for the owner:** read the new sections 3 and 4 of the [write-up](writeup.md) aloud, and rebuild the blog post from it. `scripts/video/site.cjs` and `playground.cjs` were written for the old single page ([what they need](../playground/README.md#the-recorders-of-the-video)).

**USB full speed in simulation, 2026-12-31.** No change to `hw/` or `src/`. The owner asked for the experiment and to have it on `main`. New programs receive and send at 12 Mbit/s, and make a full-speed keyboard that a simulated host enumerates: 1,600 of 1,600 sessions at or below the jitter limit, by rules that were pushed first. The receiver failed its first three runs and passed the fourth. It is not a protocol of the library and is in no count of [STATS](../CLAUDE.md). No board or real USB host has seen it, and the reply time has 0.3 bits to spare against a limit that was not checked in the specification ([experiment](../experiments/usb_full_speed/README.md)).

**The write-up teaches now, 2026-12-30 (D-87).** No change to `hw/` or `src/`, and no new measurement. The [write-up](writeup.md) has 54 numbers in its text and tables, not 153, and leads with the lanes, the debugger as proof of flexibility, and the owner's four decisions. The fault count was stale there and in the [full version](writeup-full.md): 84 faults, 82 fixed. **Open for the owner:** read it aloud. The blog post was rebuilt from it on the same day. The script and the film of the video have the counts of that day too: 84 faults, 82 fixed, 17 of 19 and 81.9 million clocks.

**The chip at work, slow wires and the second tests on the netlist, 2026-12-30 (D-83 to D-86).** No change to `hw/` or `src/`, and no hardware bug was found. Slow wires found six faults in programs, now repaired. The owner asked to put the work on `main` at 21:30 UTC, before the checks were done. They ran afterwards: the sealed list is complete again with 37 of 37, 20 of the 21 drawn protocols that were attacked again are green and `lfast` fails as before, the long proofs of `i2c_break` pass, and the second reader's tests on the netlist are 366 of 366. The two tests of `i2c_break` that nobody had looked at were FV-85. The full `check` is green on `main` (run 52870266817, commit `a50d690e`). The boards have not run the repaired programs ([which results that concerns](../fpga/acorn/README.md#programs-that-changed-after-these-runs)).

**Linux pings the frozen chip over a real cable, 2026-12-30 (D-82).** No change to `hw/` or `src/`, and no hardware bug was found. On a borrowed Arty the chip talks to the board's Ethernet PHY. `mdio_sta`, a program of the sealed list, sets the PHY up, and two new programs answer ARP and ping over MII: 2,000 of 2,000 pings in the run that counts, by rules that were pushed first ([fpga/arty](../fpga/arty/README.md)). One board only, because no other one was free. The first tries showed a fault in the build for the board, not in the chip: a pin that was left open sometimes gave the PHY a wrong address. The first of its two sessions also wrote [release.sh](../scripts/release.sh), which makes the files for Zenodo from the final tag, and repaired the ping demo, whose `ping` as root accepted wrong checksums. The owner had it added to the write-up and the README on the same day. The website names it too, and the form does not yet.

**The write-up is approved, and no decision is provisional, 2026-12-29.** No change to `hw/` or `src/`. The owner read the [write-up](writeup.md) and approved it, and accepted D-57, D-58, D-60 to D-62 and D-69 to D-71. Older entries of this page still call them provisional. Open for the owner: the voice and the video, the seven reports for sigrok, the final tag, the second version at Zenodo and the form ([TODO.md](TODO.md)).

**Version 1.0 is at Zenodo, 2026-12-30 UTC (D-81).** The owner published [the record](https://zenodo.org/records/25703353). A session read it afterwards: both DOIs open it, the SHA-256 of the layout is the one that GitHub had recorded, and the other files are the ones that were prepared. The badges and [CITATION.cff](../CITATION.cff) have the DOI of all versions now. The owner then corrected the license to Apache 2.0 alone, added six related works and formatted the description, and the session read the record again. Nothing is open there until the submitted version.

**The missing numbers and Zenodo, 2026-12-29 (D-80, D-81).** No change to `hw/` or `src/`, and no new measurement. The [write-up](writeup.md) has 2,898 words and names the 11,759 runs on five boards in its opening. A table in section 4 splits them: 9,925 replays inside the FPGA and 1,834 live tests. The [full version](writeup-full.md) has every number of the short one. [CITATION.cff](../CITATION.cff) is new. The tag `zenodo-v1` marks what goes to Zenodo as version 1.0, and the owner publishes it by hand.

**The write-up rebuilt around flexibility, 2026-12-29 (D-79).** No change to `hw/` or `src/`, and no new measurement. The [write-up](writeup.md), its [full version](writeup-full.md) and the [form](submission-form.md) open with the 37 protocols, then the debugger. `CLAUDE.md` and `AGENTS.md` begin with STATS, the results by the criteria of the judges. Two rounds of three AI readers and two auditors checked the text ([first-look.md](first-look.md#a-tenth-round-flexibility-first)). The owner read the new text later that day and approved it.

**The boards in the opening pages, 2026-12-29.** The owner asked for it: the README, both write-ups, the form, the questions and the website now say that no FPGA board was at hand, so five were borrowed. They give the number of recorded runs, 11,759, which `fpga/acorn/results.py` counts and splits by kind.

**Learning over real wires, 2026-12-29 (D-78).** No change to `hw/` or `src/`, and no hardware bug was found. A Raspberry Pi invents protocols from a public random number and plays them on a wire, and the frozen design on an FPGA board has to learn them. 859 of 1,000 passed on five boards, by rules that were pushed 36 minutes before the number. The simulation learns 864 of the same ones, and 994 end the same way. The six others were looked at afterwards: two heard other frames, and four were learned in every later run. For three of the four the likely cause is the host's fast JTAG read, which gives a wrong word about once in a million on that board. The count stays.

**On real FPGA boards, 2026-12-28 (D-77).** No change to `hw/` or `src/`, and no hardware bug was found. The frozen Verilog runs at 60 MHz on borrowed Artix-7 boards, each with a Raspberry Pi at the other end of four wires. Nine of Linux's own drivers and GDB work with it, five boards repeated 1,505 recordings with no clock different, and GDB went from a byte on the wire to the right line of C in a Linux process for 942 of 1,000 bytes. The misses came from one limit of `i2c_break`, which kept one register position for the whole bus. With `wirebreak.positions` it keeps one for each device, and a second run with new programs, under a rule pushed first, got all 1,000. That program is proved not to damage a legal bus either (`prove.py --long --positions`). Which byte stops is proved for the program without the table, and tested with it. One live run of seven failed ten tests on one board, where Linux did not hand over the pins. All boards were given back the same evening. One fault in firmware was found and fixed (FV-84 in `i2c_target`), and the eight protocols that use its test were scored again. All results, also the bad ones, are in [fpga/acorn](../fpga/acorn/README.md). Two tests were added after the first results, each with a rule pushed before the run that counts: `pymodbus` and `ir-ctl` against programs of the sealed list, and the flash memory of the cards. That memory is the first real part the chip has met. It was read right on all five boards.

**A short README, 2026-12-28 (D-76).** No change to `hw/` or `src/`. The [README](../README.md) has two sections, and what it left out is in the write-up and the pages it links. The commands to install and run are in [running.md](running.md). The YouTube button opens the film of 52 seconds until the video is up.

**Learning a protocol from the wire, 2026-12-28 (D-72).** No change to `hw/` or `src/`, and no hardware bug was found. The chip records the edges of an unknown line, software on the host writes a data sheet, and the chip speaks the protocol. 875 of 1,000 random protocols pass, by rules that were pushed before the number ([learning/README.md](learning/README.md)). It is in both versions of the write-up, right after the random protocols, and not in the opening. Since the afternoon it is also in the README and in the answers for the [form](submission-form.md).

**A shorter write-up, 2026-12-27 (D-75).** No change to `hw/` or `src/`. The [write-up](writeup.md) is half as long, and the longer one is behind it as the [full version](writeup-full.md). Every number in the short one is also in the long one, compared by a script. No reader from outside the session has seen it yet.

**What went wrong, in the write-up, 2026-12-27 (D-73).** No change to `hw/` or `src/`. The [write-up](writeup.md) has the problems behind six decisions, Hardcaml, the first day with a chip, and a table of contents in one line. The [form](submission-form.md) follows it. Three more AI readers read it ([first-look.md](first-look.md#a-ninth-round-the-problems-behind-the-decisions)).

**Bugs that others made, 2026-12-27 (D-69, D-71).** No change to `hw/` or `src/`. [demos/real-bugs](../demos/real-bugs/README.md) runs 20 driver bugs that Zephyr had already fixed, and two from RIOT. 18 of the 20 send a wrong byte. The strict score is 6 of 18, and in 14 of 18 some line of the call stack is in the repaired code. A second session ran three of them again and compared the lines with the fixes at Zephyr. The website lets a visitor guess the line for three.

**The first minute, 2026-12-27 (D-70).** No change to `hw/` or `src/`. The opening is also a film of 52 seconds without sound, drawn from the recording of the website ([minute.js](../demos/video/film/minute.js)). The website was tested in Firefox and WebKit for the first time: four faults were found in Safari's engine and one in the menu on a phone, and all are fixed. The [write-up](writeup.md) changed after three more readers.

**What each count leaves out, 2026-12-27.** No change to `hw/` or `src/`. Three more readers followed every link and read the script behind each number ([first-look.md](first-look.md#a-seventh-round-what-the-counts-leave-out)). They found no false pass, but one recording that a script had repaired, nine that contain no message, and claims about PIO that were unfair. The pages now count without them. sigrok reads the pins in 280 of the 830 chip tests, and not in "most". DCF77 ran at its real rate: two minutes of the signal took almost three hours ([real-rate.md](real-rate.md)). The website says what is inside the chip, and [questions.md](questions.md) answers what a hardware engineer asks first.

**A reader against the evidence, and slow protocols at their real rate, 2026-12-27.** No change to `hw/` or `src/`. A reader compared the README and the write-up with every page that they link to ([first-look.md](first-look.md#a-fourth-round-after-the-second-judge-came-in)). The largest gap: slow protocols of the sealed list were tested faster than in life, and only the evidence page said so. Now both pages say it, and all 23 of them have run once at their real rate, for sigrok and for the chip ([real-rate.md](real-rate.md), workflow `real-rate`). Other corrections: the area of the chip in [judge/](../judge/README.md) includes its memory, the driver of Zephyr runs on a stand-in for its kernel, and the evidence page shows the full check.

**A second judge, a virtual board, an FPGA build and speed limits from code, 2026-12-27 (D-63 to D-66).** No change to `hw/` or `src/`, and no hardware bug was found. [judge/](../judge/README.md) builds circuits from the data sheets of the random protocols, and they agree with the chip on all 927 that have a program. A [second random number](../judge/second-number/README.md) gave 938 of 1,000. [board/](../board/README.md) runs the first power-up in the real MicroPython on an emulated RP2040. [fpga/](../fpga/README.md) builds for a ULX3S, and nobody has loaded it. [speed](../tools/chameleon/speed/README.md) reads a program's speed limit from its code, and corrected two rows of [rates.md](rates.md).

**Recordings of real devices, 2026-12-27 (D-62).** No change to `hw/` or `src/`. `test/recordings/run.py` plays 416 public recordings into the chip's pins, and in 373 of the 407 with a message the chip hears every one that sigrok hears ([recordings.md](recordings.md)). Six programs failed that had passed every test: `usb_power_delivery`, `qi`, `dmx512`, `signature`, `ook` and `i2c_target`. All are fixed, each with a test that fails before the fix. `eeprom24xx` had the last fault too. `spdif_rx` changed for `flexray`. Then 30 of the recordings were played again with edges that are a little off, and `ir_nec` and `em4100` got more margin (FV-82, FV-83). All of these are scored again, at RTL and on the netlist. The website plays five of them (**Listen to real devices**), and `playground/test_devices.mjs` compares the words with the RTL's.

**The write-up after two rounds of readers, and the faults of the judge, 2026-12-27 (D-60, D-61).** No change to `hw/` or `src/`.

- **[Write-up](writeup.md) and README** changed after six AI readers who saw nothing but the page ([what they said](first-look.md#two-more-rounds-2026-12-27)).
- **Faults in seven of sigrok's decoders** are shown from the documents of the parts ([decoder-faults.md](decoder-faults.md)), and `scripts/decoder_faults.py` repeats it. Reports are drafted. Nobody has sent one.
- **Five more programs against the makers' own documents** ([standards.md](standards.md)): one fault, FV-75 in `ir_nec`, fixed, and the program is scored again.

**A new opening, 2026-12-26 (D-59).** No change to `hw/` or `src/`. Every page starts with the wrong byte and the line of code behind it, with a thermostat that is explained first. The film's first scene follows the new text.

**The engine proof, and wrong bytes for real drivers, 2026-12-26.** No change to `hw/` or `src/`.

- **Every instruction, from every state:** `formal/isa` proves the RTL's engine block against `isa.md`, with no limit on time ([README](../formal/isa/README.md), [explainer 25](explainers/25-the-engine-proof.md)). The reference was pushed before the RTL was opened (`018726d` on the branch `proof-engine`, which stays as it is). 155 of 160 planted faults are rejected, and the other 5 change nothing that a program sees.
- **Two harmless differences in the frozen chip, B-04 and B-05.** Both need a program word that is replaced under a waiting or faulted engine. Both stay, as B-03 does, and `isa.md` names them (D-60).
- **The gap under `i2c_break` is closed for the engine:** the C++ engine of the bus search is proved to agree with the same reference ([formal/isa/cpp](../formal/isa/cpp/README.md)). The bus around it stays a model. This proof needs KLEE and is run by hand, not in CI.
- **Wrong bytes:** `demos/wrong-bytes` runs eight Zephyr sensor drivers, unchanged, with one byte of the sensor changed by the chip in each run ([table](../demos/wrong-bytes/README.md)). No one outside was contacted. Decision open: whether to report the two findings to Zephyr.

**SystemVerilog testbench and new pages, 2026-12-26 (D-58).** No change to `hw/` or `src/`.

- **Testbench:** 2,000 random rounds, 229,310 bytes and words compared, none wrong, no bus rule broken, 18 of 18 planted faults noticed ([run 52032013547](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52032013547)).
- **README and write-up:** rewritten. The write-up is a story from the wire to the layout. The rendered pages were measured at GitHub's width on a desktop: the last line of each paragraph fills at least two thirds.

**A translator, 2026-12-26 (D-57).** No change to `hw/` or `src/`. The chip hears one protocol and says its bits in another, without the host. Rules and code were pushed at 22:07 UTC (`1da2e5e`), the number appeared at 22:24 UTC.

- **Result:** 471 of 500 random pairs pass at RTL, 0 fail, 29 are refused ([run 52015758198](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52015758198)). The control was noticed 95 times of 95. Ten translations between real protocols pass, read by sigrok.
- **Website:** the section **Let two protocols talk**, checked word for word against the Python version.

**Random protocols, 2026-12-26 (D-56).** No change to `hw/` or `src/`. Rules, draw, compiler and judge were pushed at 20:06 UTC (`379a16e`), the number appeared at 20:24 UTC.

- **Result:** 927 of 1,000 pass at RTL, 0 fail, 73 are refused as too fast ([run 52001653000](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52001653000)). The control was noticed 191 times of 191. sigrok reads ten real protocols from the same compiler. Ten more rounds of each, 9,270 in all, found no failure ([run 52005777444](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52005777444)). Ten of the random ones also pass on the routed netlist ([run 52004404242](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52004404242)).
- **Website:** the section **Invent a protocol** makes a protocol from any words, and the chip in the page speaks it.
- **Pages:** [random-protocols](random-protocols/README.md), [explainer 24](explainers/24-random-protocols.md), a seventh number on the README, two paragraphs in section 2 of the write-up.

**Code we did not write, 2026-12-26.** No change to `hw/` or `src/`. A second session answered the doubt "you wrote the program it debugs", and this one reviewed and merged its branch.

- **Zephyr:** `demos/wire-to-code` also runs on Zephyr's I2C driver, unchanged. The website opens with that run, and a visitor can choose any byte.
- **Random programs:** 100 C programs from a seed, 3,358 of 3,364 bytes traced to the right line. The six misses are calls that the compiler had turned into jumps.
- **Second tests** for 18 of the 19 drawn signal formats ([second-tests.md](draw/second-tests.md)): seven faults in programs, all fixed. The changed programs are scored again. The count of firmware faults is now 68, 66 of them fixed.
- **The write-up is the Markdown file in this repository.** The README links it first and has a table for judges. The post on the owner's site is a copy. It is half as long since 2026-12-26 (2,800 words, five pictures) and is told from the missing lab to the chip.
- **The video is one animated film** (`demos/video/film`), drawn from recorded data and timed to the spoken sentences. Eight sections, 4:30 with a computer voice. The owner's voice is missing.
- **Counts:** 817 chip tests in the full check of `ce9abd6`, 456 on every push, 122.9 million random clocks. `docs/evidence.md` now lists the random programs.
- **Trial of the `gds` workflow** on `4caedde`: layout, precheck and gate-level tests green with LibreLane 3.1.0 ([run 51891048090](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51891048090)).

**A headline about flexibility, 2026-12-25, late (D-55).** No change to `hw/` or `src/`. README, form, write-up, video script (3:17) and the GitHub description lead with the 37 protocols after the freeze. The first picture shows the wrong byte and the line of C that wrote it. A second session works on `cloud/show` (an I2C driver from outside, the website's opening, a random test of the call stacks). A trial of the `gds` workflow runs on `4caedde` ([run 51891048090](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51891048090)).

**The public draw, 2026-12-25 (D-54).** No change to `hw/` or `src/`. 75 more protocols, built and scored by a session in the cloud and reviewed before the merge: the beacon value read again from drand, the order derived again, the scores read again from GitHub, and no program older than the draw.

- **Result:** 16 of 19 new signal formats, 55 of 56 command sets ([draw/README.md](draw/README.md)).
- **Faults:** attack runs broke three programs and the data sheets five more. All fixed and scored again. No hardware bug.
- **Open:** the MCS-48 memory role has no margin at the end of a read. Ten older programs were then compared with documents too (2026-12-26): two faults, in USB Power Delivery (FV-60) and POCSAG (FV-61), both fixed. The second tests of the two run at RTL only. For I2S no document could be opened.

**A simpler opening, 2026-12-25, night (D-53).** No change to `hw/` or `src/`. README, write-up, website and form open with the thermostat, then three claims. The README shows three demos and folds the other six. The video script follows the same order, with two drawn cards for the problem.

**From the wire to the code, 2026-12-25 (D-52).** No change to `hw/` or `src/`.

- **New demo, [demos/wire-to-code](../demos/wire-to-code/README.md).** One chip on the I2C bus and on the JTAG port of a Hazard3 microcontroller. GDB goes from a wrong byte on the bus to the line of C that wrote it. Two controls: a repaired program, and a run in which the chip does not hold the bus.
- **Shared parts.** The device models and the JTAG link of the older demos moved to `demos/breakpoints/devices.h` and `demos/jtag-gdb/link.h`, the RISC-V core to `demos/jtag-gdb/rtl/hazard3_soc.v`.
- **Pin delays.** [pin-delay.md](pin-delay.md) says what a slow or lopsided input pin costs each receiver, what firmware can still change on the chip, and how to measure it. The search for 10BASE-T now takes a difference between rising and falling edges.
- **Figure and video.** The write-up shows the held clock and both call stacks (`docs/images/wire-to-code.svg`, drawn from a recorded run). The new session is in section 1 of the video script.
- **For the owner:** read the video script before the voice is recorded.

**A night of proofs and random runs, 2026-12-25.** No change to `hw/` or `src/`.

- **Two faults of `usb_break` fixed.** FV-58: a packet sent too early after a damaged report. FV-59: with two report endpoints polled at different rates, one was never served. A search over all states found the second one, and it now closes. 561 words.
- **The golden model had one more error (V-54),** a timed `wait flag consume` that times out in the clock of a host write. Two of eight new lockstep seeds showed it. The RTL was right, and no program uses the form.
- **The breakpoint programs run in lockstep** on the RTL and the model, also every night.
- **Proved:** `uart_break`, the lane on streams of any length, and the I2C breakpoints at every bus timing ([formal/proofs.md](../formal/proofs.md)). A session on another account wrote the proofs. This one tested them with random changes to the programs, closed six gaps in the serial proof, and merged them.
- **The tests were tested too.** 161 random changes to `usb_break` found three faults that no chip test would have seen. Two new tests see them. The program was right.
- **The layout was made a second time** and is the same, apart from date stamps ([netlist-checks.md](netlist-checks.md)). 104 of 104 tests pass on it with slow-corner delays.
- **One layout warning had no explanation:** 12,859 power grid violations. The flow checks the grid before its stripes are finished. On the final layout nothing is unconnected ([layout-margin.md](layout-margin.md)).
- **Open:** SETUP, IN and OUT requests in one run of the USB search. Any two of them are done (32 to 64 million states). All three need more than 15 GB of memory.

**A skeptical review, 2026-12-24, late night.** No change to `hw/` or `src/`.

- **Program editor and 37 live replays** are merged and linked from the README, write-up and form.
- **A timing proof** of the 10BASE-T receiver ([formal/timing](../formal/timing/README.md)). It corrected the margin page.
- **Every layout warning is explained** ([layout-margin.md](layout-margin.md)). "60 MHz in all corners" now says that the wires are nominal.
- **Bad wires for all three breakpoint programs and for the host's link** ([bad-wires.md](bad-wires.md)). The noise found nothing, the runs without noise found three faults of `usb_break`: FV-55 to FV-57, all fixed.
- **For the owner to know:** the host's SPI has no filter and no checksum, and one spike on SCK can turn a read into a write of zeros. The chip does what its specification says, so this is a limit and not a bug. [host-interface.md](host-interface.md) has the rule for hosts.
- **The I2C breakpoint program is proved** harmless to a legal bus on clean wires, and USB, CAN and UART receive have exact timing limits ([formal/proofs.md](../formal/proofs.md), [explainer 21](explainers/21-proving-the-breakpoints.md)). A session on another account wrote the proofs; this one reviewed them with random damage to the program and merged them.
- **Cleaned up:** the README is rewritten and about a quarter shorter, and 24 finished branches are deleted ([HANDOFF.md](HANDOFF.md) lists what is left).

**The opening is rewritten, 2026-12-24, night (D-51).** No change to `hw/` or `src/`.

- **The write-up, README, form answers and video script** open with the monitor run, then going back to a write. The write-up has a short part on older work.
- **A recording of the monitor run** is at the top of the README (`scripts/video/render.sh h5 readme`). It passed its 8 checks while it was recorded.
- **The evidence page has a row for `reverse-continue`.** CI ran that scene before, but the page did not show it.
- **Open:** the voice for the video, from the new script. The post on the owner's site has to be built again from the write-up.

**The submission form is posted, and its answers are drafted, 2026-12-24, night.** [submission-form.md](submission-form.md) has every question with an answer to paste. No change to `hw/` or `src/`. Open: the owner's fields, and the version to judge. The page has placeholders for it until the work is done; a `harden-*` tag on the final commit then starts the `gds` run that the form asks for. The datasheet page now names the right chip ID, `0x43480002`.

**Second judges for the sealed list, and three more faults fixed, 2026-12-24, evening.** No change to `hw/` or `src/`.

- **Eight sealed protocols have a judge besides sigrok**: the Linux kernel's infrared decoders, pymodbus, python-dali, rtl_433 and multimon-ng ([second-judges.md](second-judges.md)). Eleven slow protocols ran once at their real rate ([real-rate.md](real-rate.md)). A session in a cloud container did this on a branch, and another reviewed and merged it.
- **Three faults, all fixed**: a Modbus answer that could come too early (FV-52), two DALI gears that could pass for one (FV-53), and a TLC5620 frame that got lost next to an LDAC edge (FV-54). The three programs are on the sealed list, so they were scored again. A second session tested the TLC5620 fix against its own model.
- **The firmware tests were tested**: of 330 one-word changes in the programs they noticed 247. New tests close the 18 holes that this showed, and 4 more from a second sample ([mutation-firmware.md](mutation-firmware.md)).
- **Three new programs** outside the list: `pocsag`, `ax25` and `ook_sensor`, transmit only.
- **The full check passes** with 631 of 631 chip tests and 45 of 45 formal tasks ([run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51693096404)).

**Five programs against their documents, and long GDB sessions on every bench, 2026-12-24.** No change to `hw/` or `src/`.

- **Five sealed programs were compared with a document for the first time**: `cec`, `onewire_link`, `tdm_audio`, `sdcard_sd` and `dsi` ([standards.md](standards.md)). One had a fault: 1-Wire in overdrive gave a device too little time to recover (FV-51, fixed). `caliper` has no document. The TDM controller passes against a codec with the worst timing of two data sheets.
- **The two wrong dividers** in the READMEs of `modbus` and `ir_nec` are corrected. The three changed sealed programs were scored again.
- **Stock GDB was driven by script on the I2C, serial and USB benches**, with Linux on the wires: Ctrl-C twice in 10 ms, false conditions, trips to the past, a second edit, `detach`, `quit`, `kill -9` and coming back. All 27, 27 and 26 checks passed. The recorded wires show no byte lost, doubled or changed, except the edited ones. No fault in the GDB server.
- **The history of a bus is tested at its real size**, 65,536 bytes, through the GDB server.
- **The owner accepted all open decisions**: D-27, D-37, D-38 and D-40 to D-49. The lane details of the spec are confirmed too (D-50). None is provisional any more; older entries of this page still say so.
- **The write-up describes the layout of LibreLane 3.1.0** (D-49). On this layout the netlist is proved equal to the RTL, 207 of 207 chip tests pass without delays and 99 of 99 with the delays of the slow corner ([netlist-checks.md](netlist-checks.md)).
- **The full check passes** with 580 of 580 chip tests and 45 of 45 formal tasks ([run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51639959522)).

**GDB runs a bus backwards, 2026-12-23, night.** No change to `hw/` or `src/`.

- **`reverse-continue` and `reverse-stepi` work on the I2C, serial and USB benches** (D-48, provisional). A session in a cloud container built it, with a page on [adding a protocol](adding-a-protocol.md), one on the [standards behind the 37 programs](standards.md) and [explainer 20](explainers/20-going-back-on-a-wire.md).
- **`i2c_break` has three more fixes** (FV-47 to FV-49) and 230 words. The last one: a STOP or START in the ninth clock of a byte that nobody acknowledged was missed.
- **`uart_break` has a third reader and one more fix** (FV-50): a breakpoint set while the receiver holds the line now stops the byte that waits.
- **The timing simulation of `usb_break` failed because of its test**, which wanted both lines of a cable to change in the same picosecond. The test now looks 3 ns later, and each test has its own CI job.
- **A stranger followed the README on a clean machine.** The quickstart and the first block of "Run It" work as printed. Eleven corrections are in. The main one: loads, stores and the second CRC setting were specified before the sealed list was hashed, but their RTL was committed after it, and 19 of the 37 programs use loads or stores. The README, the write-up and the evidence page now say so.
- **The first gate-level run of all 182 base tests** failed in two tests, both because of the bench: a gap was measured with only one frame, and all output pins were read when only two mattered, while MISO showed the next word of memory, which nobody had written. Both pass on the netlist now.
- **The serial demo waits for the text behind a stop.** On a busy machine GDB's condition looked at the r before the m had arrived, and `rm -rf` went through.
- **Three fresh judges read the repository.** Their corrections are in: 6 sealed programs were written with the document open, not 10; the README's third number is now 522 of 527 by tests; and "Run It" works on a plain Ubuntu.
- **A claim was wrong again.** The `demos` workflow failed once in `SCENE=patience`: Linux gave up on a held read, asked again, and got the changed byte. The judge and the pages said that the change is always lost. What such a read returns is a matter of timing, with the old program and the new one, so the judge shows it and no longer judges it.
- **The video shows it too.** 16 more seconds in section 3 of the script (`reverse.webm`), about 4 minutes 10 seconds in all.
- **The timing simulation had never run `usb_break`.** `scripts/sdf_sim.sh` did not copy the folder with its USB host. Fixed, and the `netlist checks` workflow can now run a part of the tests.
- **Two faults in the GDB server of the breakpoint demos, fixed.** Neither is in the chip or in the programs. (1) GDB sends a packet again when the acknowledgement takes more than two seconds, as on a busy machine. The server answered both copies, so later answers were one too late, or a second `continue` let a stopped byte go. That is how the serial demo failed once. With a real GDB and each packet or answer delayed in turn, 61 of 144 sessions went wrong before the fix and none after it. (2) A byte that stopped just as GDB went on was reported although no watchpoint wanted it. That is how `SCENE=monitor` failed once in CI. Both have a test in `tools/tests/test_reverse.py`.
- **Slow-corner delays pass** for 99 of 99 chip tests, the three breakpoint programs included ([run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51522737282)), and the full check passes with 578 chip tests ([run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51562834877)). The counts in the README, the write-up and the pages are refreshed.
- **Tiny Tapeout moved to LibreLane 3.1.0.** The same sources now give one cell fewer and +0.890 ns in place of +0.897 ns, with clean checks. The final `gds` run will use it, so the layout numbers in the write-up need one more look then.
- **Gate level passes** for all 182 base tests ([run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51534949617)). Open: the owner's items.
- **A stranger typed at the GDB prompt,** by hand and in 436 random sessions with a real GDB (`tools/fuzz_gdb.py`). No byte on the wires was wrong. Four faults in the GDB server and in `play.py` are fixed: two quick Ctrl-C ended the session, a Ctrl-C was lost while GDB passed over a condition, `continue` from the past could let the live byte go, and `signal SIGINT` left a dead session. The README of the demo now says what GDB cannot do here. The chip and its programs did not change.

**A second reader for the USB breakpoints, 2026-12-23, evening.** No change to `hw/` or `src/`.

- **Six faults in `programs/usb_break`, FV-37 to FV-42, all fixed** ([findings](firmware-verification.md)). Three let something from before a bus reset come out after it. One made the computer wait for ever on a dead device. One stopped all traffic when the two lines of the cable change 30 ns apart, which they do on a real one.
- **19 tests** in `test/test_cross_usb_break_chip.py`. They fail on the old program and on eight programs damaged on purpose.
- **The USB receiver and the keyboard firmware had the same fault.** Lines that change 15 ns apart, as on a real cable, cut their packets. FV-43 to FV-45 are fixed and tested, and Linux accepts the new keyboard firmware. `usb_ls_rx` now works up to 3.00 Mbit/s instead of 3.53.
- **The two USB senders of the library held the line too long** (FV-46). A test beside the Linux demo had shown it, but no regular check ran that test. Now `check.sh` does.
- **Gate level.** All six first tests of `usb_break` pass on the frozen netlist ([run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51479356760)). The run for FV-43 to FV-46 on `1764241` had not finished at the end of the session ([run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51483689897)).

**The I2C and serial breakpoints have a second reader, 2026-12-23, evening.** No change to `hw/` or `src/`.

- **30 blind tests found four faults, and a fifth turned up during the fixes** (FV-32 to FV-36, [findings](firmware-verification.md)). All are fixed. `i2c_break` now has 218 words, `uart_break` 98.
- **Claims corrected.** The proof of the chip outside the core has two exceptions, the classes of the 130 decoders were assigned by an AI session, and one change alone made the layout route. The write-up, README and [verification.md](verification.md) now say so.
- **The write-up explains the architecture right after the breakpoints.**
- **Open.** The owner's items.

**Breakpoints in a USB cable, new README, 2026-12-23, afternoon.** No change to `hw/` or `src/`.

- **USB breakpoints work (D-47, provisional).** `programs/usb_break` (440 words, three engines, both lanes), six chip tests, host helpers, `demos/usb-break` with Linux and stock GDB, and a job in the `demos` workflow. All 13 checks of the judge pass. The keyboard is QEMU's own, in a second QEMU, and Linux finds it behind the chip.
- **Random traffic found three faults** that the directed tests had missed. They are fixed ([findings](firmware-verification.md)).
- **A stop that is too long can do harm.** The `demos` workflow failed twice in `SCENE=patience`. Linux had given up on the held read, and its retry ran into the end of the old byte: it read 3.5 degrees and logged nothing. The pages said that it always gets the old value. They now say what happened, and the judge checks what holds: the change is lost, and every later read is right.
- **README.** Rewritten, with the labelled floorplan. The repository has a new description.
- **Gate level.** The six chip tests of `usb_break` pass on the routed netlist ([run 51449450682](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51449450682)).
- **Open.** A second reader for the three breakpoint programs, and the owner's items from the entry below.

**Every program except the two breakpoint ones has a second reader, 2026-12-23, noon.** No change to `hw/` or `src/`.

- **The last nine sealed programs were tested again** by a session that had not opened them: 44 tests in nine modules. `mdio`, `sdq`, `swim` and `dali` are clean. Five others had one fault each, FV-22 to FV-26, all fixed ([findings](firmware-verification.md)). The changed programs are scored again: 37 of 37 ([prereg.md](prereg.md) section 6).
- **The keyboard of the Linux demo has a second reader too.** Eleven tests with a host that loses ACKs, gives up and resets. Five faults, FV-27 to FV-31, all fixed. Linux accepts the new firmware as it accepted the old.
- **Each breakpoint program has a random test.** It predicts every stop and every byte. No fault found, at RTL or on the routed netlist ([run 51390096244](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51390096244)). A second reader is still missing.
- **The GDB server of the demos survives bad input.** A broken packet or an address outside the bus used to leave the bus frozen. So did a GDB that left just as a breakpoint hit.
- **The digital bench has one command.** `scripts/bench.py` lists the eight setups, runs them and keeps a record of each run. [bench.md](bench.md) has the wiring, says who wrote each part, and what a simulation does not show.
- **The serial gate-level job of `gds` ran out of time.** On `33ceae3` the layout and the precheck passed, and GitHub stopped the tests after 6 hours, at 69 of 195, with no failure up to there. The job now runs the modules of the frozen commit, which took 2 hours on 2026-12-22. The `gate level` workflow runs the later ones, one job per test.
- **Open.** The owner's voice for the video, a second reader for the two breakpoint programs, the rulings on the provisional decisions, and a last `gds` run on the final commit.
- **`check` was red from `391910d` to `33ceae3`:** the lane matrix figure had not been redrawn after `uart_break`. The rest of those runs passed. Fixed in `6099c39`.

**Breakpoints on a serial line, scores renewed, 2026-12-23, morning.** No change to `hw/` or `src/`.

- **All 37 sealed protocols pass again** at RTL and gate level, with the ten faults fixed ([prereg.md](prereg.md) section 6, runs 51311389172 and 51311391604).
- **Serial breakpoints work (D-45, provisional).** `programs/uart_break`, six chip tests, host helpers, `demos/serial-break` with two Linux guests and stock GDB, a job in the `demos` workflow and a figure. One test holds an I2C bus and a serial line at once.
- **An I2C run with no model of ours on the bus (D-46, provisional).** GDB renames QEMU's monitor to `GDB was here` while Linux bit-bangs the bus. A second run measures the limit: after a stop of 2.5 s Linux has asked again, and the change is lost without an error.
- **The page and the video** show a serial command that stops and changes on the chip in the browser (`playground/serial.mjs`).
- **Gate level:** the six chip tests of `uart_break` pass on the routed netlist (run 51321712639).
- **The simulated board** now has a serial line next to the I2C buses. Its two UARTs run 1 % fast and 1 % slow. Both demos share the board, the GDB stub and the setup script.

**Browser breakpoints, bad wires, video tools, shorter README, 2026-12-23, night.** No change to `hw/`, `src/` or any firmware.

- **Playground.** A visitor can stop the I2C bus and change the byte on the chip in the page. The chip there now comes from `playground/js_backend.ml`, a Hardcaml backend that prints JavaScript. A run that took 13 to 16 seconds takes about one. A fuzzer compares it with Cyclesim on 500 random circuits in CI.
- **Figures page.** Four sections in the look of the site. A new figure without a place there fails the build.
- **Bad wires.** `demos/breakpoints/wires.py` puts slow edges, noise and spikes on the bus of the breakpoint demo ([bad-wires.md](bad-wires.md)). The demo ran with the glitch filter off and failed there. It now uses 8 clocks and passes. The `demos` workflow repeats the check.
- **Video.** Every shot is rendered and `scripts/video/assemble.py` cuts them to the voice, with captions. A test with a computer voice gives 4:03. The owner's recording is missing.
- **README.** 960 words instead of 1,800, and it opens with the recorded breakpoint.
- **Is it unique?** A code search over 286 public entries found no other breakpoint on a bus. Private entries are not visible, so repeat it before submission.
- **Open.** Of the digital bench ([TODO.md](TODO.md) section 2), the wiring file, the outside device models and separate clocks are missing.

**As of 2026-12-22, late night: the ten open faults are fixed (FV-12 to FV-21).** Eight sealed-list programs changed: `tdm_audio`, `t55xx`, `wiegand`, `dmx512`, `tlc5620`, `lin`, `modbus`, `em4305`. No change to `hw/` or `src/`.

- Every rule was checked against its source where one could be had ([firmware-verification.md](firmware-verification.md), third round). The EM4305 reader now stops the field for 23 periods in a 0, as its data sheet recommends.
- The ten tests pass without `expect_fail`. Five tests were added: 105 second tests now, next to the 303 chip tests.
- The first tests of `t55xx` and `em4305` changed with the programs: the new gap and field times, and sigrok's shortest write gap for `t55xx` set to the 8 of the data sheet.
- The change voids the pass of these eight until CI has run both levels again. The current count is in [prereg.md](prereg.md) section 6.

**Breakpoints on a live bus work (H5, D-44, provisional), 2026-12-22, night.** Stock GDB freezes an I2C read between a Linux guest and a sensor model on the RTL, changes 21 to 91 and continues; Linux reports 91 and no error, and sigrok sees 21 on one side of the chip and 91 on the other. Program, four chip tests, demo, CI job and [explainer 18](explainers/18-breakpoints-for-wires.md) are in. The four chip tests also pass at gate level (run 51270137110). The write-up is rewritten around the demo (3,500 words, from 6,800; detail in [protocols.md](protocols.md), [verification.md](verification.md) and [limitations.md](limitations.md)) and waits for the owner's reading. The video script opens with the demo. The [playground](https://vigneshnagarajan.me/Chameleon-ASIC/) opens with the recorded run. Open: a second reader's tests, the blog post and the video. The ten faults are in a parallel session. No change to `hw/` or `src/`.

**Final to-do, 2026-12-22, night.** What is left until submission is in [TODO.md](TODO.md): a headline demo (breakpoints on a live bus), a simulated bench, a shorter write-up, the website and the video. No code changed in this session.

**Sealed list, opened 2026-12-22.** The hash matches, the order re-derives from the salt and the classes cover all 130 decoders. The 37 protocols are attempted in list order. The current count is in [prereg.md](prereg.md) section 6, written by `scripts/blind_score.py` from CI results. No change to `hw/` or `src/`.

**As of 2026-12-22, evening: the sealed list is done (gate G8).** What is left is in [HANDOFF.md](HANDOFF.md).

- **37 of 37 sealed protocols pass** at RTL and gate level, in firmware only, scored by `scripts/blind_score.py` from runs [51175648629](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51175648629) and [51175648632](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51175648632) on `e3ccb99`. The target was 20. None failed, none is unfinished.
- **How.** Nine sessions side by side, numbers dealt in list order (D-43, provisional). One worker did its third number before its second.
- **Honest limits.** 6 of the 37 were written with the document open ([standards.md](standards.md)). Most slow protocols were tested above their real rate.
- **Cross tests.** Afterwards the worker sessions tested 28 of the 37 a second time, from the READMEs and their own sources, without opening the firmware: 100 more tests, 10 open faults ([findings](firmware-verification.md)).
- **CI.** The `test` workflow runs on four runners, about 16 minutes for all 299 tests.

**As of 2026-12-22, afternoon: evidence deepened after the freeze.** No change to `hw/` or `src/` since `rtl-freeze-2`.

- **H4.** Linux pings the chip over 10BASE-T (`demos/ping`, D-41). The CAN node in firmware receives, acknowledges and arbitrates.
- **The chip outside the core is proved.** `formal/shell` holds the host SPI, register map and crossbar to `host-interface.md` for all time, with no assumption about the host. `formal/split` ties that build to the committed Verilog. It found bug B-03 (reserved offsets 8 to 15 read `HOST_STATUS`), which stays (D-42, provisional).
- **Mutation outside the core.** All 527 single-operator changes were run through the chip tests, without sampling. The first pass missed 30; four new host tests catch 25 of them, so 522 of 527 are killed. A host that keeps to the spec cannot see the other 5 ([mutation-chip.md](mutation-chip.md)).
- **Second firmware check.** 11 findings, 9 fixed (below).
- **Power.** Static IR drop estimated from the final layout ([ir-drop.md](ir-drop.md)).
- **Waiting on the owner.** `list.txt` and `make_list.py` from the sealed folder, attached to the session that waits for them (it did not touch `hw/`). The voiceover (`demos/video/SCRIPT.md`). Review of the write-up and of the provisional decisions D-37, D-38, D-40, D-41 and D-42.
- **Next.** Open the list as `docs/prereg.md` says, then attempt the 37 protocols in order, each with a chip test at RTL and gate level. Test what happens around each frame, not only in it ([adding-a-protocol.md](adding-a-protocol.md), "Around the frame").

**As of 2026-12-22, morning: hardware frozen again (gate G6, tag `rtl-freeze-2` on `4f2eff7`, D-39).** One 10-hour run by a coordinator session with four other sessions. The RTL did not change; the layout did.

- **Verification.** The seed-3 lockstep failure and three more behind it were model bugs in corners the spec left open (V-49 to V-52), fixed with tests and spec sentences; no RTL bug. Lockstep in CI: 16 seeds on two tops, 64 programs of 10,000 clocks each, 20.5 million clocks, no mismatch. A nightly run takes new seeds. The 28 core mutation survivors: 26 killed by new directed tests, 2 proven equivalent. Chip tests 61 to 94; they reach every line of the RTL and 80.2% of toggle directions. Rulings on V-41 to V-52 are in the specs (D-37).
- **Layout.** A cap on wire length and wider repair margins (D-38): slow-corner setup slack +0.253 to +0.897 ns, slew warnings 206 to 32. EQY and the slow-corner delay simulation now run in CI after every harden (`netlist.yaml`).
- **Depth.** 10BASE-T receive in firmware, 800 of 800 frames at 100 ppm and 8 ns of edge jitter (`docs/eth10-rx-margin.md`); the standard asks for 13.5 ns. The demo-board driver runs unchanged against the RTL. The highest passing rate of every program (`docs/rates.md`) and the lane reuse matrix (`docs/lane-matrix.md`) are generated.
- **Presentation.** The write-up and README are rewritten around the thesis; every number in `docs/evidence.md` has its source and what it does not prove. `scripts/quickstart.py` needs only Python. The video script and renders are in `demos/video/`; the voice is the owner's.
- **Second firmware check.** A session that did not see the firmware or its first tests wrote 69 chip tests from the standards, at least one for every program in `programs/`. 11 findings (FV-01 to FV-11), each with a test: [firmware-verification.md](firmware-verification.md). Nine are fixed in the firmware; FV-03 (CAN receiver) and FV-11 (USB receive words) stay as documented limits.

**As of 2026-12-22, night: V-49 fixed, master plan set (D-35, D-36).** A longer core lockstep run (32 programs of 5,000 clocks) found an `RX_IDLE` mismatch. The verification agent showed it was a model bug (RX off restarts the DPLL phase in the RTL) and that V-32's reset value was an artifact; model fixed with tests (`a29c786`), spec corrected (`8f88291`). Seed 3 of the long run still fails on `rx_count` with a Manchester, differential, `STUFF_N` 1 lane (V-41 territory); the verification session is triaging it. Core mutation survivors: none of the 28 die with 10 times the random clocks, so they need directed tests or are equivalent. CI `gds` run 50941673458 on `0dadaa0` (gate level with 61 tests) was still running at handoff. The owner set the finish: lead with the thesis, beat the public bar on every criterion, submission-ready by Dec 31 (D-35); commit cap 100, RTL reopening allowed when worth it, rule 14 relaxed to inspiration with a twist (D-36).

**As of 2026-12-22, early morning: late sprint 2 priorities (D-33) done.** 10BASE-T transmit in firmware on lane 0 (`programs/10base_t`): frames from program memory through `LD`, Manchester and CRC-32 in the lane, decoded from the pins by a decoder written from IEEE 802.3, FCS checked by zlib and the frame parsed by scapy, with TP_IDL, the inter-frame gap and link pulse timing checked. The first version had no inter-frame gap; the test caught it. RTL chip tests 34 to 61: crossbar sweeps (every source on every pin, every select, every filter length at the exact latency), host register groups, and a lane matrix over both lanes, all four line codes, stuffing and inversion, with the NRZ line checked against a reference stuffer. A separate verification session (never read the RTL) proved the crossbar and host SPI decoder from the spec: 11 tasks, 8 of them unbounded; no RTL bug, spec questions V-45 to V-48 (open). Formal is now 39 tasks. Core mutation (engine block and both lanes, `docs/mutation-core.md`): 122 of 150 killed, survivors not traced. Netlist checks on the B-02 layout (`609ec97`): EQY equivalent (4,414 state bits); SDF slow corner 34 of 34. The config-only slew harden was not clean and is not adopted (D-34). The G6 spec rulings are in the specs (D-32). The playground deploys to vigneshnagarajan.me/Chameleon-ASIC/ through GitHub Actions; the `viewer` job stays off, because it would replace the playground on Pages. Coverage (61 tests, Verilator 5.038): line 95.01% (5,748 of 6,050), toggle 75.84%, up from 36.50% and 64.70% with 34 tests.

**As of 2026-12-21, late evening: write-up rewritten.** `docs/writeup.md` now leads with the three demos and the headline results, has 14 sections with title-case headings, and adds three figures (program sizes, outside judges, verification flow) from `scripts/figures/writeup.py` plus a playground screenshot. The logo is in the README title and the playground favicon (`852db43`). The write-up is also published as a blog post on the owner's site, built from this file. CI `gds` run 50853495624 on `609ec97` (B-02): GDS, precheck and gate level (34 of 34 chip tests) pass; LibreLane reports 60.9 MHz worst-corner maximum clock. `coverage.sh` on the v1.4 RTL (34 of 34 tests, Verilator 5.038, cloud container): line 36.50% (2,208 of 6,050), toggle 64.70%, against 46.76% and 60.07% on the B-01 RTL. The line drop is not traced yet (likely v1.4 logic no chip test reaches), so `netlist-checks.md` keeps the B-01 numbers until it is.

**As of 2026-12-21, evening: H1 and H2 run on the v1.4 chip; the playground has v1.4 examples.** Merged into `main` after review: `codex-gl-usb` (H1) and `h2-gdb` (H2 and the playground). `scripts/check.sh` passed on the merge in a cloud container: 34 of 34 chip tests, 349 Python tests, 160 H1 tests, lockstep on both tops, 28 of 28 formal tasks. The playground checks (`playground/test.sh`) passed on `h2-gdb` before the merge.

- **H1, reviewed and rerun in a cloud container.** Linux (Ubuntu 7.0.0-14 kernel in QEMU 10.2.1, UHCI) enumerates the v1.4 RTL as a low-speed HID keyboard through usbredir and a Verilator pin harness, and reads `chameleon typed this` from `tty1`: 13 control transfers, 18 s wall. The bridge log reads `QEMU connected to chip`, so no Python device answers Linux. `sim.chip_checks` (enumeration, bad CRC5 and CRC16, lost ACK, wrong address, reset, unknown endpoints) passes on the harness. Codex also reports a gate-level run with guest-clock pauses ([demos/usb/README.md](../demos/usb/README.md)); not rerun here, because the CI artifacts could not be downloaded from the cloud container.
- **H2, done.** `demos/jtag-gdb/run.sh`: GDB loads a C program into Hazard3, stops twice at a breakpoint (value 0, then 1), prints a backtrace, steps with `next` and `stepi`, continues and detaches. Every JTAG clock goes through engine 0 running `programs/jtag`, loaded and fed over the host SPI pins. On v1.4: 75 s wall, 578,368 JTAG clocks, 36,148 words, no TX drop, both FIFOs empty at the end ([README](../demos/jtag-gdb/README.md), [explainer 11](explainers/11-gdb-through-jtag.md)). Hazard3's DTM idle hint is raised to 7, a parameter. Reviewed by the session that wrote it; OpenOCD, GDB and Hazard3's debug module are the outside judges.
- **H3, ready for Pages.** The playground runs the v1.4 chip (`ID` `0x43480002`) and has four examples: UART TX, a hex printer with an `LD` digit table and an `ST` counter, an I2C register read with repeated START and clock stretching against a target model, and capture then replay. Each loads its programs over host SPI and checks the pads; `playground/test.sh` judges them with the golden model and sigrok. Runs take 4 to 16 s in Chromium (about 1,700 clocks/s). `playground/site.py` builds the playground and `docs/images` into one site. The `playground` workflow now runs on pushes to `main` and deploys only when Pages is on with GitHub Actions as its source, so it stays green until then.
- **Toolchain note.** Ubuntu's boolector 1.5 rejects the SMT2 `set-option` that `yosys-smtbmc` sends, so four v1.4 formal tasks errored in the cloud container until boolector 3.2.3 was built from source. The owner's OSS CAD Suite is not affected.
- **Not merged, and deleted on 2026-12-25:** `claude/h1-usb-bridge`, an earlier H1 session (cocotb with an interrupt-driven Python MCU, a sigrok wire check, an IN-transaction SVG and a USB explainer numbered 10). It conflicts with the Codex rewrite in `demos/usb/` and with explainer 10 on `main`. Owner to decide whether to salvage parts.
- **CI `gds` run 50853495624** on `609ec97` (harden, precheck, v1.4 gate level): passed, gate level 34 of 34 (see the entry above).
- **Netlist checks on the v1.4 harden:** not rerun yet. `coverage.sh` needs only the RTL; `eqy.sh` and `sdf_sim.sh` need the harden's `final/` directory and the PDK; run them locally in WSL or from the RTL agent's harden.

**As of 2026-12-21, midday: all sprint 2 branches merged into `main`.** The RTL, verification, protocol and spike sessions, and three Codex branches, are in `main` (merge commits `df62085` to `cc6853d`). The lockstep testbenches now use the v1.4 port widths (`lc_crc_reset` 3 bits, `lcfg_addr` 4 bits). Gate G5 is met: every spike has a verdict in [demos/spikes/G5.md](../demos/spikes/G5.md).

**ISA v1.4 RTL (RTL agent).** `LD` and `ST` on the program memory (two ticks, data access in the engine's own fetch clock, the D-26 ring kept) and CRC preset B per lane (`LCFG8-12`, select per direction, TX select travels with the reset marker). `ID` reads `0x4348_0002`. New expect tests in `test_engine_mem.ml` and `test_lane_presets.ml`, and chip tests through the pins in `test/test_mem_chip.py` (an `LD` table player with `ST` capture, and USB token CRC5 then data CRC16 on one lane). Three RTL interpretations wait for the owner as proposed spec fixes RTL-01 to RTL-03 in `docs/ai-log.md`. 4-deep FIFOs were not tried.

- **Area** (`scripts/area.sh`, Yosys): chip top 28,938 cells, 4,404 flops, 0.588 mm² with the SRAM macro, against 25,767 cells, 3,937 flops, 0.539 mm² at `a8d789d` (+12% cells, +0.049 mm²). Preset B registers are about 268 flops, `LD` and `ST` 128.
- **Harden** (GitHub Actions `gds` run 50773160388 on `7fd8742`; the branch head `d762fe2` adds docs only): setup slack slow +1.05 ns, typical +6.81 ns, fast +10.17 ns; hold slack fast +0.081 ns, typical +0.268 ns, slow +0.584 ns; 0 setup or hold violations at 60 MHz. 0 routing DRC errors, 0 LVS errors, 0 antenna violations. Standard-cell utilization 54.9% (49.8% before). The SRAM power-stripe step ran (19 stripes per rail over the macro). Warnings: 117 slew violations (slow corner, 6 typical, against 34 at the lane harden) and 26 capacitance violations; 24 Magic illegal overlaps.
- **Precheck** 10 of 10. **Gate level** 25 of 25 chip tests, including both new ones.

**Verification workstream, 2026-12-21 (verification agent, from the specs only).**

- Model and assembler at ISA v1.4: `LD` and `ST` (two ticks, access in clock `s + 2`, behavior across stop, resume and start), `.word`, absolute and indexed addresses, CRC presets per direction. Each rule of isa.md 4.7 and each preset rule of 4.5 has a test that fails when the rule is reverted in the model (15 reverts checked). One rule, the access taking the fetch slot, has no effect the model can observe.
- Lanes modeled in full (`tools/chameleon/lane.py`, architecture.md 4): TX queue, CRC with presets, stuffing, NRZI and Manchester, DPLL, sync and status. 47 lane tests; 291 Python tests in all.
- Lockstep also runs the engine core (engine block plus the two RTL lanes) against the model, with lane instructions in the random mix and USB low-speed and UART links from lane 0 to lane 1. Against today's RTL (v1.3 plus B-01) with the v1.4 features off, all directed tests and 20 random scenarios of 2,000 clocks agree on both tops, after the model took the RTL's behavior where the spec was silent (V-28, V-31, V-33, V-34, V-36, V-38, V-39). `LD`, `ST` and presets are not in lockstep yet: the RTL does not have them until the RTL agent's branch is merged.
- Spec and RTL disagree on V-32 (idle count reset), V-35 (DPLL edge window) and V-37 (sample point for fractional `LDIV`). The model follows the RTL; the owner or the RTL agent should choose which side changes. V-41 is a spec gap (`STUFF_N` 1 with the identical kind).
- Formal: 28 tasks pass, from 3 (`formal/fifo`, `formal/engine`, `formal/lane`, run by `scripts/formal.sh`), against the v1.4 RTL. Lane: RX CRC against a reference CRC, TX CRC emit at widths 5, 8 and 16, the same through preset B for RX and TX, a second emit with no reset repeating the CRC (B-02), stuffing then destuffing as the identity for three kinds, NRZI and both Manchester round trips, status invariants (unbounded proof) and covers. Engine block, for any program and any input: the time-slice contract, event flag writes, lane commands only on a tick, FIFO status and the cycle counter; for `LD` and `ST`, the fetch in clock `s - 2`, the access in `s + 2` with its address and `ST cycles` value, the two ticks (start abandons the completion), host access only in a free clock, and covers for each access. Except the lane status proof, these are bounded checks (24 to 124 clocks). Each check was confirmed to fail on a deliberately broken property. Crossbar and host SPI are not done: the generator has no target for them, so they cannot be checked apart from the chip.
- Lockstep on merged `main` with the v1.4 RTL live (Dec 21): two failures fixed on the verification branch. The random mix missed `shl` and `sub`; the last quarter of scenarios now places every opcode not yet issued. A core mismatch at clock 1042 reduced to two `lane crc emit` with no TX reset between: the RTL sent the final XOR alone the second time, where architecture.md 4.5 repeats the CRC (V-42, RTL bug B-02, fixed on the RTL branch). Formal then found that a stalled instruction is re-fetched, so an `ST` over it runs at once (V-44, model fixed; V-25's assumption was wrong), and that a host write may land a clock before `pm_ack` (V-43, harmless). New directed tests: `LD` and `ST` on all engines with stop and resume between the ticks, presets A and B alternating on one lane, writes over a stalled instruction and over an `LD` between its ticks, `wait 0 flag k consume` for each k and nested `CALL` (these two kill surviving mutants 8, 29 and 34).
- Mutation: rerunning the 11 survivors of the 50-mutant run kills 6 more (lane command ports and `cfg_rdata`), so 45 of 50 (90%). The RTL agent classified the other five: 19 and 46 are equivalent (no output sees the change); 8 and 29 widen the flag mask of `wait 0 flag k consume`, and 34 breaks the second stack slot on `CALL`. Lockstep now has a test for each of those three (`lockstep_wait_flag_consume`, `lockstep_nested_call`). The mutants were made on the v1.3 engine block, so they were not rerun on v1.4.

**Protocols stream (Dec 21).** The protocol list is sealed: 37 protocols, SHA-256 `844c2ce9...1343` committed alone in [prereg.md](prereg.md) (`d234a18`), plaintext outside the repo until `rtl-freeze-2`. The Must-tier firmware gaps are closed: I2C controller reads, repeated START and per-byte STOP (`programs/i2c_controller/i2c_transfer.cham`), I2C target reads with clock stretching and multi-byte writes, UART RX framing errors and breaks, multi-byte SPI target selections. Each has model, lockstep and chip tests with a sigrok check. Three RX word formats changed (`uart_rx` bit 8, `i2c_target` bit 8, the `0x200` read marker). Gate level runs in the next CI `gds` build. Later on Dec 21, on v1.4: capture and replay in firmware (`programs/capture_replay`, PLAN 4.1 Should), a WS2812 frame buffer read with `LD`, and USB tokens with CRC5 (preset B) next to data with CRC16 (preset A) in `usb_ls_packets.cham`, each checked by sigrok with a check that must fail. Host helpers decode the changed RX words. Part 3 is ready to start when `rtl-freeze-2` is tagged: `python scripts/prereg.py open <sealed folder>`, then `programs/_template/README.md`. Open item: `lockstep_random` fails its opcode coverage assert (`shl` and `sub` never issued at the default seed), likely because the v1.4 ops joined the random mix (not checked on `f58f6cc` alone); verification stream to fix.

**Demos (spike session and Codex).**

- **H1, honest state.** Linux 6.8 in QEMU enumerates a USB-LS HID keyboard through usbredir, but that keyboard is a Python model. Separately, the chip (RTL) answers a full enumeration from a Python host model in 5.5 ms of bus time, with replies 3.05 to 4.08 bit times after the host packet; a Python MCU model stages the descriptors, token CRC5 and the device address are not checked. Linux enumerating the chip itself is not done: cocotb runs about 30 s of wall time per ms of bus time. Next step: a Verilator C++ harness and v1.4 firmware ([demos/usb/README.md](../demos/usb/README.md), [usb-gate-checks.md](usb-gate-checks.md)).
- **H2: yes, with conditions.** Hazard3 with its JTAG DTM, OpenOCD and GDB run without sudo; GDB loads, breaks and steps a program in 5 s directly. Through Chameleon the session needs about 287,000 JTAG clocks, so the bridge must run in a C++ harness (about 40 s estimated).
- **H3: built.** The Hardcaml chip compiles to JavaScript and shows UART and SPI pin traces in the browser ([playground/README.md](../playground/README.md)), at 2,555 simulated clocks per second. The `playground` workflow builds it on manual dispatch and deploys only when asked.

**Codex: figures, netlist checks, bring-up.** [Figures F2 to F8, F11 and F12](images/README.md) are generated by `scripts/figures/build.sh` from the docs and reports. [Netlist checks](netlist-checks.md) on the B-01 layout: all six EQY partitions equivalent with the SRAM black-boxed; Verilator line coverage 46.76%, toggle 60.07%; slow-corner SDF simulation passed 20 of 24 chip tests, four pending. The [demo board kit](../bringup/README.md) (MicroPython driver and self-test) passes through the RTL pins in `test/test_bringup.py`. All of these predate v1.4 and must be rerun on the v1.4 harden at G6.

**The chip at `rtl-freeze` plus B-01 (the fallback for G6).** GitHub Actions passes `gds` (GDS, precheck, gate level) on `aa30338`, which includes B-01, and `test` on every push; the CI log shows the SRAM power-stripe step running. Local harden: 0 DRC, 0 LVS, 0 antenna errors, setup slack +1.14 ns (slow corner), hold slack +0.077 ns at 60 MHz; precheck 10 of 10; gate level 23 of 23 chip tests. 23 chip tests at RTL, 219 Python tests, lockstep, FIFO proof. Mutation: 39 of 50 engine-block mutants caught (`docs/mutation.md`). Protocols after the first freeze, in firmware: USB low-speed receive, CAN 2.0A transmit, WS2812, JTAG, SWD, PS/2 device; plus four protocols at once and UART sniff and alter in transit.

**Waiting on the owner (agents remind on these dates)**

- **Now (G6 met Dec 22):** send `list.txt` and `make_list.py`, so the sealed list can be opened.
- **By Dec 28:** turn on GitHub Pages (repo Settings, Pages, Source: GitHub Actions). The `playground` workflow then deploys the playground and figures on the next push to `main` (or a manual run). The `viewer` job in `gds.yaml` deploys to the same Pages site, so re-enabling it as is would overwrite the playground. Decide which one owns the site root, or move the viewer under a subpath.
- **Dec 30:** review the full write-up draft.

**Next, in order**

1. Dec 21 to 22: `LD`, `ST` and presets into lockstep; CI `gds` on `main` (gate level for the new protocol tests); `eqy.sh` and `sdf_sim.sh` on the v1.4 harden. H1, H2 and the playground examples are merged.
2. Dec 23 to 24: mutants 8, 19, 29, 34 and 46 classified; formal toward 30 tasks; G6.
3. Dec 25 onward: blind protocols from the sealed list, verification targets, write-up (section 9.2).

### History

**As of 2026-12-20, late night: sprint 2 planned (D-28 to D-31).** The owner approved ISA v1.4 and a bounded hardware window until Dec 24, with everything done by Dec 31. The specs are updated: [isa.md](isa.md) v1.4 (`LD`, `ST`, CRC presets), [architecture.md](architecture.md) (memory access in the fetch clock, firmware capture and replay, preset B registers) and [host-interface.md](host-interface.md) v0.2 (`ID` version 2, `LCFG8-12`). No RTL has changed yet: the chip in `hw/` and `src/` is still `rtl-freeze` plus B-01. PLAN sections 3 and 4 now describe prior art and design goals instead of competition strategy. The plan is in section 9.2; targets in section 7.2.

**As of 2026-12-20, night (second sprint after the freeze).** GitHub Actions passes `gds` (GDS, precheck and gate level) on the `rtl-freeze` tag and on `main` with the B-01 fix, and `test` on every push. More firmware since the tag, each with a chip test and a judge written apart from the program: JTAG (TAP model and sigrok), SWD (debug-port model with an injected WAIT and parity error, and sigrok), PS/2 device (open-drain bus model, timing, sigrok) and WS2812. One test runs four protocols on four engines and both lanes at once; another sniffs UART through the crossbar and then alters it in transit. Mutation testing (`scripts/mutate.py`, `docs/mutation.md`): 37 of 50 engine block mutants killed by lockstep at first; a new lockstep test for every event flag and RX overflow raised it to 39 of 50. The survivors trace to lanes (not in the model), debug readback, a flag-register write path and one PC path. The harden with B-01 is clean: 0 DRC, 0 LVS, 0 antenna, setup slow +1.14 ns, hold +0.077 ns. Precheck on it: 10 of 10 checks pass. Gate level on it: 23 of 23 chip tests. Chip tests: 23 on RTL, 219 Python tests. Commits stay on `main`; the repo is now `Chameleon-ASIC`.

Open after this entry: the test gaps mutation found (lanes in the golden model, config readback in lockstep, the flag write path of mutants 8 and 29). They are part of section 7.2.

**As of 2026-12-20, evening (after the freeze).** The repo is public and GitHub Actions runs: `test` and `docs` pass on the `rtl-freeze` tag and on `main`. Firmware added after the freeze, each with a chip test: USB low-speed receive (`usb_ls_rx`, lane DPLL, NRZI, destuffing and CRC16 check; good and bad CRC from a 1% slow sender), CAN 2.0A transmit (`can_tx`, checked bit for bit against a separate encoder and by sigrok), and WS2812 (`ws2812`, engine only, timing inside the datasheet windows). The USB receive test found bug B-01 (below), fixed in `hw/`; that is the only RTL change since the tag. A harden with the fix was started on 2026-12-20; its results are not in yet. Gate G4 is now met in both directions.

**As of 2026-12-20, afternoon (one-hour sprint).** The lanes are in the chip (D-27, provisional). Lane 0 sends UART frames out of a pin, the pin loops back into lane 1, and the bytes and the sigrok decode match. USB low-speed transmit works in firmware: `programs/usb_ls/usb_ls_tx.cham` sends a DATA0 packet through lane 0 with NRZI, bit stuffing and CRC16 done by the lane, and sigrok's `usb_signalling` decoder reads it with a CRC16 that matches a separate Python implementation. Gate G4 is met for transmit only, which is the G4 fallback ("ship USB as transmit-only"). `scripts/check.sh` passes: 15 chip tests, 217 Python tests, 11 lockstep tests and the FIFO proof. A full `scripts/harden.sh` run with the lanes and the final settings (no resumed steps) closes: setup slack slow +1.26 ns, typical +6.87 ns, fast +10.13 ns; worst hold slack +0.093 ns (fast); 0 routing DRC errors, 0 LVS errors, 0 antenna violations; standard-cell utilization 49.8%. Warnings: 34 slew violations (slow corner) and 14 capacitance violations, against 20 and 6 before the lanes; the same 46 Magic illegal overlaps at the SRAM; no IR drop number yet. The SRAM power stripes step added 19 stripes per rail over the macro columns. Precheck passes all 10 checks, including KLayout DRC. All 15 chip tests pass on the gate-level netlist. The write-up draft is `docs/writeup.md`. **RTL frozen on 2026-12-20:** tag `rtl-freeze` on `a690066` (owner decision). From here `hw/` and `src/` change only for logged bug fixes; new protocols go in firmware for the blind challenge.

**As of 2026-12-19, end of day.** Gates G2 and G3 are met on the current layout. The 8x4 layout with the SRAM macro routes with 0 violations, LVS has 0 errors, no net violates the antenna rule, and setup and hold pass in all three corners at 60 MHz. UART, SPI and I2C pass all 12 chip tests on the gate-level netlist. The Tiny Tapeout precheck passes all 10 checks, including the KLayout design rules (2026-12-20). Known warnings: 20 slew and 6 capacitance violations, and 46 Magic illegal overlaps at the SRAM. The layout was finished by resuming the run after clock tree synthesis with the new setup margin; one full run of `scripts/harden.sh` with the final settings is still to do. Gate G4 and the RTL freeze, both due today, are not met, because the lanes are not built. The freeze can move to Dec 21 at the latest.

**Post-freeze bug fixes (allowed by the freeze rule, each logged):**

| # | Found by | Bug | Fix |
|---|---|---|---|
| B-01 | `chip_usb_ls_rx` (2026-12-20), the first test where the host drains the RX FIFO while the engine still pushes | The SPI target fetches the next read word after bit 24 of the current one. For `RX_FIFO` that fetch popped the FIFO, so a frame ending there lost the word. Any receive stream could drop data | Reads look at the head early and pop on the SCK edge where the host samples the word's first bit (`Host_spi.consume`). Expect test in `test_host_regs.ml` fails on the old logic. Needs a new harden |
| B-02 | Lockstep of the engine core against the v1.4 model (2026-12-21, random seed 1, scenario 1), the first check of a second `crc emit` with no TX reset in between | The lane shifted the TX CRC register out while sending it, so the register was empty after an emit. A second emit sent the final XOR alone instead of the same CRC again (architecture.md 4.5: the CRC is not fed until the next TX reset). In the RTL since the lanes (v1.3) | The register stays as it is during an emit; a 5-bit index picks each bit (`Lane`, `emit_idx`). Expect test "crc emit leaves the CRC" in `test_lane_tx.ml` fails on the old logic. Needs a new harden |
| B-03 | The proof `formal/shell` (2026-12-22), the first check of the whole register map against the spec | A read of the reserved global offsets 8 to 15 (`0x1408-0x140F`) returns `HOST_STATUS`, where the spec says unmapped addresses read 0. Hardcaml's `mux` repeats its last entry when the list is short | **Not fixed (D-42).** The spec now says what the frozen chip does (host-interface.md 3.3). No driver or program reads these addresses |

**What blocked G2, and the fixes (D-26, `docs/explainers/06-making-it-route.md`):**

| Problem | Fix | Result |
|---|---|---|
| Metal3 congestion: 13,764 routing overflows with the crossbar | Area-driven synthesis, contexts in a ring, asynchronous reset | 0 overflows, 0 routing violations after detailed routing |
| SRAM read in the execute path, slow corner short of 60 MHz | Fetch two clocks ahead, decode, then register | SRAM access and decode are out of the execute path |
| Extracted wires slower than the estimate: slow corner short by 2.3 ns after routing | 6 ns setup margin in the pre-route resizer | Setup slack after routing: slow +1.44 ns, typical +7.05 ns, fast +10.39 ns. Worst hold slack +0.026 ns (fast) |
| IR drop report stopped on a short that is only in the SRAM's LEF view | Report turned off; the GDS was checked at all 17 places | No number from the flow. `scripts/ir_drop.py` solves the grid from the DEF: 20 mV at worst (`docs/ir-drop.md`) |

Most of the congestion came from the PDK's default synthesis strategy, `DELAY 4`. Changing only that, on the old RTL, already gave zero overflow. The ring then cut logic area by a further 19%.

On 2026-12-19, every step of `scripts/check.sh` passed on the final RTL: generation check, expect tests, lint, 12 chip tests, 216 Python tests, 11 lockstep tests and the FIFO proof and cover. The two long random lockstep seeds that stopped on V-24 (20261218 and 42) also pass, 50 scenarios of 3,000 clocks each.

**Done**

- Toolchain: `scripts/setup_wsl.sh` installs everything without sudo under `~/asic` (D-17): micromamba system libraries, OSS CAD Suite, a Python venv with cocotb 2.1, opam with OCaml 5.3 and Hardcaml. `~/chameleon` symlink created.
- Tiny Tapeout template merged: `info.yaml` (8x4, 60 MHz, top module, pinout), `src/config.json` (`CLOCK_PERIOD` 16.667), `test/`, workflows, `.devcontainer/`. The GDS action runs on dispatch and gate tags only; `viewer` is disabled (D-18).
- **Gate G1 passed on 2026-12-14** (tag `gate-g1`) with a Hardcaml UART transmitter as the top. That historical local harden (`scripts/harden.sh`, udocker) had Magic DRC, LVS and antenna 0 errors; setup slack +11.7 ns, hold slack +0.105 ns at 60 MHz; 425 standard cells. Gate-level simulation (`scripts/gl.sh`) passed 3 of 3 cocotb tests. Precheck (`scripts/precheck.sh`) passed all 10 checks. The working tree now has a different top and needs its own checks.
- Specs: `docs/isa.md` v1.2 (rulings R1 to R21 in section 8), `docs/architecture.md` v1, `docs/host-interface.md` v0.1 (provisional, D-23). Explainers 01 (engines and lanes), 02 (golden model), 03 (lockstep).
- RTL agent: engine block in `hw/src` (4 time-sliced contexts, pipeline, 2-deep FIFOs, commands, debug and trace ports, host ports), aligned with ISA v1.2. Expect tests cover every opcode, condition, WAIT source, timeout, stall source, the timing contract, commands, the debug port and the host ports.
- Host interface (2026-12-16, D-23 provisional): SPI target `hw/src/host_spi.ml` and register map `hw/src/host_regs.ml`, with expect tests for frames, auto-increment, FIFO ports, aborts, every register, `PM_BUSY` and `TX_DROP`. The engine block gained host program memory reads, host flag writes (R12, R19), FIFO levels, `CYCLES` and a config read port; architecture.md 3.1 now lists every port (V-22 resolved).
- Chip core `hw/src/chip.ml`: host interface, engine block and the `1P_1024x32` SRAM macro (instance `sram`). The Tiny Tapeout top tests in `test/test.py` run on Icarus with the macro's PDK model: a Python SPI host loads `uart_tx`, and the sigrok uart decoder reads the bytes back. Python frame helpers are in `tools/chameleon/host.py`. Explainer 04.
- Crossbar `hw/src/crossbar.ml` (2026-12-19, D-25 provisional): source, inversion, open drain and output enable per pin, input selects per engine, glitch filters per input. Expect tests cover all 64 source codes, open drain, latency and filter limits. Three cocotb tests run it through the chip pins, including a UART link between two engines with glitches on the wire; that test fails when the filter is weakened to 2 clocks. Host helpers are in `tools/chameleon/host.py`. Explainer 05. The session that wrote the RTL wrote the tests, so they are not independent.
- Verification agent, from the spec only: `tools/chameleon` ISA table, assembler, golden model and sim; 118 pytest tests. Disagreements V-01 to V-23 are logged in `docs/ai-log.md`; four of them (V-08, V-09, V-11, V-16) were real disagreements, all ruled for the RTL (D-19, D-21).
- Lockstep (`test/lockstep/`, `scripts/lockstep.sh`): about 46,000 clocks of directed and random programs, RTL engine block and model in agreement. A self-check confirms it catches injected model bugs.
- Sigrok oracle on `pysigrok` 0.4.2 with `pysigrok-libsigrokdecode` 0.0.2 (uart, spi, i2c, can, usb_signalling, usb_packet decoders; test-only, not vendored, GPLv3). The uart decoder checks the model's `uart_tx` at three baud rates and the G1 RTL TX line in cocotb.
- Formal (`formal/fifo`, `scripts/formal.sh`): the engine FIFO is proven against a shadow queue for all inputs (SymbiYosys, `abc pdr`), with cover points for every edge case.
- `scripts/check.sh` runs generation, expect tests, Verilator lint, cocotb, pytest, lockstep and formal.
- Programs `uart_tx`, `uart_rx`, `spi_controller`, `spi_stream`, `spi_target`, `i2c_controller` and `i2c_target` have model and engine lockstep tests. UART RX now uses four ticks per bit after a two-tick loop failed on back-to-back frames with a 1% faster transmitter. Its nominal maximum receive rate is 3.75 Mbaud at 60 MHz. It assumes valid framing and does not report framing errors.
- SPI controller programs support one-byte or multi-byte selections; the SPI target accepts one byte per selection and needs a guard time for MISO release. The I2C controller writes an address byte and one data byte, samples ACKs and waits for clock stretching; the I2C target accepts one-byte writes at address 0x50. Neither I2C program supports reads or repeated START. Sigrok decodes the SPI and I2C model waveforms. The session that wrote these tests had read RTL, so they are not independent verification, except for the external sigrok decoder.
- The chip has UART RX, SPI controller and target, SPI streaming, and I2C controller and target tests through Tiny Tapeout pins and the SRAM model. Sigrok checks the SPI and I2C chip waveforms. All 12 chip tests also pass on the gate-level netlist of the 2026-12-19 layout.

**Measured**

- IHP SRAM macro sizes from the PDK LEF files (`docs/architecture.md` section 2). PDK `e73adb40` in `~/asic/pdk`.
- Engine block 15,344 cells, 1,926 flops, 0.217 mm² with the host ports (`docs/area/`). It was 17,525 cells with 4-deep FIFOs, 50% over its estimate, and 14,930 after D-20.
- Chip top: 15,477 cells with the SRAM macro, 2,641 flops; 0.251 mm² of logic, 0.391 mm² with the macro (measured before the decode registers were added; `docs/area/top.txt`). Before D-26 it was 20,020 cells and 0.289 mm² of logic.

---

## 17. Submission checklist

Ticked items were true at `rtl-freeze`; each is checked again on the final commit (gate G9).

Flow and RTL:

- [x] `info.yaml`: title, author, description, `language: Hardcaml`, `clock_hz: 60000000`, `tiles: "8x4"`, top module, every source file, full pinout
- [x] `docs/info.md`: how it works, how to test, external hardware (update for v1.4)
- [x] GDS action green, precheck green, at the `ttihp27a` action tag (again on `rtl-freeze-2` and the final commit)
- [x] Gate-level simulation passing in CI (all chip tests, not only the first 18, on the final commit)
- [x] Generated Verilog matches the Hardcaml source (CI check)
- [x] sigrok checks run in CI instead of skipping

Docs and tools:

- [x] Architecture doc, ISA doc, host interface doc (v1.4, v0.2)
- [x] Assembler, model, host driver, example programs, each with a README (assembler and model for v1.4)
- [x] Verification write-up with the section 7.2 numbers
- [x] Blind protocol challenge evidence: both freeze tags, the sealed list and its opening, later commits
- [x] AI usage section in the write-up, saying which decisions the owner made and which were delegated
- [x] Figure set F1 to F13 (section 11)
- [x] Browser playground live on Pages (answers on 2026-12-22)

Shipping:

- [x] GitHub Pages on. The `viewer` job stays disabled: it would replace the playground
- [x] Repo public (since 2026-12-20)
- [ ] Submitted through Jane Street's form, confirmation saved
- [ ] Sent once the form is posted and no later than 2027-01-16, ahead of the 2027-01-18 AoE deadline

---

## 18. Glossary

| Term | Meaning |
|---|---|
| ASIC | Application-specific integrated circuit: a custom chip, as opposed to a programmable FPGA |
| RTL | Register-transfer level: the hardware description (Hardcaml or Verilog) that synthesis turns into gates |
| Synthesis | Converting RTL into a netlist of standard cells (Yosys does this) |
| Place and route (PnR) | Placing the cells on the die and wiring them (OpenROAD, inside LibreLane) |
| GDS | The final layout file sent to the foundry |
| Precheck | Tiny Tapeout's automated checks that a GDS is safe to fabricate |
| PDK | Process design kit: the foundry's cell libraries and rules (here IHP SG13CMOS5L) |
| Tile | Tiny Tapeout's unit of area, about 202 x 155 um |
| SRAM macro | A pre-built memory block, denser than flip-flops |
| CTS | Clock tree synthesis: buffering the clock to every flop |
| Timing closure | Making every path settle within one clock period |
| Gate-level simulation | Simulating the post-layout netlist instead of the RTL |
| Formal verification | Proving a property for all inputs with a solver, instead of testing examples |
| cocotb | Python framework for writing hardware testbenches |
| Cyclesim | Hardcaml's built-in cycle-accurate simulator |
| Expect test | A test whose expected output (including waveforms) is stored in the source and diffed |
| Golden model | An independent reference implementation the RTL is compared against |
| Bit-banging | Producing a protocol by toggling pins in software rather than with a fixed peripheral |
| Open drain | A pin that can only pull low or let go; a resistor pulls it high (I2C, 1-Wire) |
| NRZI | Line code where a 0 is a transition and a 1 is no transition (USB) |
| Bit stuffing | Inserting an extra bit after N identical bits so the receiver can stay in sync (USB, CAN) |
| Manchester | Line code with a transition in the middle of every bit (10BASE-T) |
| DPLL | Digital phase-locked loop: tracks incoming edges to find the middle of each bit |
| AoE | Anywhere on Earth: UTC-12, the last time zone to reach a date |
