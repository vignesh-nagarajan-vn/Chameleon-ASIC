# Chameleon host interface

**Status: v0.1, 2026-12-14. Accepted on 2026-12-19 (decision D-23). Written from PLAN section 5.5 and the engine block ports in `docs/architecture.md` section 3.1.** Built on 2026-12-16 in `hw/src/host_spi.ml` and `hw/src/host_regs.ml`, inside the chip `hw/src/chip.ml`, and tested end to end through the pins in `test/test.py`. Python frame helpers: `tools/chameleon/host.py`. **v0.2 (D-28, 2026-12-20):** `ID` reads interface version 2, the lane window has CRC preset B at `LCFG8-LCFG12`, and engines can write program memory with `ST`. Nothing else changes.

The host (the demo board's RP2040, or any SPI host) loads programs, configures engines, lanes and the crossbar, starts and stops engines, and moves data through the FIFOs. Everything is memory-mapped. There are only two commands, read and write.

## 1. Pins and electrical

| Pin | Signal | Direction |
|---|---|---|
| `ui_in[5]` | `HOST_MOSI` | in |
| `ui_in[6]` | `HOST_SCK` | in |
| `ui_in[7]` | `HOST_CS_N` | in |
| `uo_out[7]` | `HOST_MISO` | out |
| `uo_out[6]` | `HOST_IRQ` | out, active high |

- **SPI mode 0.** The target samples MOSI on SCK rising edges and changes MISO after SCK falling edges. MSB first.
- **Oversampled.** SCK, MOSI and CS_N pass through 2-flop synchronizers on the 60 MHz clock, and edges are detected on the synchronized SCK.
- **SCK limit: 5 MHz.** MISO changes 3 clocks (50 ns) after a falling SCK edge, measured by simulation and by `formal/host_spi` (V-46). At 5 MHz the host samples 100 ns after the falling edge, which leaves margin. 10 MHz (PLAN 5.5) would not.
- **SCK high and low time:** each at least 3 clocks (50 ns).
- **CS_N high time:** at least 4 clocks between frames.
- **Abort:** raising CS_N ends a frame at any point. A partial 32-bit word is dropped.
- **No filter, no checksum.** One spike of 17 ns on SCK or CS_N spoils a frame. On SCK it counts as a clock, and a READ (`0x02`) can become a WRITE (`0x01`) of zeros to program memory. In a test with a spike at every clock of a write and of a read, whatever else went wrong, the words of that frame were wrong too ([bad wires](bad-wires.md)). So: read a program back after loading it and before the engines start. If a word differs, load everything again. Keep the wires short.
- **MISO when CS_N is high:** reads 0. Tiny Tapeout outputs are not tristated per design.

## 2. Frames

Every frame starts with CS_N falling and is one of:

```
WRITE: 0x01, ADDR[15:8], ADDR[7:0], D0[31:24], D0[23:16], D0[15:8], D0[7:0], D1..., (CS_N high)
READ:  0x02, ADDR[15:8], ADDR[7:0], 0x00 (turnaround), then D0, D1, ... on MISO, (CS_N high)
```

- **Word addressing.** Addresses count 32-bit words. Data words are sent MSB first.
- **Auto-increment.** After each word the address increments, except in FIFO port registers (section 3.2), which stay in place so a burst streams through one FIFO.
- **Turnaround byte.** A READ has one byte (8 SCK cycles) between the address and the first data bit. The interface fetches the first word during it. Each later word is fetched during the last byte of the previous word.
- **Unknown command bytes:** the rest of the frame is ignored.
- **Unmapped addresses:** reads return 0, writes are ignored.

## 3. Memory map

| Word address | Contents |
|---|---|
| `0x0000-0x03FF` | Program and data memory, 1024 x 32, shared by all engines (engines read and write data in it with `LD` and `ST`) |
| `0x1000-0x10FF` | Engine blocks, 0x40 words per engine (engine `e` at `0x1000 + 0x40 e`) |
| `0x1100-0x117F` | Crossbar (section 3.4) |
| `0x1200-0x12FF` | Lanes, 0x80 words per lane (layout in architecture.md section 4) |
| `0x1400-0x140F` | Global registers |

### 3.1 Program memory

- **Reads and writes go through the single memory port.** A host access uses the port in a clock where the slot's engine will not fetch (architecture.md 3.1), and completes within 4 clocks if any engine is not RUNNING.
- **Engine data.** Words written by an engine's `ST` (capture buffers, results) read back here like program words. Halt the writing engine first (`HALT` in its program, or a stop), so its fetch clock is free and the buffer no longer changes.
- **All four engines RUNNING:** a host program-memory write is dropped and sets the sticky `PM_BUSY` bit in `HOST_STATUS`, and a read returns 0. Stop at least one engine before loading code. A stopped engine's code can be replaced while the others keep running.

### 3.2 Engine block (offsets from `0x1000 + 0x40 e`)

| Offset | Name | Access | Contents |
|---|---|---|---|
| `0x00-0x03` | `CFG0-CFG3` | R/W | Engine config registers 0 to 3 (architecture.md 3.1 table: `ENTRY`, wrap, `DIV`, shift and pin config) |
| `0x08` | `CONTROL` | W | Bit 0 start, 1 stop, 2 resume, 3 FIFO clear, 4 sticky clear (`IRQ`, `RX_OVERFLOW`). Each set bit is a one-clock command pulse (R14, R15). Reads 0 |
| `0x10-0x17` | `DEBUG0-7` | R | Debug read port registers 0 to 7 (architecture.md 3.1: `PC`, `X`, `Y`, `OSR`, `ISR`, STATUS, `TMO`, `IRQ_CODE` and delay) |
| `0x20` | `TX_FIFO` | W | Push a word into the engine's TX FIFO. A push to a full FIFO is ignored (R18) and sets `TX_DROP` in `HOST_STATUS`. Does not auto-increment |
| `0x21` | `RX_FIFO` | R | Pop a word from the engine's RX FIFO; an empty FIFO returns 0. Does not auto-increment. The word is popped on the SCK rising edge where the host samples its first bit, so a frame that ends before that edge pops nothing, even though the interface fetched the word early (B-01) |
| `0x22` | `FIFO_STATUS` | R | 1:0 TX level, 3:2 RX level, 4 TX full, 5 RX empty |

The interface fetches each read word early, during the turnaround or the previous word's last byte, but for `RX_FIFO` that fetch only looks at the head. The word leaves the FIFO on the SCK rising edge where the host samples its first bit (B-01). A frame that ends before that edge leaves the word in the FIFO, so ending a frame early loses no data. The host driver still reads `FIFO_STATUS` first and reads exactly that many words, because an empty FIFO returns 0.

### 3.3 Global registers (`0x1400 + offset`)

| Offset | Name | Access | Contents |
|---|---|---|---|
| `0x0` | `ID` | R | `0x4348_0002`: "CH" and interface version 2 (v1.4 chip, D-28; the `rtl-freeze` chip reads version 1). The host driver checks it after selecting the design |
| `0x1` | `FLAGS` | R | Event flags 7:0 |
| `0x2` | `FLAGS_SET` | W | Set the flags whose bits are 1 (R12, R19: engines see the change from the next clock) |
| `0x3` | `FLAGS_CLR` | W | Clear the flags whose bits are 1. An engine set in the same clock wins (R12, R19) |
| `0x4` | `IRQ_MASK` | R/W | Bit `e`: engine `e`'s sticky `IRQ` drives `HOST_IRQ` |
| `0x5` | `IRQ_STATUS` | R | Bit `e`: engine `e`'s sticky `IRQ`. Bits 11:8: engine `e`'s `RX_OVERFLOW` |
| `0x6` | `CYCLES` | R | The `CYCLES` counter (R8) |
| `0x7` | `HOST_STATUS` | R | Sticky: 0 `PM_BUSY`, 1 `TX_DROP`. Cleared by writing any value to this address |
| `0x8-0xF` | reserved | | Writes are ignored. Reads should return 0, but the frozen chip returns `HOST_STATUS` (B-03, found by `formal/shell`). Do not read them |

`HOST_IRQ` is high while `IRQ_STATUS & IRQ_MASK` is nonzero.

### 3.4 Crossbar (`0x1100 + offset`, D-25)

All registers are R/W. Unused bits read 0. Behavior is in architecture.md section 5.

| Offset | Name | Contents |
|---|---|---|
| `0x00-0x05` | `XO0-XO5` | Output pin `uo_out[n]`: 5:0 `src`, 17 `inv` |
| `0x08-0x0F` | `XB0-XB7` | Bidirectional pin `uio[n]`: 5:0 `src`, 13:8 `oe_src`, 16 `od`, 17 `inv` |
| `0x10-0x13` | `XI0-XI3` | Engine `e` input selects, 4 bits per input: input `k` is in bits `4k+3:4k` |
| `0x18` | `XF_UI` | Glitch filters of `ui_in[4:0]`, 3 bits per pin: pin `n` is in bits `3n+2:3n` |
| `0x19` | `XF_UIO` | Glitch filters of `uio[7:0]`, 3 bits per pin, same layout |
| `0x14` | `XL` | Lane input selects, 4 bits each: 3:0 lane 0 `rx_p`, 7:4 lane 0 `rx_n`, 11:8 lane 1 `rx_p`, 15:12 lane 1 `rx_n`. Same input pin numbers as `XIe` (D-27) |

Source codes (`src`, `oe_src`):

| Code | Source |
|---|---|
| 0 to 31 | Engine `code / 8`, pin `code % 8` |
| 32 to 35 | Lane 0 `line_p`, lane 0 `line_n`, lane 1 `line_p`, lane 1 `line_n`. As `oe_src`, each gives its lane's `oe` |
| 40 to 52 | Passthrough of input pin 0 to 12 |
| 62, 63 | Constant 0, constant 1 |
| others | Constant 0 |

Input pin numbers: 0 to 4 are `ui_in[0]` to `ui_in[4]`, 5 to 12 are `uio[0]` to `uio[7]`. An input select of 13 to 15 reads 0.

Filter codes: 0 off, 1 to 4 for 1, 2, 4 and 8 clocks. Codes 5 to 7 act as off.

Reset values follow the reset map: `XOn = n`, `XBn = 0x0101 * (8 + n)`, `XIe = 0x76543210`, filters 0, `XL = 0xFFFF` (lane inputs read 0 until the host picks pins).

Lane inputs take the same path as engine inputs: 2 synchronizer flops, the pin's glitch filter, the select, then one register.

### 3.5 Lanes (`0x1200 + 0x80 l + offset`, D-27)

| Offset | Name | Meaning |
|---|---|---|
| `0x0-0xC` | `LCFG0-LCFG12` | Lane `l` config registers 0 to 12 (architecture.md section 3.1 table: `LDIV`, CRC preset A, control, sync, CRC preset B at 8 to 12). Write-only; reads return 0 |

Other offsets in the lane window are reserved: writes are ignored and reads return 0.

## 4. Typical sequences

**Load and start engine 0:**
1. Write `CONTROL` of engine 0 with stop.
2. WRITE the program at its address.
3. Write `CFG0-3`.
4. Write `CONTROL` with start.

**Send bytes through a UART program:**
1. Read `FIFO_STATUS`.
2. Write up to `2 - TX level` words to `TX_FIFO`, in one frame.

**After selecting the design on the Tiny Tapeout board:**
1. Read `ID`.
2. Reload everything, because a deselected design loses state.

## 5. Driver on the demo board

The driver is `tools/chameleon/host.py` (frames, addresses, register words) plus `bringup/micropython/chameleon.py` (pins and calls). [bringup/README.md](../bringup/README.md) has the commands.

**SDK calls used**, checked against the source of [tt-micropython-firmware](https://github.com/TinyTapeout/tt-micropython-firmware) v3.1.3 (commit `f2e54eb`, read on 2026-12-22):

| Call | What it does there |
|---|---|
| `tt.shuttle.<project>.enable()` | Releases `uio`, steps the project multiplexer, then may set a project clock and pulse reset |
| `tt.mode = RPMode.ASIC_RP_CONTROL` | Makes every pin an input, then drives `ui_in` and the clock pin. A `ui_in` pin that reads high at that moment stays an input, so the DIP switches must be off |
| `tt.reset_project(True)`, `(False)` | Drives `rst_n` low, then releases it to the board pull-up |
| `tt.clock_project_PWM(hz)`, `tt.clock_project_stop()` | Starts and stops the project clock |
| `tt.ui_in.value`, `tt.uio_in.value` | Written as bytes |
| `tt.uo_out.value`, `tt.uio_out.value` | Read as bytes. The result is a `LogicArray`, so the driver converts it with `int()` |
| `tt.uio_oe_pico.value` | 1 bits make the RP2350 drive that `uio` pin |

The host SPI is bit-banged through `ui_in` and `uo_out`. The driver uses no `machine` call itself. The SDK does, below these calls.

**Simulation.** `test/test_demoboard_chip.py` runs the same files, unchanged, against the RTL. `test/demoboard.py` stands in for the RP2350's GPIO registers and pads, the project multiplexer and the SDK calls above. Each pin access takes 100 ns, faster than MicroPython can do it. The tests cover project selection, reset, the self-test, the UART example with sigrok on the pad, and stuck pads. They also fail if the board and the chip ever drive one pad to different levels.

With `TT_SDK` set to an SDK checkout, `board_real_sdk` puts the SDK's own source between the driver and the pins:

```sh
git clone --recursive -b v3.1.3 https://github.com/TinyTapeout/tt-micropython-firmware
cd test && TT_SDK=<checkout> make COCOTB_TEST_MODULES=test_demoboard_chip COCOTB_TEST_FILTER=real_sdk
```

This is a check to run by hand. CI skips it, because the SDK is not part of this repository.

## 6. Open points

- **Debug single-step and breakpoints:** not built yet (architecture.md 3.1).
- **5 MHz SCK limit:** to be confirmed when gate-level timing of the synchronizer path is measured.
