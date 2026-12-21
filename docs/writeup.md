# Chameleon: a protocol emulator ASIC

**Draft, 2026-12-20.** Sections marked *Pending* wait on work that is not done yet. Every number here cites the report or test it comes from; numbers with no source get removed, not rounded.

## 1. Summary

Chameleon is a chip that learns digital protocols after fabrication. A host microcontroller loads small programs over SPI, and the chip then speaks UART, SPI or I2C, in either role, on any of its 19 protocol pins. It targets the Tiny Tapeout IHP SG13CMOS5L 130 nm shuttle at 8x4 tiles and 60 MHz, and is written in Hardcaml.

```mermaid
flowchart LR
  HOST[Host MCU<br/>SPI] --> HIF[Host interface<br/>and register map]
  HIF --> PMEM[(Program SRAM<br/>1024 x 32)]
  PMEM --> PIPE[4 engines<br/>time-sliced pipeline]
  HIF <--> FIFO[FIFOs per engine]
  FIFO <--> PIPE
  PIPE <--> LANES[2 lanes<br/>CRC, stuffer, codec, DPLL, sync]
  PIPE <--> XBAR[Pin crossbar]
  LANES <--> XBAR
  XBAR <--> PADS[19 protocol pins]
```

The design splits protocol work in two. **Engines** run control flow: framing, addressing, handshakes, timeouts. **Lanes** run the bit-level data path every clock: serializing, CRC, bit stuffing, line coding and clock recovery. Neither contains anything specific to one protocol.

## 2. Why this architecture

The RP2040's PIO shows that a few tiny state machines with good pin access can speak many protocols. It has limits that matter for a protocol emulator:

- **Every bit costs instructions.** CRC, bit stuffing and NRZI at USB rates do not fit.
- **No arithmetic.** Counting, comparing and checksums go back to the CPU.
- **Waits have no timeouts.** A stuck bus hangs a state machine.

A PRU (TI's programmable real-time unit) is a full CPU, but it also has no bit-level hardware.

Chameleon keeps PIO's model of small cycle-exact engines and changes three things. It adds an ALU, pattern waits with timeouts and cross-engine event flags. It moves bit-level work into configurable lanes. And it time-slices four engine contexts on one pipeline, so the engines share one SRAM program memory. Details: [architecture.md](architecture.md) section 2 (decision D-15).

## 3. Architecture walkthrough

**Engines.** Four contexts share one pipeline round-robin. Engine `e` issues in slot `e` of every 4 clocks, which is 15 M instructions per second each at 60 MHz. Each engine has a fractional clock divider (16.8 fixed point), so its tick rate is independent of the others. Program words are fetched two clocks ahead of the slot and decoded one clock ahead, so neither the SRAM nor the decoder is in the execute path.

**Context ring.** The contexts move one stage per clock through a ring, so no wide mux picks a context. The first version used muxed registers and could not be routed (section 10).

**Lanes.** Two identical lanes (D-16). Each has a 32-bit TX queue, a configurable CRC of up to 32 bits, a bit stuffer and destuffer, NRZ, NRZI and two Manchester codecs, a DPLL bit sampler and a 16-bit sync matcher. An engine selects a lane and drives it with `OUT lane`, `IN lane`, `LANE` and `WAIT lane`. Spec: architecture.md section 4.

**Crossbar.** Any engine pin, lane line, passthrough input or constant can drive any output pin, with inversion, open drain and per-pin output enable. Every input has a 2-flop synchronizer and an optional glitch filter of 1 to 8 clocks. Spec: architecture.md section 5, D-25.

**Host interface.** SPI mode 0, two commands (READ and WRITE), 32-bit words, everything memory-mapped. Spec: [host-interface.md](host-interface.md), D-23.

## 4. ISA and two worked programs

The instruction set is in [isa.md](isa.md). It has 32-bit instructions, PIO-style side-set and delay, `X` and `Y` registers with a small ALU, `WAIT` on pins, edges, patterns, flags, lane status or ticks with an optional timeout, and `EVT` for event flags.

UART transmit, from [programs/uart_tx](../programs/uart_tx/uart_tx.cham), times each bit in engine ticks:

```
.program uart_tx
.side_set 1
    set pindirs, 1, 1 side 1
.wrap_target
    pull block      side 1
    set x, 7        side 0 [1]
bitloop:
    out pins, 1
    jmp x--, bitloop
    nop             side 1
.wrap
```

The same job through a lane, from [programs/lane_uart](../programs/lane_uart/lane_uart_tx.cham), moves whole frames. The lane times every bit, so the engine's speed no longer sets the baud rate:

```
.program lane_uart_tx
    lane sel 0
    lane mode 1
.wrap_target
    pull block
    out lane, 10
.wrap
```

## 5. Protocol-neutral building blocks

| Protocol | CRC | Stuffer | Codec | DPLL | Sync |
|---|---|---|---|---|---|
| USB low-speed | CRC5, CRC16 | 6 ones | NRZI, differential | yes | `KJKJKJKK` |
| CAN | CRC15 | 5 identical | NRZ | yes (resync) | no |
| 10BASE-T | CRC32 | no | Manchester | yes | SFD |
| HDLC / SDLC | CRC16-CCITT | 5 ones | NRZ or NRZI | yes | flag `0x7E` |
| 1-Wire, SMBus PEC | CRC8 | no | NRZ | no | no |
| UART RX at high rates | no | no | NRZ | yes | start bit |
| IR, DALI, RF links | optional | no | Manchester | yes | preamble |

Source: architecture.md section 4.4. Each column is one register setting; nothing in the lane names a protocol.

## 6. Protocols demonstrated

| Protocol | Roles | Program | Model and lockstep | Chip pins (RTL) | Gate level | sigrok decode |
|---|---|---|---|---|---|---|
| UART | TX, RX | `uart_tx`, `uart_rx` | yes | yes | yes | yes |
| UART through lanes | TX, RX | `lane_uart_tx`, `lane_uart_rx` | no (model lanes are a stub) | yes | yes | yes |
| SPI | controller, target, streaming | `spi_controller`, `spi_stream`, `spi_target` | yes | yes | yes | yes |
| I2C | controller, target | `i2c_controller`, `i2c_target` | yes | yes | yes | yes |
| USB low-speed | TX and RX (DATA packets) | `usb_ls_tx`, `usb_ls_rx` | no (model lanes are a stub) | yes | TX yes, RX *Pending* | TX: `usb_signalling`, CRC16 checked separately. RX: packets built in Python, 1% slow sender, good and bad CRC |
| CAN 2.0A (after freeze) | TX | `can_tx` | no | yes | *Pending* | yes, `can`, plus every line bit against a separate CAN encoder |
| WS2812 (after freeze) | TX | `ws2812` | no | yes | *Pending* | no python output in sigrok; pulse widths checked against the datasheet |

"Gate level" means the chip test passed on the routed netlist of the 2026-12-20 layout with lanes: 15 of 15 (PLAN section 16).

Known limits of the programs: UART RX does not report framing errors; the SPI target takes one byte per selection; the I2C programs do writes only, with no repeated START.

## 7. The blind protocol challenge

The RTL was frozen on 2026-12-20 (tag `rtl-freeze`, public on GitHub). Every protocol since then is firmware and host code only. The git history is the evidence: `git log rtl-freeze.. -- hw/ src/` lists only logged bug fixes (B-01 below), and each new protocol arrives as a program, a README and a chip test.

| Protocol | After the freeze | What the chip had to offer |
|---|---|---|
| USB low-speed receive | yes | Lane: DPLL, NRZI decode, destuffing, sync match, CRC16 residue check |
| CAN 2.0A transmit | yes | Lane: CRC15 by register, stuffing after 5 identical bits; engine turns stuffing off for the fixed-form tail |
| WS2812 LEDs | yes | Engine only: side-set and delays shape each 1.25 us bit |

None of these needed a register, opcode or mode that names the protocol. CAN, for example, is a CRC polynomial, a stuff rule and 12 instructions.

Honest scope: CAN and USB low-speed appear in the helper matrix of section 5, so the lanes were designed with them in mind, though not with any CAN or USB specific logic. WS2812 was not considered at all during design.

## 8. Reverse-engineering features

*Pending.* The capture unit (logic-analyzer capture with triggers into a data SRAM) is not built. Passthrough with glitch filtering exists in the crossbar (source codes 40 to 52) and is tested through the chip pins.

## 9. Verification

Layers, from the spec outward:

| Layer | What it checks | Numbers | Source |
|---|---|---|---|
| Hardcaml expect tests | Every opcode, condition, wait source, timeout, stall, command, host register, crossbar source code, lane TX and RX | run in `scripts/check.sh` | `hw/test/` |
| Golden model | ISA semantics, written from the spec by an agent that never read the RTL | 216 pytest tests pass | `tools/tests/` |
| Lockstep | RTL engine block against the model, every output every clock | 11 tests; about 46,000 clocks; 50 random scenarios of 3,000 clocks for two extra seeds | `test/lockstep/`, PLAN 16 |
| Chip tests | The full chip through its pins, with the SRAM model and a Python SPI host | 18 tests | `test/` |
| sigrok oracle | Third-party protocol decoders read our waveforms | UART, SPI, I2C | `chameleon.oracle` |
| Formal | The engine FIFO against a shadow queue, for all inputs | proof and cover pass | `formal/fifo` |
| Gate level | The chip tests on the hardened netlist | 15 of 15 on the 2026-12-20 layout | `scripts/gl.sh` |

**Spec-isolated, dual-agent verification.** One agent wrote the RTL. A second agent wrote the ISA table, assembler, golden model and lockstep harness from the spec alone, without reading `hw/` or the generated Verilog. Every disagreement became a spec ruling. The log has 24 of them (V-01 to V-24 in [ai-log.md](ai-log.md)). Four were real disagreements where the model and the RTL had both built something defensible; the owner ruled all four for the RTL.

**What is not independent.** The protocol programs from 2026-12-18 on, the crossbar and the lanes were tested by sessions that had read the RTL. For those, only the sigrok decoders are an independent oracle. The model's lanes are a stub, so the lanes are not in lockstep.

**A bug the tests found after the freeze (B-01).** The USB receive test was the first where the host drains the RX FIFO while an engine is still pushing. It lost one word per read burst. The engine's debug registers showed the engine had pushed everything, which moved the search to the host side. The SPI target fetches the next read word early, while the current word is still shifting out, so the reply is ready in time. For the RX FIFO that early fetch was a pop, and a frame that ended there threw the word away. The fix pops on the SCK edge where the host samples the word's first bit. The first attempt popped on the falling edge instead, and the same test caught that too: SPI mode 0 has one more falling edge after the last bit. A new expect test fails on the old logic. Every earlier test read the FIFO only after the engine stopped, which is why none of them saw it.

*Pending:* mutation score, coverage numbers, formal properties beyond the FIFO.

## 10. Physical design

The 2026-12-20 layout with lanes, from one full run of `scripts/harden.sh` (PLAN section 16):

| Item | Result |
|---|---|
| Routing | 0 DRC errors |
| LVS | 0 errors |
| Antenna | no violating nets |
| Setup slack at 60 MHz | slow +1.26 ns, typical +6.87 ns, fast +10.13 ns |
| Hold slack | worst +0.093 ns (fast corner) |
| Tiny Tapeout precheck | 10 of 10 checks pass |
| Standard-cell use | 49.8% |
| Open warnings | 34 slew (slow corner), 14 capacitance, 46 Magic overlaps at the SRAM |

**Making it route** ([explainer 06](explainers/06-making-it-route.md), D-26). The first full layout had 13,764 Metal3 routing overflows. Most came from the PDK's default synthesis strategy, `DELAY 4`, whose buffer trees crowd the routing. Switching to area-driven synthesis removed the overflow on the old RTL. Rebuilding the engine contexts as a ring cut logic area by a further 19%. Moving SRAM access and decode out of the execute path, and a 6 ns setup margin in the pre-route resizer, closed timing in all corners.

**SRAM integration.** The program memory is the IHP `RM_IHPSG13_1P_1024x32` macro. Its power comes from a LibreLane plugin step adapted from Tiny Tapeout's SRAM example (D-24), with PDN stripes matched to the macro's power columns.

*Pending:* an IR drop number, a GDS render.

## 11. Using the chip

[docs/info.md](info.md) has the pinout and a quick start. In short: read `ID` at `0x1400`, write a program to address 0, write the engine config, start the engine and push data to its TX FIFO. `tools/chameleon/host.py` computes every address and config word.

## 12. How it was built

Claude Code wrote the RTL, tools, tests and documents; Codex took some protocol sessions. The owner made the design decisions from one question and a recommendation at a time, and kept a log of every decision (PLAN section 14) and every AI session ([ai-log.md](ai-log.md)). When the owner was away, agents took the recommended default, marked it provisional and logged it for review.

What worked: spec-first changes, the separate verification agent, and asking only for decisions. What did not: an early schedule that assumed hardening would be quick. The routing problem took most of a day.

## 13. Limitations and future work

- The capture unit is not built. USB covers data packets; handshakes and the device stack are host firmware still to write. CAN is transmit only, without arbitration.
- Lane configuration is write-only; the host must keep its own copy.
- No IR drop analysis yet; the SRAM's layout view blocks OpenROAD's report.
- The FIFOs are 2 entries deep (D-20), so the host refills often at high rates.
