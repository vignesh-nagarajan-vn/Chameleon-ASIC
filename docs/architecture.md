# Chameleon architecture v1

**Status: v1 baseline, accepted by the owner on 2026-12-14** (D-15, D-16), together with [isa.md](isa.md). Numbers marked "est." are estimates until the area study replaces them with synthesis results (rule: measure, do not guess).

## 1. Overview

```mermaid
flowchart LR
  HOST[RP2350 host<br/>SPI] --> HIF[Host interface]
  HIF --> PMEM[(Program SRAM<br/>1024 x 32)]
  HIF --> CFG[Config and status]
  HIF <--> FIFO[TX/RX FIFOs<br/>per engine]
  PMEM --> PIPE[Engine pipeline<br/>4 engine contexts, time-sliced]
  FIFO <--> PIPE
  PIPE <--> EV[Event flags F0-F7]
  PIPE <--> LANES[Lane 0, Lane 1<br/>CRC, stuffer, codec, DPLL, sync]
  PIPE <--> XBAR[Crossbar]
  LANES <--> XBAR
  XBAR <--> PADS[19 protocol pins]
  XBAR --> CAP[Capture] --> DMEM[(Data SRAM)]
  DMEM <--> HIF
```

Two levels of work:

- **Engines** run the protocol's control flow: framing, addressing, handshakes, timing. They are programmed in the Chameleon ISA.
- **Lanes** run the bit-level data path at up to the full clock rate: serializing, CRC, bit stuffing, line coding and clock recovery. They are configured, not programmed, and contain nothing specific to any one protocol.

This split is what PIO lacks. A PIO state machine spends instructions on every bit, so CRC and stuffing at USB rates are out of reach. A PRU is a full CPU but has no bit-level hardware either.

## 2. Execution model (decision D-15)

Four engine contexts share one execution pipeline, round-robin. Engine `e` owns issue slot `e` of every 4 clocks, so each engine can issue up to 15 M instructions per second at 60 MHz.

Why:

- A single-port SRAM macro serves one fetch per clock. Four engines at full rate need four macros (or two dual-port ones).
- One decoder, one ALU and one shifter serve all four engines. Each context is only its registers.
- One shared 1024-word memory lets a long program (USB) and short ones (UART) share space instead of each engine having a fixed quarter.
- Engines stay cycle-exact: an engine's slot timing never depends on what the others do.

Measured macro sizes (IHP SG13CMOS5L LEF files, PDK `e73adb40`, against a die of about 1.0 mm²):

| Option | Macros | Area |
|---|---|---|
| Time-sliced (this proposal) | 1 x `1P_1024x32` (416.6 x 336.5 um) | 0.140 mm² |
| Time-sliced, smaller | 1 x `1P_512x32` (416.6 x 191.3 um) | 0.080 mm² |
| Independent, 256 words each | 4 x `1P_256x32` (416.6 x 118.8 um) | 0.198 mm² |
| Independent, 2 dual-port | 2 x `2P_256x32` (702.8 x 137.0 um) | 0.193 mm² |

So independent engines cost about 0.06 mm² more SRAM (6% of the die) plus three more decoders and ALUs, and give each engine 4x the instruction rate but a fixed 256-word program space. The memory cost alone does not decide it; the logic cost comes from the area study. The owner chose time-slicing (D-15).

Bit-rate work that needs more than 15 M instructions per second runs in the lanes, which operate every clock.

**Pipeline.** Slot `e` at clock `4k + e`: the program SRAM is read for engine `e` two clocks earlier and the word is registered one clock earlier, so the instruction is ready at its slot and the SRAM access time is not in the execute path. Execute and write-back complete in the slot clock. A stalled instruction is re-fetched (or held) and re-evaluated at the engine's next tick.

**Context storage is a ring.** The four contexts and their config registers move one stage per clock. Stage `p` holds engine `(slot + p) mod 4`, so the pipeline always reads stage 0 and writes stage 3, and the program fetch reads the PC in stage 2. No mux selects a context and no result bus reaches four of them. The earlier version, with fixed registers and 4:1 muxes, was too congested to route. Timing seen from outside is the same. Pin registers, sticky bits and FIFOs stay in place. The cost: an engine's state is at the read point only in its own slot, so a host read of an engine register waits 1 to 4 clocks, and the context flops switch every clock.

**Host access to program memory** uses the fetch slot of a halted engine. If no engine is halted, the access waits. A host never needs to write the program of a running engine, so this costs nothing in practice and keeps running engines cycle-exact.

## 3. Engines

State, instructions and timing: [isa.md](isa.md). Hardware per context (est.): about 170 flops (PC, X, Y, OSR, ISR, counters, stack, divider accumulator, config).

**FIFOs.** Each engine has a TX FIFO (host to engine) and an RX FIFO (engine to host), 32 bits wide, 2 entries deep (decision D-20, to save area; deeper FIFOs return if area is left at the end). The TX FIFO of an engine can instead be fed from another engine's RX FIFO (`FIFO_LINK` config). This lets two engines bridge protocols (UART in, SPI out) with no host traffic.

**Event flags.** 8 shared flags. Any engine can set, clear, wait on or branch on any flag. They synchronize engines: a clock engine and a data engine for SPI, or a sniffer that triggers capture.

**Debug.** The host can halt, single-step (one tick) and resume each engine, set one breakpoint address per engine, and read PC, X, Y, ISR, OSR and status.

### 3.1 Engine block interface (RTL, day 2)

`hw/src/engine_block.ml` holds the four contexts, their FIFOs and config registers, and the pipeline. The host SPI block (day 3) drives these ports; the memory map in `host-interface.md` will be built on them.

- **Clocks.** Clock 0 is the first clock after reset is released. Engine `e` owns slot clocks `4k + e`. `CYCLES` reads `c` in clock `c` (R8).
- **Commands.** `start`, `stop` and `resume` are one-clock pulses per engine. A command in clock `c` takes effect in the engine's first slot clock `s > c`. There, start loads the reset state of isa.md section 1 (`PC = ENTRY`, prior input sample 0, all other context state 0 except pin values and output enables, which start keeps, R17) and sets RUNNING; if several commands are pending, start wins over stop, which wins over resume (R15); resume sets RUNNING and clears the divider accumulator; stop sets STOPPED and keeps all state. Nothing executes in `s`; the first issue after start or resume is at `s + 4` (R11). Start clears `IRQ_CODE` and the sticky `IRQ` and `RX_OVERFLOW` bits (R22) but not the FIFOs; `fifo_clear` empties both FIFOs of an engine.
- **Run states** (STATUS bits 2:0): 0 STOPPED (after reset), 1 RUNNING, 2 HALTED, 3 ILLEGAL, 4 STACK.
- **Pins.** An engine's pin and output-enable registers change at the end of the slot clock `c`, so the block output shows them from `c + 1`; the crossbar register adds one clock (pad at `c + 2`). The block samples `pins_in` in the slot clock; the crossbar supplies the 3 clocks of input latency.
- **FIFOs.** 2 x 32 bits each (D-20). A host push or pop in clock `c` is visible to the engine from `c + 1`, and an engine pop or push in its slot clock is visible to the host from the next clock. A push to a full FIFO is ignored.
- **Program memory.** One single-port read per clock: the fetch for the engine whose slot is two clocks later. A host write takes the port only in a clock where that engine will not execute (not RUNNING, or a start or stop is pending), and is acknowledged in that clock.

Config registers, per engine (written with `cfg_engine`, `cfg_addr`, 32-bit `cfg_data`; reset values per R9):

| Addr | Bits |
|---|---|
| 0 | `ENTRY` 9:0 |
| 1 | `WRAP_BOTTOM` 9:0, `WRAP_TOP` 25:16 |
| 2 | `DIV` 23:0 (stored as written, below 1.0 acts as 1.0, R10) |
| 3 | `OUT_RIGHT` 0, `IN_RIGHT` 1, `AUTOPULL` 2, `AUTOPUSH` 3, `PULL_BITS` 5:4, `PUSH_BITS` 7:6 (0: 32, 1: 8, 2: 16, 3: 32), `SIDE_BASE` 10:8, `SIDE_COUNT` 13:12, `OUT_BASE` 18:16, `IN_BASE` 22:20 |

Debug read port (`dbg_engine`, `dbg_reg`, combinational): 0 `PC`, 1 `X`, 2 `Y`, 3 `OSR`, 4 `ISR`, 5 STATUS, 6 `TMO`, 7 `IRQ_CODE` in 15:8 and delay ticks left in 4:0. STATUS: 2:0 run state, 3 stalled, 4 `Z`, 5 `C`, 6 `T`, 7 `LSEL`, 13:8 `osr_bits`, 21:16 `isr_bits`, 25:24 stack depth, 26 `RX_OVERFLOW`, 27 `IRQ`.

Trace port (for lockstep): in each clock, `trace_tick` marks a tick of the slot's engine, `trace_issue` the first evaluation of an instruction, `trace_retire` its completion, with `trace_engine` and `trace_pc`.

**Port list** (module `chameleon_engine_block`; lists such as `pins_in` appear in Verilog as `pins_in0` to `pins_in3`). This answers V-22.

| Port | Dir | Bits | Meaning |
|---|---|---|---|
| `clock` | in | 1 | 60 MHz clock |
| `clear` | in | 1 | Asynchronous reset, active high, released in step with the clock (the chip synchronizes `rst_n`). Clock 0 is the first clock with `clear` low |
| `cfg_we`, `cfg_engine`, `cfg_addr`, `cfg_data` | in | 1, 2, 2, 32 | Config register write, taking effect at the end of the clock |
| `start`, `stop`, `resume` | in | 4 each | Command pulses, one bit per engine |
| `sticky_clear` | in | 4 | Clears the engine's sticky `IRQ` and `RX_OVERFLOW` at the end of the clock |
| `fifo_clear` | in | 4 | Empties both FIFOs of the engine at the end of the clock |
| `tx_push`, `tx_data` | in | 4, 32 | Host push into a TX FIFO |
| `rx_pop` | in | 4 | Host pop of an RX FIFO; the popped word is `rx_data` in the same clock |
| `pm_we`, `pm_re`, `pm_addr`, `pm_data` | in | 1, 1, 10, 32 | Host program memory request, held until `pm_ack` |
| `host_flag_set`, `host_flag_clr` | in | 8, 8 | Host event flag writes (R12, R19) |
| `pins_in` | in | 4 x 8 | Engine input pins, from the crossbar |
| `lane0_*`, `lane1_*` | in | | Lane status, from the lanes (section 4.3); tie to 0 without lanes |
| `pmem_dout` | in | 32 | Program SRAM read data |
| `dbg_engine`, `dbg_reg` | in | 2, 3 | Debug read select |
| `pins_out`, `pins_oe` | out | 4 x 8 | Engine pin values and output enables |
| `state` | out | 4 x 3 | Run state per engine |
| `irq`, `rx_overflow` | out | 4, 4 | Sticky bits per engine |
| `irq_code` | out | 4 x 8 | Code of the last `IRQ` per engine |
| `tx_full`, `rx_empty` | out | 4, 4 | FIFO flags |
| `tx_level`, `rx_level` | out | 4 x 2 | FIFO levels, 0 to 2 |
| `rx_data` | out | 4 x 32 | Head of each RX FIFO |
| `flags` | out | 8 | Event flags |
| `cycles` | out | 32 | `CYCLES` (R8) |
| `cfg_rdata` | out | 32 | Config register `cfg_addr` of engine `cfg_engine`, combinational, in the write layout |
| `pm_ack`, `pm_rdata` | out | 1, 32 | Host program memory grant, and read data one clock after a read grant |
| `pmem_men`, `pmem_wen`, `pmem_ren`, `pmem_addr`, `pmem_din` | out | | Program SRAM port (IHP macro convention: active high, registered read) |
| `lc_*` | out | | Lane commands (section 4) |
| `dbg_data` | out | 32 | Debug read data, combinational |
| `trace_*` | out | | Trace port, above |
| `slot_cfg`, `slot_dbg`, `slot_rx` | out | 32 each | Config register `cfg_addr`, debug register `dbg_reg` and RX FIFO head of the engine that owns the current slot (`trace_engine`). The host interface reads engine state here |

**Host program memory access.** The host holds `pm_we` or `pm_re` with `pm_addr` (and `pm_data` for a write) until `pm_ack`. `pm_ack` is high in a clock where the port is free: the engine whose slot is two clocks later will not execute (not RUNNING, or a start or stop is pending). A write is done at the end of that clock. A read's data is on `pm_rdata` in the next clock. If all engines run, `pm_ack` never comes; the host interface gives up after 4 clocks (host-interface.md 3.1).

**Host flag writes.** `host_flag_set` and `host_flag_clr` in clock `c` change the flags at the end of `c`, so engines see them from `c + 1` (R19). A set from either side wins over a clear from either side in the same clock (R12, R19).

Not yet built: single-step, breakpoints, `FIFO_LINK`.

## 4. Lanes

Two identical lanes. An engine addresses one lane at a time (`LSEL`). Any engine may use any lane.

### 4.1 Data path

```mermaid
flowchart LR
  subgraph TX
    Q[TX queue<br/>32 bits] --> CT[CRC tap] --> ST[Bit stuffer] --> EN[Line encoder] --> OV[Line override] --> TXO[line_p, line_n, oe]
  end
  subgraph RX
    RXI[line_p, line_n] --> DP[DPLL bit sampler] --> DE[Line decoder] --> DS[Destuffer] --> CR[CRC tap] --> SY[Sync matcher] --> RB[RX buffer<br/>32 bits]
  end
```

- **Bit clock.** Each lane has a 16.8 divider (`LDIV`, in clocks, at least 2.0) that sets the nominal bit period. TX uses it directly. RX uses it as the DPLL's nominal period.
- **TX queue.** Engines append bits with `OUT lane, n` and `LANE crc emit`. The lane sends one bit per bit period while bits are queued. When the queue runs empty the encoder holds the idle state.
- **CRC.** Any polynomial up to 32 bits: `CRC_WIDTH`, `CRC_POLY`, `CRC_INIT`, `CRC_XOROUT`, reflect in and out. Bit-serial, one bit per lane bit. Separate TX and RX registers. `CRC_OK` compares the RX register against `CRC_RESIDUE`.
- **Stuffer.** After `STUFF_N` (1 to 15) consecutive bits of the counted kind (ones, zeros, or identical bits), insert the complement. The destuffer removes it and flags `STUFF_ERR` when a run is longer than allowed.
- **Codec.** NRZ, NRZI (a 0 is a transition, as in USB), Manchester in both conventions. A Manchester bit uses two half-bit periods, so `LDIV` is the half-bit period in that mode.
- **Differential.** `line_n` is driven as the complement of `line_p`, except during forced `SE0`. On RX, `SE0` is both lines low.
- **DPLL.** Re-centers its sample point on every received edge within a window around the expected edge, so long runs without edges (bounded by stuffing) are sampled at mid-bit.
- **Sync.** After `LANE rx arm`, received bits are discarded until the last 16 bits match `SYNC_PATTERN` under `SYNC_MASK` (if enabled). Bits after the match go into the RX buffer.

### 4.2 MODE register (written by `LANE mode`)

| Bit | Name | Meaning |
|---|---|---|
| 0 | `tx_en` | TX path running |
| 1 | `rx_en` | RX path running |
| 2 | `crc_tx` | Feed sent data bits to the TX CRC |
| 3 | `crc_rx` | Feed received data bits to the RX CRC |
| 4 | `stuff` | Stuffing and destuffing on |
| 6:5 | `codec` | 0 NRZ, 1 NRZI, 2 Manchester (0 = high then low, IEEE 802.3), 3 Manchester (G. E. Thomas) |
| 7 | `diff` | Differential pair on `line_p` and `line_n` |
| 8 | `sync` | Sync pattern search after `rx arm` |
| 9 | `loop` | TX output feeds RX internally (self-test) |
| 10 | `rx_inv` | Invert received line |
| 11 | `tx_inv` | Invert sent line |
| 14:12 | reserved | Write 0 |

Other lane parameters (`LDIV`, CRC, `STUFF_N`, stuff kind, sync pattern, `IDLE_BITS`) are host-written registers, because they do not change during a protocol.

### 4.3 Status bits (`WAIT lane`, `JMP lane`)

| Bit | Name | True when |
|---|---|---|
| 0 | `TX_IDLE` | TX queue empty and last bit fully sent |
| 1 | `TX_READY` | TX queue has room for 8 bits |
| 2 | `RX_AVAIL` | RX buffer holds at least 8 bits |
| 3 | `SYNC` | Sync pattern matched since `rx arm` |
| 4 | `SE0` | Both RX lines low (differential mode) |
| 5 | `RX_IDLE` | No RX edge for `IDLE_BITS` bit periods |
| 6 | `STUFF_ERR` | Stuff violation since `rx arm` (sticky) |
| 7 | `CRC_OK` | RX CRC equals the residue |

### 4.4 Helper by protocol

| Protocol | CRC | Stuffer | Codec | DPLL | Sync |
|---|---|---|---|---|---|
| USB low-speed | CRC5, CRC16 | 6 ones | NRZI, differential | yes | `KJKJKJKK` |
| CAN | CRC15 | 5 identical | NRZ | yes (resync) | no |
| 10BASE-T | CRC32 | no | Manchester | yes | SFD |
| HDLC / SDLC | CRC16-CCITT | 5 ones | NRZ or NRZI | yes | flag `0x7E` |
| 1-Wire, SMBus PEC | CRC8 | no | NRZ | no | no |
| UART RX at high rates | no | no | NRZ | yes | start bit by engine |
| IR, DALI, RF links | optional | no | Manchester | yes | preamble |

## 5. Crossbar and pins

Chip pins: 5 inputs (`ui_in[4:0]`), 6 outputs (`uo_out[5:0]`), 8 bidirectional (`uio[7:0]`). The host interface reserves `ui_in[7:5]` and `uo_out[7:6]` (D-05 default: always reserved).

Each output-capable pin has a crossbar entry:

| Field | Meaning |
|---|---|
| `src` | Engine `e` pin `k` (32 choices), lane `l` `line_p`/`line_n` (4), passthrough from any input-capable pin (13), constant 0 or 1 |
| `oe_src` | Same source space for the output enable (bidirectional pins only); constant 1 for plain outputs |
| `od` | Open drain: drive low when the value is 0, release (oe = 0) when 1. Used for I2C and 1-Wire |
| `inv` | Invert the value |

Each engine has 8 input selects and each lane 2, each choosing any of the 13 input-capable pins (inputs and bidirectional pins, which read the pad even while driving). Every input passes a 2-flop synchronizer and an optional glitch filter (value must be stable for 1, 2, 4 or 8 clocks).

**Latency (part of the cycle-exact contract).** An engine pin value or output enable written in its slot clock `c` reaches the pad at clock `c + 2`. A pad value is seen by an engine sampling at clock `c` if it was present at `c - 3` with the filter off; a glitch filter of N clocks adds N clocks to that (ruling V-13). The model and RTL are checked against these exact numbers.

### 5.1 Crossbar details (D-25)

These fill gaps in the table above. The register layout is in host-interface.md section 3.4.

- **Output path.** `value = source XOR inv`. With `od` off, the pad is driven with `value` while the selected output enable is 1. With `od` on, the pad drives 0 while the selected output enable is 1 and `value` is 0, and is released otherwise. `inv` acts before `od`.
- **Output enable source.** For an engine source, `oe_src` selects that engine pin's output enable, not its value. For a lane source it selects the lane's `oe`. Passthrough and constants mean the same as in `src`.
- **Input path.** Pad, 2 synchronizer flops, glitch filter, input select, 1 register, engine.
- **Passthrough** takes the input after the synchronizer and filter, so a pad change reaches the output pad 3 clocks later with the filter off.
- **Glitch filter.** Set per input-capable pin. With a filter of N clocks, the output takes a new value once the synchronized input has differed from it for N clocks in a row. A shorter pulse has no effect.
- **Reset map.** `uo_out[5:0]` is engine 0 pins 5 to 0. `uio[7:0]` is engine 1 pins 7 to 0 with that engine's output enables. Every engine sees `ui_in[4:0]` on inputs 4 to 0 and `uio[2:0]` on inputs 7 to 5. Filters are off. No bidirectional pin drives after reset, because engine output enables reset to 0.
- **Changing a route** takes effect at the end of the write's clock and can glitch the pad. Configure routes before starting the engines that use them.
- **Lanes.** Lane sources read 0 until the lanes exist.

## 6. Host interface

SPI target, mode 0, `HOST_CS_N`, `HOST_SCK`, `HOST_MOSI` on `ui_in[7:5]`, `HOST_MISO` on `uo_out[7]`, `HOST_IRQ` on `uo_out[6]`. SCK up to 5 MHz (D-23), sampled with the 60 MHz clock. Frame: 1 command byte (READ or WRITE), 16-bit word address, 32-bit data words with auto-increment. Commands, memory map and register layout: `docs/host-interface.md`.

## 7. Capture

Samples up to 8 selected pins into data SRAM every `CAP_DIV` clocks, with a trigger on a pin pattern, an edge or an event flag, pre- and post-trigger depth, and a change-only mode that stores (value, time delta) pairs. Details on day 5.

## 8. Area (measured for the engine block)

Yosys 0.71 synthesis mapped to the IHP SG13CMOS5L standard cells, typical corner (`sg13cmos5l_stdcell_typ_1p20V_25C.lib`), with `scripts/area.sh`. Reports: `docs/area/`. Cell counts are before placement, so they exclude clock tree, buffering and fill.

| Block | Cells | Flops | Area (mm²) | Source |
|---|---|---|---|---|
| Engine block: 4 contexts, pipeline, config, FIFOs | 15,344 | 1,926 | 0.217 | measured (with the host ports and config read port; 14,930 before) |
| of which 8 FIFOs (2 x 32 bits each, D-20) | 2,504 | 544 | 0.045 | measured (8 x one FIFO) |
| of which contexts, pipeline, config, debug | about 12,430 | 1,382 | 0.169 | difference |
| Gate G1 top (UART) | 201 | 45 | 0.004 | measured, replaced later |
| Chip top: engine block, host SPI, register map, crossbar | 20,020 + SRAM | 2,608 | 0.289 logic, 0.429 with SRAM | measured |
| of which host SPI, register map and pin registers | about 365 | 275 | about 0.017 | difference (estimate was 2,000) |
| 2 lanes | 5,000 | | | est. |
| of which crossbar and input conditioning | about 4,310 | 407 | about 0.055 | difference to the fixed pin map (estimate was 2,500) |
| Capture | 1,000 | | | est. |
| **Total** | **about 26,000** against about 32,000 | | | |
| Program SRAM `1P_1024x32` | macro | | 0.140 | LEF |

Findings:

- The engine block is 47% of the cell guide, against an estimate of 11,500 (pipeline, contexts and FIFOs). Contexts and pipeline came in at about 12,400 against 8,500.
- Flops are 44% of the block's area: one `dfrbpq_1` is about 49 um².
- The owner chose 2-deep FIFOs (D-20, 2026-12-14) over SRAM FIFOs and fewer contexts. Against the 4-deep build (17,525 cells, 2,462 flops, 0.257 mm²) this saved 2,595 cells, 536 flops and 0.043 mm².

