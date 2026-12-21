# Chameleon: Project Plan

A reprogrammable protocol emulator ASIC for the Jane Street protocol emulator ASIC competition, built on the Tiny Tapeout IHP 130 nm shuttle.

| | |
|---|---|
| Plan version | 1.1, revised 2026-12-04 (compressed sprint schedule) |
| Sprint | **2026-12-15 to 2026-12-20** (six days, full Claude usage) |
| RTL freeze | **2026-12-19** (Dec 21 at the latest) |
| Fully done | **2026-12-20** target, **2026-12-24** hard limit |
| Internal submit target | As soon as Jane Street posts the form, **no later than 2027-01-16** |
| Competition deadline | **2027-01-18, 11:59pm AoE** (Anywhere on Earth) |
| Top module | `tt_um_vignesh_nagarajan_vn_chameleon` |
| Tile size | 8x4 (the maximum) |
| HDL | Hardcaml (OCaml), emitting Verilog for the Tiny Tapeout flow |
| Target clock | 60 MHz |

## How to read this document

This file is the single source of truth for what we are building, why, and in what order. It is written for two audiences:

- **Humans** (the owner, reviewers, judges reading the history): start with [Owner priorities](#1-owner-priorities), [Strategy](#4-strategy-how-we-intend-to-win) and [Schedule](#9-schedule-and-gates).
- **Agents** (Claude Code sessions working in this repo): read [Agent operating rules](#13-agent-operating-rules) and [Status](#16-status) first, then the section for the task at hand. Treat the [Decision log](#14-decision-log) as binding. Do not reopen a decided item without new evidence.

Words like "v0" or "draft" mark designs that are expected to change. Everything else is a commitment until the decision log says otherwise.

---

## 1. Owner priorities

Ranked. When two priorities conflict, the higher one wins.

**1. Get selected for tapeout.** About four designs will be fabricated. Every choice is judged by whether it moves the design up the judges' list. The judging order, as stated by Jane Street, is flexibility first, then protocols demonstrated, unique architecture, design and verification approach, and the write-up, which they weigh heavily.

**2. Ship a clean, passing design on time.** A green Tiny Tapeout precheck by the deadline beats a brilliant design that does not harden. Scope is cut before the deadline moves. A passing GDS build must exist at every point after gate G1 (Dec 15).

**3. Take the road less traveled, with a reason.** The owner wants an implementation that differs from the typical entry (Hardcaml, protocol-neutral building blocks, reverse-engineering features, unusual verification). Novelty is never added for its own sake: each unusual choice must also strengthen one of the judging criteria.

**4. AI builds, the owner decides.** Claude Code writes all RTL, software, tests and documentation. The owner makes system and design decisions when they are presented, with a recommendation attached. The competition allows AI tools and requires describing their use, so the write-up will describe the method in full.

**5. The owner can explain every major decision.** This is also a hiring channel for Jane Street. Each subsystem gets a plain-language explanation the owner can study and defend.

House conventions that follow from these:

- Commits are authored by the owner and carry **no AI co-author trailers**. AI usage is disclosed in the write-up, not in commit metadata.
- The repo stays **private until submission** (allowed by the rules), then becomes public, which the rules require.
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

- [ ] RTL and tests
- [ ] A passing GDS build and precheck from the Tiny Tapeout flow
- [ ] Architecture and instruction-set documentation
- [ ] An assembler or toolchain with example programs
- [ ] A verification write-up
- [ ] Optional: video or demo

Gate-level simulation is strongly recommended. AI tool use must be described in the write-up. After the deadline, Jane Street may ask winners for small non-functional fixes such as re-hardening on a newer flow.

### 2.5 Dates and prize

- Deadline: 2027-01-18, 11:59pm AoE. A final submission form will be posted near the deadline.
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

## 3. The field: what other entrants will do

### 3.1 The typical entry

- A clone of the RP2040 PIO instruction set: one or two state machines, a 32-instruction memory built from flip-flops, shift registers and FIFOs.
- UART and SPI demonstrated, maybe I2C.
- A few cocotb tests and a small Python assembler.
- Uses a fraction of the 8x4 area. Precheck passes late, if at all.
- Many will not finish: they aim too high (a RISC-V core plus peripherals), get stuck in the hardening flow or on SRAM power pins, or lose the holidays.

### 3.2 The expert entry

- Starts from what PIO and PRU do badly: tiny program memory, no CRC, no clock recovery, weak arithmetic, integer-only clock dividers.
- Several cycle-exact engines with SRAM program memory, plus hardware helpers for CRC, bit stuffing, NRZI or Manchester coding, and edge tracking.
- An assembler and simulator, low-speed USB working in simulation.
- Verification with a reference model, randomized tests and some formal proofs. A clean document.
- Experienced Tiny Tapeout designers are in the field. The SRAM walkthrough the post links to is hosted under a URL that suggests its author is building an entry.

### 3.3 What separates a winner

The expert entry is the bar, not the goal. To get past it, every judging criterion needs **evidence**, not claims. Section 4 lists how Chameleon provides that evidence.

---

## 4. Strategy: how we intend to win

Each differentiator maps to a judging criterion.

| # | Differentiator | Criterion it serves | Evidence the judges will see |
|---|---|---|---|
| D1 | **Blind protocol challenge.** Freeze the RTL on 2026-12-19, then implement protocols never considered during design, in firmware only | Flexibility | Git history shows RTL unchanged after the freeze tag while new protocol programs pass their tests |
| D2 | **Protocol-neutral building blocks.** Every hardware helper is parameterized, never tied to one protocol | Flexibility, architecture | A matrix of helpers against protocols (section 5.6) |
| D3 | **Reverse-engineering features.** Logic-analyzer capture with triggers, passive sniffing, and a man-in-the-middle passthrough | Unique architecture | Demos capturing and altering live traffic between two simulated devices |
| D4 | **Cycle-exact engines with a real ALU, fractional clock dividers, pattern waits with timeouts, and cross-engine events** | Architecture, flexibility | ISA reference and side-by-side comparison with PIO and PRU |
| D5 | **Independent oracles for verification.** Third-party sigrok protocol decoders judge our waveforms. A separately written Python model checks the RTL cycle by cycle | Verification | Verification report with counts, coverage and mutation score |
| D6 | **Spec-isolated, dual-agent AI verification.** One agent writes RTL; a second agent, never shown the RTL, writes the model, tests and properties from the spec alone | Verification (they named AI-assisted verification) | Written method, the agent prompts, and the disagreements it caught |
| D7 | **Hardcaml design** | Design approach, novelty | Idiomatic, parameterized Hardcaml with expect tests, in the judges' own tool |
| D8 | **Mutation testing** to measure test strength | Verification | "Our suite kills X% of injected bugs" with the list of survivors and why |
| D9 | **A write-up that reads like a good engineering blog post** | Write-up | Diagrams, worked examples, results tables, honest limits |

### 4.1 Scope tiers

**Must (required to submit):**
- Multi-engine core, host loader, crossbar
- UART, SPI and I2C in both controller and target roles
- Assembler and golden model
- cocotb tests and gate-level simulation
- Passing precheck at 8x4
- Architecture and ISA docs, verification write-up

**Should (what makes it a winner):**
- Helpers: CRC, bit stuffing, NRZI and Manchester codecs, clock recovery
- USB low-speed packets in simulation
- Formal proofs, sigrok oracle, lockstep random testing
- Blind protocol challenge
- Capture mode

**Could (only if ahead of schedule):**
- Man-in-the-middle passthrough
- 10BASE-T transmit with link pulses
- USB full-speed transmit
- Standalone boot from SPI flash
- Mutation testing at full scale
- Video

When the schedule slips, cut from the bottom of "Could" upward. Never cut "Must".

---

## 5. Architecture v0

Draft. Numbers are estimates until the day-1 area study replaces them with synthesis results.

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
| USB full-speed | 12 Mbit/s | 5 | Transmit feasible, receive marginal |
| 10BASE-T | 10 Mbit/s | 6 (3 per half-bit) | Transmit and link pulses feasible; receive hard; needs external magnetics and a ±100 ppm oscillator |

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

Formal property list v0:

- Timing contract: an instruction with delay d and no wait retires exactly 1 + d ticks after issue.
- FIFOs never overflow or underflow, preserve order, and report levels correctly.
- The CRC helper equals a reference CRC function for every polynomial configuration (bounded).
- The bit stuffer followed by the destuffer is the identity, and the stuffer output never has a run longer than N.
- No register holds an unknown value after reset completes.
- The host SPI decoder never writes outside the addressed range.
- A halted engine never changes pins or state except through debug commands.
- Open-drain pins never drive high.

### 7.1 AI-assisted verification method (differentiator D6)

- The **RTL agent** works from `docs/architecture.md` and `docs/isa.md` and writes the Hardcaml code.
- The **verification agent** works from the same documents but is never given the RTL source. It writes the golden model, the cocotb tests and the formal properties.
- When they disagree, the spec is ambiguous or one side is wrong. The fix is a spec change the owner approves, recorded in `docs/ai-log.md`, followed by a fix on the wrong side.
- The write-up reports how many disagreements this found and of what kind. That is evidence about AI-assisted verification, which Jane Street named as an interest.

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

The build is a **compressed sprint**. The owner starts on 2026-12-15 and puts their full Claude usage behind the project. Because agents write all of the code, the schedule is limited by wall-clock work (hardening runs, simulation, owner reviews) more than by typing. The realistic finish is **Dec 18 to Dec 20**. The hard "fully done" line is **Dec 24**. Everything after that is slack before the Jan 18 deadline.

```mermaid
gantt
  dateFormat YYYY-MM-DD
  title Chameleon schedule
  section Prep
  Owner prep (installs, Docker, sign-up)  :p0, 2026-12-05, 10d
  section Sprint
  Day 1 foundation, ISA review            :d1, 2026-12-15, 1d
  Gate G1 Hardcaml to GDS                 :milestone, 2026-12-15, 0d
  Day 2 single engine, model, assembler   :d2, 2026-12-16, 1d
  Day 3 scale out, helpers                :d3, 2026-12-17, 1d
  Gate G2 8x4 harden at 60 MHz            :milestone, 2026-12-17, 0d
  Day 4 verification push                 :d4, 2026-12-18, 1d
  Gate G3 baseline protocols verified     :milestone, 2026-12-18, 0d
  Day 5 USB LS, RE features, stretch      :d5, 2026-12-19, 1d
  Gate G4 USB LS in sim                   :milestone, 2026-12-19, 0d
  RTL freeze                              :milestone, 2026-12-19, 0d
  Day 6 blind challenge, harden, write-up :d6, 2026-12-20, 1d
  section Buffer
  Slip absorption and polish              :b1, 2026-12-21, 4d
  Fully done                              :milestone, 2026-12-24, 0d
  section Slack
  Weekly precheck, more blind protocols   :s1, 2026-12-25, 22d
  Submit                                  :milestone, 2027-01-16, 0d
```

### How the sprint runs

- **Parallel sessions.** The RTL agent and the verification agent run as separate Claude Code sessions every day. This is also what differentiator D6 needs, since the verification agent never sees the RTL.
- **Background hardening.** Each harden takes 20 to 60 minutes. Agents start one whenever RTL changes meaningfully and keep working while it runs. The last harden of each day runs overnight.
- **Daily gate.** Each day ends with a gate check and an update to [Status](#16-status). A missed gate takes its fallback the same evening, so the next day starts from a known state.
- **Owner decisions in batches.** The ISA review happens on day 1. Other decisions are collected into one list per day. If the owner is away, agents proceed on the recommended default and mark it provisional (rule 8).
- **Usage limits.** If a Claude usage limit is hit, work resumes in the next window. The Dec 21 to 24 buffer exists to absorb this.

### Prep: before Dec 15 (owner, about 30 minutes)

- Fill the sign-up form.
- Run the `apt install` line from section 10.3 (needs the sudo password, which agents cannot enter).
- Start Docker Desktop and turn on WSL integration for `Ubuntu`.
- Raise the WSL memory limit in `%UserProfile%\.wslconfig` (for example `memory=12GB`). WSL currently sees about 7 GB, which may be tight for an 8x4 harden with SRAM.

### Day 1: Dec 15, foundation

- Create the `~/chameleon` symlink, merge the Tiny Tapeout template files (`info.yaml`, `src/`, `test/`, workflows, `.devcontainer/`), and set 8x4, 60 MHz and the top module name.
- Run `scripts/setup_wsl.sh` (section 10) and the smoke test.
- Hardcaml "hello": a UART transmitter in Hardcaml, emitted as Verilog, passing a cocotb test, hardened locally with precheck green.
- In parallel: harden the SRAM example at 8x4 to learn the macro flow and power stripes, and run the area study to fill in section 5.9.
- Write `docs/isa.md` v1 and `docs/architecture.md` v1. **Owner reviews the ISA by end of day, before RTL starts.**
- **Gate G1 (Dec 15):** Hardcaml top module through GDS and precheck. If it fails, switch to Verilog (decision D-02 fallback) and lose only this day.

### Day 2: Dec 16, single engine to protocols

- RTL agent: engine fetch, decode, shift registers, X and Y, ALU, waits, jumps, side-set, divider.
- Verification agent, in parallel and from the spec only: Python ISA table, assembler, golden model, cocotb lockstep harness, sigrok oracle harness.
- Programs: UART TX and RX, SPI controller.
- Start the first full 8x4 harden with real logic and SRAM overnight.

### Day 3: Dec 17, scale out

- Four engines, event flags, FIFOs, crossbar with open-drain.
- Host SPI interface, memory map, debug commands; Python and MicroPython host drivers.
- Programs: SPI target, I2C controller and target.
- Helpers: CRC/LFSR, stuffer, codecs, DPLL.
- **Gate G2 (Dec 17):** 8x4 design hardens with timing met at 60 MHz. If not: fewer engines or 50 MHz.

### Day 4: Dec 18, verification push

- Formal properties (section 7) running in CI.
- Constrained-random program generator; long runs overnight.
- Coverage reporting; gate-level simulation of the baseline suite.
- Start USB low-speed: SYNC, NRZI, stuffing, CRC5 and CRC16, EOP.
- **Gate G3 (Dec 18):** UART, SPI and I2C in both roles pass lockstep, sigrok oracle and gate-level simulation. This is the earliest realistic "core done" point.

### Day 5: Dec 19, USB, features and stretch

- USB low-speed in both directions, tested against the sigrok USB decoders.
- Capture unit with triggers and change-only mode; sniff demo (log I2C between two simulated devices).
- Stretch protocols in priority order (decision D-09), as far as the day allows.
- Use leftover area: more FIFO depth, more helpers, larger SRAM. First mutation testing run.
- **Gate G4 (Dec 19):** USB low-speed packets transmit and receive in simulation with CRC and stuffing done in hardware.
- **RTL freeze at end of Dec 19.** Tag `rtl-freeze`. After this, RTL changes only for bugs found by tests, each logged. If the day slips, the freeze moves to Dec 21 at the latest. Past that, cut features instead.

### Day 6: Dec 20, prove and finish

- Blind protocol challenge: firmware-only protocols, each with tests, commit history showing `src/` unchanged since the freeze tag.
- Final harden, precheck, gate-level simulation of the full suite.
- Write-up drafted in full; diagrams, waveforms, GDS render.
- **Target: done on Dec 20.**

### Buffer: Dec 21 to Dec 24

- Absorb any slipped gate or usage-limit pause first.
- Then: owner review of the write-up, "Could" tier items, more blind-challenge protocols, optional video.
- **Dec 24: fully done.** Precheck green, write-up reviewed, everything on `main`.

### Slack: Dec 25 to Jan 16

No planned work. Use it only for:

- Re-running precheck weekly in case Tiny Tapeout changes the flow or action tag.
- Adding firmware-only protocols. Each one strengthens the blind challenge, because the RTL has then stayed frozen for weeks.
- Submitting: the owner flips the repo to public and submits once Jane Street posts the final form, **no later than Jan 16**. Jan 17 and 18 are emergency buffer only.

### Gates summary

| Gate | Date | Pass condition | If it fails |
|---|---|---|---|
| G1 | Dec 15 | Hardcaml design passes GDS and precheck | Switch to Verilog |
| G2 | Dec 17 | 8x4 harden, timing met at 60 MHz | Fewer engines, or 50 MHz |
| G3 | Dec 18 | Baseline protocols verified, both roles | Drop "Could" tier now |
| G4 | Dec 19 | USB low-speed in simulation | Ship USB as transmit-only, document it |
| Freeze | Dec 19 (Dec 21 at the latest) | RTL frozen and tagged | Cut features, not the freeze date |
| Done | Dec 20 target, Dec 24 hard | Precheck green, write-up done | Use the Dec 21 to 24 buffer |
| Ship | When the form is posted, by Jan 16 | Repo public, submitted | Use the Jan 17 to 18 buffer |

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
- **While the repo is private:** GitHub Free gives private repos 2,000 Actions minutes per month, and GitHub Pages (used by the template's `viewer` job) is not available. So:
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

`docs/writeup.md`, mirrored into `README.md` at submission. Written for an engineer who has never seen the project.

| # | Section | Contents |
|---|---|---|
| 1 | Summary | What Chameleon is, in one paragraph and one diagram. |
| 2 | Why this architecture | What PIO and PRU do well, where they stop, what we changed. |
| 3 | Architecture walkthrough | |
| 4 | ISA reference and two worked programs | |
| 5 | Protocol-neutral building blocks and the helper-by-protocol matrix | |
| 6 | Protocols demonstrated | Table with roles, rates, and waveforms decoded by sigrok. |
| 7 | The blind protocol challenge and its evidence | |
| 8 | Reverse-engineering features | Capture, sniff, passthrough. |
| 9 | Verification | Layers, numbers, coverage, mutation score, what we did not prove. |
| 10 | Physical design | Area use, timing, cell density, GDS render, SRAM integration notes. |
| 11 | Using the chip | Demo board quick start with MicroPython. |
| 12 | How it was built | The AI-assisted method, the owner's role, what worked and what did not. |
| 13 | Limitations and future work | |

---

## 12. Risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Late start (competitors began in September) | Certain | High | Six-day sprint with daily gates; cut from "Could" first |
| Compressed sprint hits wall-clock limits (harden runtime, Claude usage limits, owner review latency) | Medium | High | Parallel sessions, background and overnight hardening, the Dec 21 to 24 buffer, then three weeks of slack |
| Hardcaml slows development | Medium | High | Gate G1 with a Verilog fallback; keep blocks small; lean on expect tests |
| SRAM macro integration (power pins, LVS) | Medium | High | Harden the SRAM example on day 1; follow the linked walkthrough; use `ExtendPowerStripes` |
| Timing does not close at 60 MHz | Low to medium | Medium | Register the pin paths; G2 fallback to fewer engines or 50 MHz |
| Area overrun | Medium | Medium | Day-1 area study; FIFOs move to SRAM; helper pool shrinks |
| Private repo exhausts Actions minutes | Medium | Medium | Local hardening; CI hardening only at gates |
| Flow or action version changes before the deadline | Low | Medium | Watch Tiny Tapeout Discord; re-run precheck weekly |
| Windows line endings break scripts | Medium | Low | `.gitattributes` and `core.autocrlf false` from day one |
| Spaces in the local directory name break Make or EDA tools | Medium | Medium | Work through the `~/chameleon` symlink in WSL; quote paths in scripts; CI runs on GitHub's Linux runners, where the path has no spaces |
| No physical hardware for validation | Certain | Medium | Gate-level simulation, third-party oracles; state the limit honestly |
| Owner unavailable for a decision during the sprint | Low | Medium | Decisions batched daily with defaults; agents proceed on the recommended default when the owner is away and log it. The sprint ends before the holidays |
| Judging is subjective | Certain | High | Evidence for each criterion (section 4), strong write-up |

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

---

## 14. Decision log

| ID | Decision | Status | Date | Notes |
|---|---|---|---|---|
| D-01 | Project name **Chameleon**, top module `tt_um_vignesh_nagarajan_vn_chameleon` | Decided | 2026-12-04 | Owner choice |
| D-02 | HDL: **Hardcaml**, emitting Verilog | Decided, gated | 2026-12-04 | Fallback to Verilog if gate G1 fails on Dec 15 |
| D-03 | Clock target **60 MHz** | Decided | 2026-12-04 | 50 MHz fallback at gate G2 |
| D-04 | Engine count (4 proposed) | Open | | Confirm after the day-1 area study |
| D-05 | Host pins permanently reserved, or released after load | Open | | Default: reserved (simpler, safer) |
| D-06 | Program memory in SRAM macros or flops; macro size | Open | | Default: SRAM; decide in the area study |
| D-07 | Repo **private until submission**; changed: **public from 2026-12-20** | Decided, changed | 2026-12-20 | Owner made the repo public on 2026-12-20, after the RTL freeze, so GitHub Actions runs while the account's billing is blocked |
| D-08 | Standalone boot from SPI flash | Open | | Could tier; default no |
| D-09 | Stretch protocol order | Proposed | 2026-12-04 | CAN, JTAG/SWD, 1-Wire, WS2812, 10BASE-T TX, PS/2 |
| D-10 | Working copy in `Projects\Jane Street ASIC Comp`, tools in WSL2 | Decided | 2026-12-04 | Owner kept the local name with spaces; WSL works through the `~/chameleon` symlink (section 10.1) |
| D-11 | Commits without AI co-author trailers; AI use disclosed in the write-up | Decided | 2026-12-04 | Owner preference |
| D-12 | Golden model, assembler and host driver in Python | Decided | 2026-12-04 | Independent from the Hardcaml RTL; assembler also runs in MicroPython on the demo board |
| D-13 | ISA v1 encoding | Decided | 2026-12-14 | Owner accepted `docs/isa.md` v1 as the baseline. Changes follow the spec-first rule |
| D-14 | Compressed schedule: sprint Dec 15 to 20, fully done by Dec 24, submit by Jan 16 | Decided | 2026-12-04 | Owner commits full Claude usage to the sprint (section 9) |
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
| D-27 | Lanes in the chip: host lane config at `0x1200 + 0x80 l`, write-only; crossbar `XL` register at `0x1114` picks each lane input from the input pins, reset to no pin; lane flops on the asynchronous reset of D-26 | Provisional | 2026-12-20 | Owner asked for a one-hour finish sprint. Write-only config saves a read mux; a separate lane input select keeps the engine input selects unchanged |

---

## 15. Responsibilities

| Owner | Claude Code |
|---|---|
| Fill the sign-up form | All RTL, in Hardcaml |
| Install WSL2 and Docker Desktop (admin rights) | Golden model, assembler, host drivers, protocol programs |
| Answer decisions from section 14 | Tests, formal properties, oracles, CI workflows |
| Review the ISA (Dec 15) and the write-up (Dec 20 to 24) | Hardening runs, area and timing reports |
| Email Jane Street with any rules questions | Architecture docs, ISA reference, explainers, write-up drafts |
| Study the explainers enough to defend the design | Status and decision log upkeep |
| Flip the repo to public and submit through Jane Street's form | Submission checklist and final checks |

What Claude Code cannot do: test real silicon or physical boards, make the judgment calls reserved for the owner, fill in forms on the owner's behalf, or guarantee a win. Judging is subjective; the plan maximizes evidence for each criterion.

---

## 16. Status

**As of 2026-12-20, night (second sprint after the freeze).** GitHub Actions passes `gds` (GDS, precheck and gate level) on the `rtl-freeze` tag and on `main` with the B-01 fix, and `test` on every push. More firmware since the tag, each with a chip test and a judge written apart from the program: JTAG (TAP model and sigrok), SWD (debug-port model with an injected WAIT and parity error, and sigrok), PS/2 device (open-drain bus model, timing, sigrok) and WS2812. One test runs four protocols on four engines and both lanes at once; another sniffs UART through the crossbar and then alters it in transit. Mutation testing (`scripts/mutate.py`, `docs/mutation.md`): 37 of 50 engine block mutants killed by lockstep at first; a new lockstep test for every event flag and RX overflow raised it to 39 of 50. The survivors trace to lanes (not in the model), debug readback, a flag-register write path and one PC path. The harden with B-01 is clean: 0 DRC, 0 LVS, 0 antenna, setup slow +1.14 ns, hold +0.077 ns. Precheck on it: 10 of 10 checks pass. Gate level on it: 23 of 23 chip tests. Chip tests: 23 on RTL, 219 Python tests. Commits stay on `main`; the repo is now `Chameleon-ASIC`.

**Next:** close the remaining test gaps mutation found (lanes in the golden model, config readback in lockstep, the flag write path of mutants 8 and 29); owner review of the write-up; submission.

**As of 2026-12-20, evening (after the freeze).** The repo is public and GitHub Actions runs: `test` and `docs` pass on the `rtl-freeze` tag and on `main`. Firmware added after the freeze, each with a chip test: USB low-speed receive (`usb_ls_rx`, lane DPLL, NRZI, destuffing and CRC16 check; good and bad CRC from a 1% slow sender), CAN 2.0A transmit (`can_tx`, checked bit for bit against a separate encoder and by sigrok), and WS2812 (`ws2812`, engine only, timing inside the datasheet windows). The USB receive test found bug B-01 (below), fixed in `hw/`; that is the only RTL change since the tag. A harden with the fix was started on 2026-12-20; its results are not in yet. Gate G4 is now met in both directions.

**As of 2026-12-20, afternoon (one-hour sprint).** The lanes are in the chip (D-27, provisional). Lane 0 sends UART frames out of a pin, the pin loops back into lane 1, and the bytes and the sigrok decode match. USB low-speed transmit works in firmware: `programs/usb_ls/usb_ls_tx.cham` sends a DATA0 packet through lane 0 with NRZI, bit stuffing and CRC16 done by the lane, and sigrok's `usb_signalling` decoder reads it with a CRC16 that matches a separate Python implementation. Gate G4 is met for transmit only, which is the G4 fallback ("ship USB as transmit-only"). `scripts/check.sh` passes: 15 chip tests, 217 Python tests, 11 lockstep tests and the FIFO proof. A full `scripts/harden.sh` run with the lanes and the final settings (no resumed steps) closes: setup slack slow +1.26 ns, typical +6.87 ns, fast +10.13 ns; worst hold slack +0.093 ns (fast); 0 routing DRC errors, 0 LVS errors, 0 antenna violations; standard-cell utilization 49.8%. Warnings: 34 slew violations (slow corner) and 14 capacitance violations, against 20 and 6 before the lanes; the same 46 Magic illegal overlaps at the SRAM; no IR drop number yet. The SRAM power stripes step added 19 stripes per rail over the macro columns. Precheck passes all 10 checks, including KLayout DRC. All 15 chip tests pass on the gate-level netlist. The write-up draft is `docs/writeup.md`. **RTL frozen on 2026-12-20:** tag `rtl-freeze` on `a690066` (owner decision). From here `hw/` and `src/` change only for logged bug fixes; new protocols go in firmware for the blind challenge.

**As of 2026-12-19, end of day.** Gates G2 and G3 are met on the current layout. The 8x4 layout with the SRAM macro routes with 0 violations, LVS has 0 errors, no net violates the antenna rule, and setup and hold pass in all three corners at 60 MHz. UART, SPI and I2C pass all 12 chip tests on the gate-level netlist. The Tiny Tapeout precheck passes all 10 checks, including the KLayout design rules (2026-12-20). Known warnings: 20 slew and 6 capacitance violations, and 46 Magic illegal overlaps at the SRAM. The layout was finished by resuming the run after clock tree synthesis with the new setup margin; one full run of `scripts/harden.sh` with the final settings is still to do. Gate G4 and the RTL freeze, both due today, are not met, because the lanes are not built. The freeze can move to Dec 21 at the latest.

**Post-freeze bug fixes (allowed by the freeze rule, each logged):**

| # | Found by | Bug | Fix |
|---|---|---|---|
| B-01 | `chip_usb_ls_rx` (2026-12-20), the first test where the host drains the RX FIFO while the engine still pushes | The SPI target fetches the next read word after bit 24 of the current one. For `RX_FIFO` that fetch popped the FIFO, so a frame ending there lost the word. Any receive stream could drop data | Reads look at the head early and pop on the SCK edge where the host samples the word's first bit (`Host_spi.consume`). Expect test in `test_host_regs.ml` fails on the old logic. Needs a new harden |

**What blocked G2, and the fixes (D-26, `docs/explainers/06-making-it-route.md`):**

| Problem | Fix | Result |
|---|---|---|
| Metal3 congestion: 13,764 routing overflows with the crossbar | Area-driven synthesis, contexts in a ring, asynchronous reset | 0 overflows, 0 routing violations after detailed routing |
| SRAM read in the execute path, slow corner short of 60 MHz | Fetch two clocks ahead, decode, then register | SRAM access and decode are out of the execute path |
| Extracted wires slower than the estimate: slow corner short by 2.3 ns after routing | 6 ns setup margin in the pre-route resizer | Setup slack after routing: slow +1.44 ns, typical +7.05 ns, fast +10.39 ns. Worst hold slack +0.026 ns (fast) |
| IR drop report stopped on a short that is only in the SRAM's LEF view | Report turned off; the GDS was checked at all 17 places | No IR drop number exists yet |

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

**Waiting on the owner**

- Nothing to decide. On 2026-12-19 the owner delegated the open decisions: D-22, D-23 and D-25 are confirmed, V-21 and V-23 accepted, and V-24 ruled as R22 (start clears `IRQ_CODE`).
- GitHub Actions stays blocked by billing until January 2027. Every check runs locally until then.

**Not built yet**

- USB low-speed receive, handshake packets, and lanes in the golden model (the model's lanes are a stub, so lanes are not in lockstep).
- Capture unit.
- An IR drop number for the chip. OpenROAD needs the SRAM's Metal4 obstruction removed from its view first.
- UART RX framing-error detection and independent verification of the new programs. The SPI target needs multi-byte selections; the I2C programs need reads and variable-length messages. These programs need gate-level tests.

**Next**

- Check the harden with lanes: timing at 60 MHz, routing, LVS, precheck, then gate-level tests. If it closes, tag `rtl-freeze` (Dec 21 at the latest).
- After the freeze, in firmware only: USB receive, handshakes, more protocols for the blind challenge.
- Verification agent: UART RX and SPI controller programs, checked in the model, by the sigrok oracle and in lockstep.

---

## 17. Submission checklist

Flow and RTL:

- [ ] `info.yaml`: title, author, description, `language: Hardcaml`, `clock_hz: 60000000`, `tiles: "8x4"`, top module, every source file, full pinout
- [ ] `docs/info.md`: how it works, how to test, external hardware
- [ ] GDS action green, precheck green, at the `ttihp27a` action tag
- [ ] Gate-level simulation passing in CI
- [ ] Generated Verilog matches the Hardcaml source (CI check)

Docs and tools:

- [ ] Architecture doc, ISA doc, host interface doc
- [ ] Assembler, model, host driver, example programs, each with a README
- [ ] Verification write-up with numbers
- [ ] Blind protocol challenge evidence (freeze tag and later commits)
- [ ] AI usage section in the write-up

Shipping:

- [ ] `viewer` job re-enabled, Pages on
- [ ] Repo public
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
