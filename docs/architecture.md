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

**Pipeline.** Slot `e` at clock `4k + e`: the program SRAM is read for engine `e` one clock earlier, so the instruction is ready at its slot. Execute and write-back complete in the slot clock. A stalled instruction is re-fetched (or held) and re-evaluated at the engine's next tick.

**Host access to program memory** uses the fetch slot of a halted engine. If no engine is halted, the access waits. A host never needs to write the program of a running engine, so this costs nothing in practice and keeps running engines cycle-exact.

## 3. Engines

State, instructions and timing: [isa.md](isa.md). Hardware per context (est.): about 170 flops (PC, X, Y, OSR, ISR, counters, stack, divider accumulator, config).

**FIFOs.** Each engine has a TX FIFO (host to engine) and an RX FIFO (engine to host), 32 bits wide, 4 entries deep (est.; the area study may move them into data SRAM). The TX FIFO of an engine can instead be fed from another engine's RX FIFO (`FIFO_LINK` config). This lets two engines bridge protocols (UART in, SPI out) with no host traffic.

**Event flags.** 8 shared flags. Any engine can set, clear, wait on or branch on any flag. They synchronize engines: a clock engine and a data engine for SPI, or a sniffer that triggers capture.

**Debug.** The host can halt, single-step (one tick) and resume each engine, set one breakpoint address per engine, and read PC, X, Y, ISR, OSR and status.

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

## 6. Host interface

SPI target, mode 0, `HOST_CS_N`, `HOST_SCK`, `HOST_MOSI` on `ui_in[7:5]`, `HOST_MISO` on `uo_out[7]`, `HOST_IRQ` on `uo_out[6]`. SCK up to 10 MHz, sampled with the 60 MHz clock. Frame: 1 command byte, 16-bit address, data with auto-increment. Commands, memory map and register layout: `host-interface.md` (day 3), based on PLAN.md section 5.5.

## 7. Capture

Samples up to 8 selected pins into data SRAM every `CAP_DIV` clocks, with a trigger on a pin pattern, an edge or an event flag, pre- and post-trigger depth, and a change-only mode that stores (value, time delta) pairs. Details on day 5.

## 8. Area plan (est., to be replaced by the area study)

| Block | Cells (est.) |
|---|---|
| Engine pipeline (decode, ALU, shifter) | 2,500 |
| 4 engine contexts | 6,000 |
| 2 lanes | 5,000 |
| FIFOs (in flops) | 3,000 |
| Crossbar and input conditioning | 2,500 |
| Host interface, config, debug | 2,500 |
| Capture | 1,000 |
| **Total** | **22,500** against about 32,000 |
| Program SRAM, data SRAM | IHP macros, sizes from the area study |
