# Chameleon architecture v1

**Status: v1 baseline, accepted by the owner on 2026-12-14** (D-15, D-16), together with [isa.md](isa.md). **v1.4 changes accepted on 2026-12-20 (D-28):** engine loads and stores on the program memory (sections 2, 3.1 and 7) and a second CRC preset per lane (sections 3.1 and 4.5). Numbers marked "est." are estimates until the area study replaces them with synthesis results (rule: measure, do not guess).

## 1. Overview

```mermaid
flowchart LR
  HOST[RP2350 host<br/>SPI] --> HIF[Host interface]
  HIF <--> PMEM[(Program and data SRAM<br/>1024 x 32)]
  HIF --> CFG[Config and status]
  HIF <--> FIFO[TX/RX FIFOs<br/>per engine]
  PMEM <-->|fetch, LD, ST| PIPE[Engine pipeline<br/>4 engine contexts, time-sliced]
  FIFO <--> PIPE
  PIPE <--> EV[Event flags F0-F7]
  PIPE <--> LANES[Lane 0, Lane 1<br/>CRC, stuffer, codec, DPLL, sync]
  PIPE <--> XBAR[Crossbar]
  LANES <--> XBAR
  XBAR <--> PADS[19 protocol pins]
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

**Pipeline.** Slot `e` at clock `4k + e`: the program SRAM is read for engine `e` two clocks earlier. The word is decoded and registered one clock earlier, so the instruction is ready at its slot and neither the SRAM access time nor the decode is in the execute path. Execute and write-back complete in the slot clock. A stalled instruction is re-fetched (or held) and re-evaluated at the engine's next tick.

**Context storage is a ring.** The four contexts and their config registers move one stage per clock. Stage `p` holds engine `(slot + p) mod 4`, so the pipeline always reads stage 0 and writes stage 3, and the program fetch reads the PC in stage 2. No mux selects a context and no result bus reaches four of them. The earlier version, with fixed registers and 4:1 muxes, was too congested to route. Timing seen from outside is the same. Pin registers, sticky bits and FIFOs stay in place. The cost: an engine's state is at the read point only in its own slot, so a host read of an engine register waits 1 to 4 clocks, and the context flops switch every clock.

**Host access to program memory** uses the fetch slot of a halted engine. If no engine is halted, the access waits. A host never needs to write the program of a running engine, so this costs nothing in practice and keeps running engines cycle-exact.

**Engine loads and stores (v1.4, D-28).** An `LD` or `ST` issued in slot clock `s` uses the engine's own next fetch clock, `s + 2`, for its data access instead of a fetch. The instruction then completes on the engine's next tick without a new fetch, and the instruction after it is fetched as usual two clocks before its slot. Each engine owns its fetch clocks, so a data access never delays another engine or the host, and the memory needs no second port. The word an `LD` reads is held per engine until its completion tick, also across a stop (isa.md section 4.7). There is no separate data memory: programs and data share the 1024 words, which today's programs use less than half of.

## 3. Engines

State, instructions and timing: [isa.md](isa.md). Hardware per context (est.): about 170 flops (PC, X, Y, OSR, ISR, counters, stack, divider accumulator, config).

**FIFOs.** Each engine has a TX FIFO (host to engine) and an RX FIFO (engine to host), 32 bits wide, 2 entries deep (decision D-20, to save area; deeper FIFOs return if area is left at the end). Two engines bridge protocols (PS/2 in, USB out) with no host traffic through a mailbox in program memory: one engine stores a word with `ST` and sets an event flag, the other waits on the flag and loads the word with `LD`. This replaces the `FIFO_LINK` option planned in v1, which was never built.

**Event flags.** 8 shared flags. Any engine can set, clear, wait on or branch on any flag. They synchronize engines: a clock engine and a data engine for SPI, a mailbox between two engines, or a sniffer that triggers a capture engine.

**Debug.** The host can halt, single-step (one tick) and resume each engine, set one breakpoint address per engine, and read PC, X, Y, ISR, OSR and status.

### 3.1 Engine block interface (RTL, day 2)

`hw/src/engine_block.ml` holds the four contexts, their FIFOs and config registers, and the pipeline. The host SPI block (day 3) drives these ports; the memory map in `host-interface.md` will be built on them.

- **Clocks.** Clock 0 is the first clock after reset is released. Engine `e` owns slot clocks `4k + e`. `CYCLES` reads `c` in clock `c` (R8).
- **Commands.** `start`, `stop` and `resume` are one-clock pulses per engine. A command in clock `c` takes effect in the engine's first slot clock `s > c`. There, start loads the reset state of isa.md section 1 (`PC = ENTRY`, prior input sample 0, all other context state 0 except pin values and output enables, which start keeps, R17) and sets RUNNING; if several commands are pending, start wins over stop, which wins over resume (R15); resume sets RUNNING and clears the divider accumulator; stop sets STOPPED and keeps all state. Nothing executes in `s`; the first issue after start or resume is at `s + 4` (R11). Start clears `IRQ_CODE` and the sticky `IRQ` and `RX_OVERFLOW` bits (R22) but not the FIFOs; `fifo_clear` empties both FIFOs of an engine.
- **Run states** (STATUS bits 2:0): 0 STOPPED (after reset), 1 RUNNING, 2 HALTED, 3 ILLEGAL, 4 STACK.
- **Pins.** An engine's pin and output-enable registers change at the end of the slot clock `c`, so the block output shows them from `c + 1`; the crossbar register adds one clock (pad at `c + 2`). The block samples `pins_in` in the slot clock; the crossbar supplies the 3 clocks of input latency.
- **FIFOs.** 2 x 32 bits each (D-20). A host push or pop in clock `c` is visible to the engine from `c + 1`, and an engine pop or push in its slot clock is visible to the host from the next clock. A push to a full FIFO is ignored.
- **Program memory.** One single-port access per clock, for the engine whose slot is two clocks later: its fetch, or its data access if it issued `LD` or `ST` in its last slot (v1.4).
- **Host program memory writes** take the port only in a clock where that engine will not execute (not RUNNING, or a start or stop is pending) and has no `LD` or `ST` data access due in that clock, and are acknowledged in that clock. So host and engine accesses never meet (RTL-01).

Config registers, per engine (written with `cfg_engine`, `cfg_addr`, 32-bit `cfg_data`; reset values per R9):

| Addr | Bits |
|---|---|
| 0 | `ENTRY` 9:0 |
| 1 | `WRAP_BOTTOM` 9:0, `WRAP_TOP` 25:16 |
| 2 | `DIV` 23:0 (stored as written, below 1.0 acts as 1.0, R10) |
| 3 | `OUT_RIGHT` 0, `IN_RIGHT` 1, `AUTOPULL` 2, `AUTOPUSH` 3, `PULL_BITS` 5:4, `PUSH_BITS` 7:6 (0: 32, 1: 8, 2: 16, 3: 32), `SIDE_BASE` 10:8, `SIDE_COUNT` 13:12, `OUT_BASE` 18:16, `IN_BASE` 22:20 |

Lane config registers, per lane (written with `lcfg_lane`, `lcfg_addr`, 32-bit `lcfg_data`; all reset to 0 except `LDIV`; section 4.5) (provisional, RTL day 3). `lcfg_addr` is 4 bits from v1.4. Addresses 1 to 5 hold CRC preset A, addresses 8 to 12 preset B (D-28):

| Addr | Bits |
|---|---|
| 0 | `LDIV` 23:0 (16.8 clocks per bit, or per half bit in Manchester; reset 2.0; below 2.0 acts as 2.0) |
| 1 | `CRC_POLY` (left-aligned), preset A |
| 2 | `CRC_INIT` (left-aligned), preset A |
| 3 | `CRC_XOROUT` (left-aligned), preset A |
| 4 | `CRC_RESIDUE` (left-aligned), preset A |
| 5 | `CRC_WIDTH` 4:0 (0 means 32) and `CRC_REFOUT` 5 of preset A; `STUFF_N` 11:8 (0: off), `STUFF_KIND` 13:12 (0 ones, 1 zeros, 2 and 3 identical), `IDLE_BITS` 23:16 |
| 6 | `SYNC_PATTERN` 15:0 (bit 0 newest), `SYNC_MASK` 31:16 |
| 7 | reserved |
| 8 | `CRC_POLY`, preset B |
| 9 | `CRC_INIT`, preset B |
| 10 | `CRC_XOROUT`, preset B |
| 11 | `CRC_RESIDUE`, preset B |
| 12 | `CRC_WIDTH` 4:0 and `CRC_REFOUT` 5, preset B. Other bits ignored |
| 13 to 15 | reserved |

Lane lines (provisional, RTL day 3): the block has per-lane inputs `lane_rx_p` and `lane_rx_n` and registered outputs `lane_tx_p`, `lane_tx_n` and `lane_tx_oe`. The engine block with its lanes is `hw/src/engine_core.ml`. The chip (`hw/src/chip.ml`) uses it. The crossbar (section 5) routes `lane_tx_p` and `lane_tx_n` to pins as sources 32 to 35 and picks each lane input from the input pins (`XL`, host-interface.md section 3.4). The host writes lane config at `0x1200` (host-interface.md section 3.5).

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

**Host program memory access.** The host holds `pm_we` or `pm_re` with `pm_addr` (and `pm_data` for a write) until `pm_ack`. `pm_ack` is high in a clock where the port is free: the engine whose slot is two clocks later will not execute (not RUNNING, or a start or stop is pending) and has no `LD` or `ST` data access due in that clock (RTL-01). A write is done at the end of that clock. A read's data is on `pm_rdata` in the next clock. If all engines run, `pm_ack` never comes; the host interface gives up after 4 clocks (host-interface.md 3.1).

**Host flag writes.** `host_flag_set` and `host_flag_clr` in clock `c` change the flags at the end of `c`, so engines see them from `c + 1` (R19). A set from either side wins over a clear from either side in the same clock (R12, R19).

Not yet built: single-step, breakpoints. `FIFO_LINK` is dropped in favor of mailboxes in program memory (v1.4).

## 4. Lanes

Two identical lanes. An engine addresses one lane at a time (`LSEL`). Any engine may use any lane.

### 4.1 Data path

```mermaid
flowchart LR
  subgraph TX
    Q[TX queue<br/>32 bits] --> CT[CRC tap] --> ST[Bit stuffer] --> EN[Line encoder] --> OV[Line override] --> TXO[line_p, line_n, oe]
  end
  subgraph RX
    RXI[line_p, line_n] --> DP[DPLL bit sampler] --> DE[Line decoder] --> SY[Sync matcher] --> DS[Destuffer] --> CR[CRC tap] --> RB[RX buffer<br/>32 bits]
  end
```

- **Bit clock.** Each lane has a 16.8 divider (`LDIV`, in clocks, at least 2.0) that sets the nominal bit period. TX uses it directly. RX uses it as the DPLL's nominal period.
- **TX queue.** Engines append bits with `OUT lane, n` and `LANE crc emit`. The lane sends one bit per bit period while bits are queued. When the queue runs empty the encoder holds the idle state.
- **CRC.** Any polynomial up to 32 bits: `CRC_WIDTH`, `CRC_POLY`, `CRC_INIT`, `CRC_XOROUT`, reflect in and out. Bit-serial, one bit per lane bit. Separate TX and RX registers. `CRC_OK` compares the RX register against `CRC_RESIDUE`.
- **CRC presets (v1.4).** Two per lane, A and B. `LANE crc reset` picks one per direction (isa.md section 4.5).
- **Stuffer.** After `STUFF_N` (1 to 15) consecutive bits of the counted kind (ones, zeros, or identical bits), insert the complement. The destuffer removes it and flags `STUFF_ERR` when a run is longer than allowed.
- **Codec.** NRZ, NRZI (a 0 is a transition, as in USB), Manchester in both conventions. A Manchester bit uses two half-bit periods, so `LDIV` is the half-bit period in that mode.
- **Differential.** `line_n` is driven as the complement of `line_p`, except during forced `SE0`. On RX, `SE0` is both lines low.
- **DPLL.** Re-centers its sample point on every received edge within a window around the expected edge, so long runs without edges (bounded by stuffing) are sampled at mid-bit.
- **Sync.** After `LANE rx arm`, received bits are discarded until the last 16 bits match `SYNC_PATTERN` under `SYNC_MASK` (if enabled). Bits after the match go into the RX buffer.

The sync matcher sits before the destuffer, because an HDLC flag (`0x7E`) holds six ones and would otherwise be destuffed (provisional, RTL day 3).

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

Other lane parameters (`LDIV`, CRC presets, `STUFF_N`, stuff kind, sync pattern, `IDLE_BITS`) are host-written registers, because they do not change during a protocol. The one exception, a CRC that changes from packet to packet (USB CRC5 and CRC16), is covered by the two presets, which the engine picks with `crc reset`.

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

### 4.5 Lane details (provisional, RTL day 3)

Section 4.1 to 4.4 leave these points open. The RTL agent chose the simplest rule that serves section 4.4. Each one is marked provisional until the owner confirms it.

**Clocking and registers.**

- **Lane registers.** `LDIV`, the CRC parameters, `STUFF_N`, stuff kind, `IDLE_BITS` and the sync pattern and mask are host-written per lane through the lane config port (map in section 3.1). Reset: `LDIV` 2.0, all others 0. (provisional, RTL day 3)
- **`LDIV`.** 16.8 fixed point, stored as written. A value below 2.0 acts as 2.0. (provisional, RTL day 3)
- **TX bit clock.** Free-running while `tx_en` is 1, with the same fractional divider as the engines. Its accumulator is 0 while `tx_en` is 0, so the first bit boundary falls in the first clock with `tx_en` = 1 and then every `LDIV` clocks. A bit queued into an empty queue waits for the next boundary. (provisional, RTL day 3)
- **Lane timing.** Lanes run every clock. A command from an engine acts at the end of its slot clock. Status, `rx_data`, `tx_room` and the CRC read are register values, so an engine sees the effect of a lane event from the next clock. Lane outputs (`line_p`, `line_n`, `oe`) are registered: a bit boundary in clock `c` changes them from `c + 1`. Lane inputs arrive already synchronized by the crossbar. (provisional, RTL day 3)

**TX queue and queue order.**

- **Queue.** 32 bits. `OUT lane, n` stalls until `n` bits fit (isa.md, `OUT`), so a push never overflows. Each queued bit also stores the current line state (`LANE line`) and the `stuff` bit of `MODE`, both sampled when the bit is queued. All other `MODE` bits act at once. (provisional, RTL day 3)
- **Line state in queue order.** `LANE line s` sets the line state for bits queued after it. A bit queued with a state other than normal is sent as that state for one bit period: its value is ignored, it is not stuffed and not fed to the CRC. When the queue is empty, the line shows the current line state, so `line se0` on an empty queue forces `SE0` from the next boundary, as isa.md says. A USB end of packet is `line se0`, `out lane, 2`, `line idle`, `out lane, 1`, `line normal`, and follows the last data bit with no gap. (provisional, RTL day 3)
- **CRC commands in queue order.** `crc emit` acts when all bits queued before it have been sent. One emit can be pending: `crc emit` stalls while an earlier emit is pending or still being sent (`crc_emit_ready` = 0). The CRC itself takes no queue room. The TX half of `crc reset` marks the next bit queued after it: the TX CRC loads its init value just before that bit is sent and is fed again from that bit on. Several resets before that bit act as one, so a reset is never lost while earlier packets are still queued. The RX half of `crc reset` acts at once. (provisional, RTL day 3)
- **Symbol order.** At each bit boundary the TX sends, in order of priority: a stuff bit that is due, the next bit of a CRC being sent, the first bit of a CRC whose marker reached the head, the queue head, and otherwise the current line state (idle when the state is normal). (provisional, RTL day 3)
- **`TX_IDLE`.** The queue is empty, no stuff bit or CRC is pending or being sent, and the bit period of the last queued symbol has ended. (provisional, RTL day 3)

**TX line.**

- **Levels.** Idle is level 1 (UART mark, CAN recessive, USB J with the lane wired to suit). `line idle` forces level 1, `line active` level 0, `line se0` both lines low. `tx_inv` inverts `line_p` (and so `line_n`) but not `SE0`. With `diff` = 1, `line_n` is the complement of `line_p`; with `diff` = 0, `line_n` is 0. (provisional, RTL day 3)
- **`oe`.** 1 while `tx_en` is 1 and the line shows a queued symbol or a forced state (`SE0`, idle or active). 0 when the line idles in the normal state, so a USB device releases the bus after the end of packet. The crossbar can ignore it and drive the pin always (section 5). (provisional, RTL day 3)
- **Restarts.** On every symbol that is not a data bit (idle, override), the NRZI level returns to the shown level and the stuff run count restarts at 0. So every packet starts from the idle level with a fresh stuff count. (provisional, RTL day 3)
- **Manchester.** A symbol takes two `LDIV` periods. Idle and forced states also last two periods. (provisional, RTL day 3)
- **MODE changes while sending.** A symbol takes `tx_inv` and `diff` at its first boundary, and a Manchester second half keeps them. A codec change acts at the next boundary, also in the middle of a Manchester symbol. Clearing `tx_en` drops the rest of a Manchester symbol. The NRZI level toggles on every 0 data bit in every codec, and is 1 after `SE0`, so USB resumes from J. (V-52)

**CRC.**

- **Presets (v1.4).** Each direction's CRC uses the preset its last `crc reset` selected (isa.md section 4.5). Width, polynomial, init, final XOR, residue and `CRC_REFOUT` all come from it.
- **Preset timing.** The TX select travels with the TX reset marker; the RX select acts at once. Both reset to A. Every rule below applies to the selected preset.
- **Bit order.** Both CRC registers take bits in line order, MSB-first: `fb = reg[31] ^ bit`, `reg = (reg << 1) ^ (fb ? CRC_POLY : 0)`. A CRC of width `w` lives in bits 31 to `32 - w`. `CRC_POLY`, `CRC_INIT`, `CRC_XOROUT` and `CRC_RESIDUE` are written in this left-aligned register form. The host driver converts the usual catalogue values. There is no reflect-in bit, because the line order already fixes the bit order; the engine chooses it with `OUT_RIGHT`. (provisional, RTL day 3)
- **Width.** `CRC_WIDTH` is 5 bits; 0 means 32. (provisional, RTL day 3)
- **Emit.** `crc emit` sends `w` bits of `reg ^ CRC_XOROUT`, bit 31 first, which is the order USB, CAN, HDLC and Ethernet send their CRC in. The emitted bits are stuffed if `stuff` was on when `crc emit` was issued. After the emit, the TX CRC is not fed until the next TX reset (isa.md: bits queued after it are not fed). (provisional, RTL day 3)
- **TX feed.** With `crc_tx` = 1, every data bit taken from the queue in the normal line state is fed, from a reset-marked bit until the next `crc emit`. Stuff bits and forced-state bits are not fed. Chip reset leaves the TX CRC at 0 and fed. (provisional, RTL day 3)
- **RX feed.** With `crc_rx` = 1, every destuffed data bit accepted after sync is fed, including bits dropped because the RX buffer is full. A `crc reset` of RX in the same clock as a received bit acts first. (provisional, RTL day 3)
- **`IN crc`.** Reads the RX CRC: `v = reg ^ CRC_XOROUT`; with `CRC_REFOUT` = 1 the value is `v` bit-reversed (the reflected CRC in bits `w - 1` to 0), otherwise `v >> (32 - w)`. (provisional, RTL day 3)
- **`CRC_OK`.** The RX register, before the final XOR, equals `CRC_RESIDUE` (USB CRC16 0x800D0000, CRC5 0x60000000, CAN CRC15 0, CRC-32 0xC704DD7B, left-aligned). (provisional, RTL day 3)

**Stuffing.**

- **Run rule.** The run count tracks identical consecutive bits. After a bit that makes the count equal `STUFF_N` while the run's value is of the counted kind (kind 0 ones, 1 zeros, 2 and 3 identical bits), a stuff bit of the opposite value follows. The stuff bit starts a new run of 1, as CAN and USB both require. `STUFF_N` = 0 disables stuffing. `STUFF_N` = 1 with kind 2 or 3 is not supported: the stuff bit itself would complete a run (V-41). A stuff bit due after the last queued bit is still sent before the line idles. (provisional, RTL day 3)
- **Destuffing.** After `STUFF_N` counted bits, the next bit is removed. If it equals the run's value, `STUFF_ERR` is set (sticky until `rx arm`). It counts in the run like the TX side. (provisional, RTL day 3)

**RX.**

- **Input.** `rx_inv` inverts `line_p`. Data is taken from `line_p` only, also in differential mode. `SE0` status is `diff` and both raw lines low, before `rx_inv`. In `loop` mode the RX reads the lane's own registered `line_p` and `line_n` instead of its inputs. (provisional, RTL day 3)
- **DPLL.** A phase counter runs at the `LDIV` period (the half-bit period in Manchester). The bit is sampled when the counter is at the middle of the period. An edge resets the phase to the start of a period, so the next sample falls ceil(floor(`LDIV`) / 2) clocks after the edge: 1 clock for `LDIV` 2.5, 8 for 16.5 (V-37). An edge is used when it falls within a quarter period of the expected boundary, counted in whole clocks: with n = floor(`LDIV`), q = floor(`LDIV` / 4) and a the whole clocks left in the period, an edge is used when a < q (late, the boundary clock included) or a >= n - q (early), or at any phase while `RX_IDLE` is 1 (hard sync at the start of a frame). Below `LDIV` 4.0, q is 0. Then only hard sync moves the phase when `LDIV` is whole. A fractional `LDIV` has periods with n whole clocks left at their start, and an edge in that clock is still used (V-35). Other edges, in the middle of a bit, are ignored as glitches, and any edge clears the idle count. With `IDLE_BITS` = 0, `RX_IDLE` is always 1, so every edge resyncs. (provisional, RTL day 3)
- **`RX_IDLE`.** A count of RX bit periods since the last edge, saturating at 255, reset to 255. The previous line value resets to 1, so a line low after reset counts as an edge. Any edge clears the count, also while RX is off. While RX is off the DPLL phase restarts, so the first clock with RX on ends a period, which the count counts. `IDLE_BITS` is 8 bits. (V-49, which corrects V-32: that measurement had the line low after reset.)
- **Decoders.** NRZ takes the sample. NRZI gives 1 when the sample equals the previous one. Manchester takes two half-bit samples; if they differ they make one bit (codec 2: first half high is 0; codec 3: first half high is 1), and if they are equal the first is dropped, which aligns the decoder to the bit cells within a few bits of any preamble. (provisional, RTL day 3)
- **State across changes.** `rx arm` drops a held Manchester first half. The NRZI previous sample resets to 1, the idle level. Both decoders follow every sample in every codec, so a codec change keeps their state. The destuffer and the sync match use `MODE` as it is when each bit arrives; with `sync` cleared after the arm, `SYNC` never sets. (V-50)
- **Lane register writes** act at the end of their clock: a bit sampled in that clock uses the old value. Set them before the protocol starts. (V-51)
- **Sync.** A 16-bit shift register takes every decoded bit. `SYNC_PATTERN` bit 0 is the newest bit. A match uses only bits received since `rx arm`: a masked position that holds an older bit never matches. On a match the destuffer starts with the last pattern bit as a run of 1 (USB counts the sync's final 1, CAN its start bit). The matched bits are not stored. With `sync` = 0 at `rx arm`, `SYNC` is set at once and all later bits are accepted. Before the first `rx arm`, nothing is accepted. (provisional, RTL day 3)
- **RX buffer.** 32 bits, first received bit in bit 0. When full, new bits are dropped without a flag; at 1.5 Mbit/s the engine has 21 µs to take them. (provisional, RTL day 3)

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
- **Glitch filter.** Set per input-capable pin. With a filter of N clocks, the output takes a new value once the synchronized input has differed from it for N clocks in a row. A shorter pulse has no effect. The result of changing the length while a filter is counting is not specified: set it before the engines start (V-45).
- **Reset map.** `uo_out[5:0]` is engine 0 pins 5 to 0. `uio[7:0]` is engine 1 pins 7 to 0 with that engine's output enables. Every engine sees `ui_in[4:0]` on inputs 4 to 0 and `uio[2:0]` on inputs 7 to 5. Filters are off. No bidirectional pin drives after reset, because engine output enables reset to 0.
- **Changing a route** takes effect at the end of the write's clock and can glitch the pad. Configure routes before starting the engines that use them.
- **Lanes.** Source codes 32 to 35 are lane 0 `line_p`, lane 0 `line_n`, lane 1 `line_p` and lane 1 `line_n`; as `oe_src` they select that lane's `oe` (V-48).

## 6. Host interface

SPI target, mode 0, `HOST_CS_N`, `HOST_SCK`, `HOST_MOSI` on `ui_in[7:5]`, `HOST_MISO` on `uo_out[7]`, `HOST_IRQ` on `uo_out[6]`. SCK up to 5 MHz (D-23), sampled with the 60 MHz clock. Frame: 1 command byte (READ or WRITE), 16-bit word address, 32-bit data words with auto-increment. Commands, memory map and register layout: `docs/host-interface.md`.

## 7. Capture and replay (firmware, v1.4)

The dedicated capture unit planned in v1 was cut for area and time. From v1.4, capture is firmware on an engine:

- **Sampling.** `IN pins, 8` four times and `ST isr, [y++ + buffer]` stores four 8-pin samples per word at the engine's tick rate. `ST pins` stores one sample per word.
- **Change-only mode.** The engine waits for a pin change (`WAIT pattern` against the last value), then stores `ST pins` and `ST cycles`, a value and a time stamp.
- **Triggers.** A pin pattern, an edge or an event flag set by another engine (a sniffer that decodes the bus) starts or stops the capture.
- **Replay.** Another engine (or the same one later) loads the words with `LD osr` and plays them out with `OUT pins` at the same tick rate, or waits out the stored time stamps.
- **Readout.** The engine halts when done, which frees its fetch clock, and the host reads the buffer through the program memory window (host-interface.md section 3.1).

Depth: the words programs do not use, about 500 of the 1024 today. Rate: one stored word per two ticks of the capturing engine, so up to 4 samples every 2 slots at `DIV` 1.0.

## 8. Area (measured for the engine block)

Yosys 0.71 synthesis mapped to the IHP SG13CMOS5L standard cells, typical corner (`sg13cmos5l_stdcell_typ_1p20V_25C.lib`), with `scripts/area.sh`. Reports: `docs/area/`. Cell counts are before placement, so they exclude clock tree, buffering and fill.

| Block | Cells | Flops | Area (mm²) | Source |
|---|---|---|---|---|
| Chip top, v1.4: engine block with `LD`/`ST`, lanes with CRC preset B, host SPI, register map, crossbar | 28,938 | 4,404 | 0.448 logic, 0.588 with SRAM | measured 2026-12-21, `docs/area/top.txt` |
| Chip top, v1.3 with lanes (`main` at `a8d789d`) | 25,767 | 3,937 | 0.399 logic, 0.539 with SRAM | measured 2026-12-21 |
| Chip top: engine block, host SPI, register map, crossbar | 15,477 | 2,641 | 0.251 logic, 0.391 with SRAM | measured 2026-12-19, after D-26 |
| Same, before D-26 | 20,020 | 2,608 | 0.289 logic, 0.429 with SRAM | measured |
| Engine block alone | 15,261 | 1,958 | 0.220 | measured; overstated, see below |
| of which 8 FIFOs (2 x 32 bits each, D-20) | 2,032 | 544 | 0.045 | measured (8 x one FIFO) |
| 2 lanes | 5,000 | | | est. |
| Capture unit | 0 | | | cut; capture is firmware with `ST` (v1.4, section 7) |
| **Total** | **about 21,500** against about 32,000 | | | |
| Program SRAM `1P_1024x32` | macro | | 0.140 | LEF |

Findings:

- The ring (section 2) and the asynchronous reset took about 4,500 cells out of the chip.
- The engine block's own report includes the test and lockstep ports, which show every engine's state at once. The chip does not use them and synthesis removes them, so the chip's total is smaller than its parts suggest.
- One `dfrbpq_1` flop is about 49 um².
- The owner chose 2-deep FIFOs (D-20, 2026-12-14) over SRAM FIFOs and fewer contexts. Against the 4-deep build (17,525 cells, 2,462 flops, 0.257 mm²) this saved 2,595 cells, 536 flops and 0.043 mm².

