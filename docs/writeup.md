# Chameleon: a protocol emulator ASIC

**2026-12-20, before the owner's final review.** Every number here cites the report or test it comes from; numbers with no source get removed, not rounded. Work that is not done is marked *Not done* or listed in section 13.

## 1. Summary

Chameleon is a chip that learns digital protocols after fabrication. A host microcontroller loads small programs over SPI, and the chip then speaks UART, SPI and I2C in either role, USB low-speed in both directions, JTAG, SWD, PS/2, CAN and WS2812, several at once, on any of its 19 protocol pins. It targets the Tiny Tapeout IHP SG13CMOS5L 130 nm shuttle at 8x4 tiles and 60 MHz, and is written in Hardcaml.

![Chameleon block diagram: host SPI interface, shared program SRAM, four engines on one pipeline, two lanes for bit-level work, and a crossbar to 19 pins](images/chameleon-block.svg)

The design splits protocol work in two. **Engines** run control flow: framing, addressing, handshakes, timeouts. **Lanes** run the bit-level data path every clock: serializing, CRC, bit stuffing, line coding and clock recovery. Neither contains anything specific to one protocol.

**Where each deliverable is.**

| The competition asks for | In this repo |
|---|---|
| RTL | `hw/src/` (Hardcaml); generated Verilog in `src/chameleon.v` |
| A passing GDS and precheck | `gds` workflow on GitHub; local harden, precheck and gate-level results in section 10 |
| Architecture and ISA | [architecture.md](architecture.md), [isa.md](isa.md), [host-interface.md](host-interface.md) |
| Toolchain and example programs | assembler, golden model and host library in `tools/chameleon/`; 15 programs in `programs/`, each with a README |
| Tests and verification write-up | `test/`, `tools/tests/`, `formal/`; section 9 |
| Protocols added after the design | section 7 (blind challenge), each one a program and a chip test |
| AI use | section 12 and [ai-log.md](ai-log.md) |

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
| UART | TX, RX with framing errors | `uart_tx`, `uart_rx` | yes | yes | yes | yes, including frames sigrok marks invalid |
| UART through lanes | TX, RX | `lane_uart_tx`, `lane_uart_rx` | no (model lanes are a stub) | yes | yes | yes |
| SPI | controller, target (any length), streaming | `spi_controller`, `spi_stream`, `spi_target` | yes | yes | yes | yes |
| I2C | controller and target: reads, writes, repeated START | `i2c_controller`, `i2c_transfer`, `i2c_target` | yes | yes | yes | yes, against a controller and a target model written from the I2C specification |
| USB low-speed | TX (token, data, handshake) and RX (DATA packets) | `usb_ls_tx`, `usb_ls_packets`, `usb_ls_rx` | lockstep | yes | yes | TX: `usb_signalling`, CRC16 checked separately; `usb_packet` checks the CRC5 (preset B) and CRC16 (preset A) of `usb_ls_packets`. RX: packets built in Python, 1% slow sender, good and bad CRC |
| CAN 2.0A (after freeze) | TX | `can_tx` | no | yes | yes | yes, `can`, plus every line bit against a separate CAN encoder |
| WS2812 (after freeze) | TX | `ws2812` | no | yes | yes | no python output in sigrok; pulse widths checked against the datasheet |
| JTAG (after freeze) | controller | `jtag` | no | yes | yes | yes, `jtag`: IDCODE, IR scan into BYPASS, against a TAP model |
| SWD (after freeze) | controller | `swd` | no | yes | yes | yes, `swd`: line reset, JTAG-to-SWD, DPIDR, write and read back, WAIT, read parity error, against a target model |
| PS/2 (after freeze) | device (keyboard) | `ps2_device` | no | yes | yes | yes, `ps2` (annotations): every frame and its parity, plus clock timing and host inhibit |
| Capture and replay (v1.4) | 8 pins in, 8 pins out | `capture`, `replay` | model | yes | no | yes: `uart` decodes the original line, the stored samples and the replay identically; one corrupted word changes the replay |

**Several protocols at once.** `test/test_concurrent_chip.py` runs four engines and both lanes together: USB low-speed transmit on lane 0, UART transmit from engine timing, UART receive on lane 1 (looped back from that transmitter), and WS2812 on a fourth pin. The four transfers overlap in time, and each line is decoded separately, by sigrok where it has a decoder. The engines share one pipeline, so this is the case most likely to show a slot or arbitration bug.

"Gate level" means the chip test passed on the routed netlist of the layout with the B-01 fix: 23 of 23 (PLAN section 16).

Earlier limits fixed on 2026-12-21: UART RX reports framing errors, the SPI target takes any number of bytes per selection, and both I2C programs do reads and repeated START. The "Gate level" column predates these changes; the new tests have run at RTL only.

## 7. The blind protocol challenge

The RTL was frozen on 2026-12-20 (tag `rtl-freeze`, public on GitHub). Every protocol since then is firmware and host code only. The git history is the evidence: `git log rtl-freeze.. -- hw/ src/` lists only logged bug fixes (B-01 below), and each new protocol arrives as a program, a README and a chip test.

| Protocol | After the freeze | What the chip had to offer |
|---|---|---|
| USB low-speed receive | yes | Lane: DPLL, NRZI decode, destuffing, sync match, CRC16 residue check |
| CAN 2.0A transmit | yes | Lane: CRC15 by register, stuffing after 5 identical bits; engine turns stuffing off for the fixed-form tail |
| WS2812 LEDs | yes | Engine only: side-set and delays shape each 1.25 us bit |
| JTAG controller | yes | Engine only: a two-instruction loop shifts host-built (TMS, TDI) vectors and returns TDO, the Xilinx Virtual Cable model |
| SWD controller | yes | Engine only, whole transactions on chip: turnaround cycles, a branch on the 3-bit ACK, write parity computed and read parity checked with the ALU, write data dropped after WAIT or FAULT |
| PS/2 device | yes | Engine only: open drain through output enables, odd parity with the ALU, waits out a host inhibit |

None of these needed a register, opcode or mode that names the protocol. CAN, for example, is a CRC polynomial, a stuff rule and 12 instructions.

Honest scope: CAN and USB low-speed appear in the helper matrix of section 5, so the lanes were designed with them in mind, though not with any CAN or USB specific logic. WS2812, JTAG, SWD and PS/2 were not considered at all during design.

## 8. Reverse-engineering features

The planned capture unit (logic-analyzer capture with triggers into a data SRAM) was cut to fit the area. Sniffing and a man in the middle still work, from the crossbar and firmware alone. `test/test_sniff_chip.py` puts the chip between two devices that talk UART:

1. **Passthrough and sniff.** The crossbar forwards device A's line to device B (source code 40, two-flop synchronizer, optional glitch filter). Engine 0 runs the ordinary `uart_rx` program on the same input, so the host reads `temp=21` while device B receives it unchanged.
2. **Man in the middle.** The host rewrites one crossbar register, so device B's pin now comes from engine 2's UART transmitter. The host forwards each sniffed byte and changes one field on the way. sigrok reads `temp=91` on device B's line.

The same pattern works for any protocol with a receive program. What is missing without the capture unit is a raw sample buffer: the host sees decoded data, not waveforms.

## 9. Verification

Layers, from the spec outward:

| Layer | What it checks | Numbers | Source |
|---|---|---|---|
| Hardcaml expect tests | Every opcode, condition, wait source, timeout, stall, command, host register, crossbar source code, lane TX and RX | run in `scripts/check.sh` | `hw/test/` |
| Golden model | ISA semantics, written from the spec by an agent that never read the RTL | 219 pytest tests pass (model, assembler, host library, oracle) | `tools/tests/` |
| Lockstep | RTL engine block against the model, every output every clock | 12 tests; about 46,000 clocks; 50 random scenarios of 3,000 clocks for two extra seeds | `test/lockstep/`, PLAN 16 |
| Chip tests | The full chip through its pins, with the SRAM model and a Python SPI host | 23 tests, one of them four protocols at once | `test/` |
| sigrok oracle | Third-party protocol decoders read our waveforms | UART, SPI, I2C, USB signalling, CAN, JTAG, SWD, PS/2 | `chameleon.oracle` |
| Protocol models | Targets written in the tests: JTAG TAP, SWD debug port with injected WAIT and parity errors, open-drain PS/2 bus, CAN and USB encoders | one per protocol | `test/` |
| Formal | The engine FIFO against a shadow queue, for all inputs | proof and cover pass | `formal/fifo` |
| Gate level | The chip tests on the hardened netlist | 23 of 23 on the layout with the B-01 fix | `scripts/gl.sh` |

**Spec-isolated, dual-agent verification.** One agent wrote the RTL. A second agent wrote the ISA table, assembler, golden model and lockstep harness from the spec alone, without reading `hw/` or the generated Verilog. Every disagreement became a spec ruling. The log has 24 of them (V-01 to V-24 in [ai-log.md](ai-log.md)). Four were real disagreements where the model and the RTL had both built something defensible; the owner ruled all four for the RTL.

**What is not independent.** The protocol programs from 2026-12-18 on, the crossbar and the lanes were tested by sessions that had read the RTL. The same session wrote each post-freeze program and the target model in its test (JTAG TAP, SWD debug port, PS/2 bus). For those, the sigrok decoders are the independent oracle, and every post-freeze protocol except WS2812 has one. The model's lanes are a stub, so the lanes are not in lockstep.

**A bug the tests found after the freeze (B-01).** The USB receive test was the first where the host drains the RX FIFO while an engine is still pushing. It lost one word per read burst. The engine's debug registers showed the engine had pushed everything, which moved the search to the host side. The SPI target fetches the next read word early, while the current word is still shifting out, so the reply is ready in time. For the RX FIFO that early fetch was a pop, and a frame that ended there threw the word away. The fix pops on the SCK edge where the host samples the word's first bit. The first attempt popped on the falling edge instead, and the same test caught that too: SPI mode 0 has one more falling edge after the last bit. A new expect test fails on the old logic. Every earlier test read the FIFO only after the engine stopped, which is why none of them saw it.

**Mutation testing.** `scripts/mutate.py` changes one operator at a time in the generated engine block (`&` to `|`, `==` to `!=`, a swapped mux, `+` to `-`) and runs the lockstep tests against the golden model. The first run of 50 random mutants, out of 1,524 sites, killed 37 (74%). Tracing the survivors showed that no test overflowed a FIFO or exercised every event flag. A new lockstep test, `lockstep_flags_and_overflow`, now does both. The same 50 mutants then gave 39 killed (78%). [mutation.md](mutation.md) lists every mutant and traces each survivor to the signal it drives. Of the 11 left, five sit on the lane command ports, which lockstep cannot see because the model's lanes are a stub. Two are on debug readback and two on a flag-register write path not yet tied to an instruction. One is on a program-counter path, and one may be equivalent. The hand classification was wrong once: a mutant called equivalent in the first run was killed by the new test.

*Not done:* coverage numbers, formal properties beyond the FIFO.

## 10. Physical design

Two layouts, each from one full run of `scripts/harden.sh` (PLAN section 16). The first is the frozen RTL. The second adds the B-01 fix and is the one to submit. GitHub Actions hardened both on its own runners (the `rtl-freeze` tag and `main` at the B-01 fix), and both passed GDS, precheck and the gate-level test.

| Item | `rtl-freeze` | With B-01 |
|---|---|---|
| Routing | 0 DRC errors | 0 DRC errors |
| LVS | 0 errors | 0 errors |
| Antenna | no violating nets | no violating nets |
| Setup slack at 60 MHz | slow +1.26 ns, typical +6.87 ns, fast +10.13 ns | slow +1.14 ns, typical +6.98 ns, fast +10.25 ns |
| Hold slack | worst +0.093 ns (fast corner) | worst +0.077 ns (fast corner) |
| Tiny Tapeout precheck | 10 of 10 checks pass | 10 of 10 checks pass |
| Gate-level chip tests | 15 of 15 | 23 of 23 |
| Standard-cell use | 49.8% | 49.5% |
| Open warnings | 34 slew (slow corner), 14 capacitance, 46 Magic overlaps at the SRAM | 11 slew (slow corner), 8 capacitance |

![The layout with the B-01 fix: the SRAM macro at bottom left, standard cells and routing over the rest of the 8x4 tiles](images/chameleon-layout.png)

**Making it route** ([explainer 06](explainers/06-making-it-route.md), D-26). The first full layout had 13,764 Metal3 routing overflows. Most came from the PDK's default synthesis strategy, `DELAY 4`, whose buffer trees crowd the routing. Switching to area-driven synthesis removed the overflow on the old RTL. Rebuilding the engine contexts as a ring cut logic area by a further 19%. Moving SRAM access and decode out of the execute path, and a 6 ns setup margin in the pre-route resizer, closed timing in all corners.

**SRAM integration.** The program memory is the IHP `RM_IHPSG13_1P_1024x32` macro. Its power comes from a LibreLane plugin step adapted from Tiny Tapeout's SRAM example (D-24), with PDN stripes matched to the macro's power columns.

*Not done:* an IR drop number (the SRAM's layout view blocks OpenROAD's report).

## 11. Using the chip

[docs/info.md](info.md) has the pinout and a quick start. In short: read `ID` at `0x1400`, write a program to address 0, write the engine config, start the engine and push data to its TX FIFO. `tools/chameleon/host.py` computes every address and config word. [adding-a-protocol.md](adding-a-protocol.md) walks through writing, loading and testing a new protocol.

## 12. How it was built

Claude Code wrote the RTL, tools, tests and documents; Codex took some protocol sessions. The owner made the design decisions from one question and a recommendation at a time, and kept a log of every decision (PLAN section 14) and every AI session ([ai-log.md](ai-log.md)). When the owner was away, agents took the recommended default, marked it provisional and logged it for review.

What worked: spec-first changes, the separate verification agent, and asking only for decisions. What did not: an early schedule that assumed hardening would be quick. The routing problem took most of a day.

## 13. Limitations and future work

| Area | Limitation |
|---|---|
| Reverse engineering | The capture unit is not built; sniffing gives decoded data, not raw samples. |
| USB and CAN | USB covers data packets; handshakes and the device stack are host firmware still to write. CAN is transmit only, without arbitration. |
| PS/2 | PS/2 is device to host only, and checks for a host inhibit only before a frame. |
| SWD | SWD has no overrun detection, and reports a missing reply without retrying. |
| JTAG | JTAG leaves every TAP sequence to the host. |
| Golden model | The golden model has no lanes, so lane logic is checked by chip tests and sigrok, not cycle by cycle. |
| Lanes | Lane configuration is write-only; the host must keep its own copy. |
| Physical design | No IR drop analysis yet; the SRAM's layout view blocks OpenROAD's report. |
| FIFOs | The FIFOs are 2 entries deep (D-20), so the host refills often at high rates. |
