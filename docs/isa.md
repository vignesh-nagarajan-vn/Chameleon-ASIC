# Chameleon ISA v1

**Status: v1.4, accepted by the owner on 2026-12-20 (decision D-28).** v1 was accepted on 2026-12-14 (D-13, D-19, D-21), R20 to R22 were added on 2026-12-19 (D-22, D-26), and the rulings are in section 8. v1.4 adds the memory instructions `LD` and `ST` (section 4.7) and a second CRC preset per lane (section 4.5). Every v1.3 program runs unchanged on v1.4. Section 9 lists the changes. Changes follow the spec-first rule and are logged in `docs/ai-log.md`.

This document is the contract between the RTL agent and the verification agent. Both build from it alone. If something here is ambiguous, fix this file first, then the code (logged in `docs/ai-log.md`).

Companion: [architecture.md](architecture.md) describes the blocks the instructions act on (engines, lanes, crossbar, host interface).

## 1. Machine model

Each of the 4 engines has this architectural state:

| State | Width | Reset value | Notes |
|---|---|---|---|
| `PC` | 10 | `ENTRY` register | Absolute word address in program memory |
| `X`, `Y` | 16 | 0 | General registers |
| `OSR` | 32 | 0 | Output shift register |
| `osr_bits` | 6 | 0 | Bits left in `OSR` (0 to 32). `OSRE` means `osr_bits == 0` |
| `ISR` | 32 | 0 | Input shift register |
| `isr_bits` | 6 | 0 | Bits shifted into `ISR` since the last push (saturates at 32) |
| Flags `Z`, `C` | 1 each | 0 | Set by ALU instructions only |
| Flag `T` | 1 | 0 | Timeout flag (section 4.3) |
| Stack | 2 x 10 | empty | Return addresses for `CALL` and `RET` |
| `TMO` | 16 | 0 | Timeout reload value |
| `LSEL` | 1 | 0 | Lane this engine's lane instructions address (0 or 1) |
| Engine pins | 8 out, 8 oe, 8 in | out 0, oe 0 | Engine-local pin numbers 0 to 7. The crossbar maps them to chip pins |

Per-engine configuration registers, written by the host (see `host-interface.md`): `ENTRY`, `WRAP_BOTTOM`, `WRAP_TOP`, `DIV` (16.8 clock divider), `OUT_RIGHT` and `IN_RIGHT` (shift directions), `PULL_BITS` and `PUSH_BITS` (8, 16 or 32), `AUTOPULL`, `AUTOPUSH`, `SIDE_BASE` and `SIDE_COUNT` (0 to 3), `OUT_BASE`, `IN_BASE`.

Shared state: 8 event flags `F0` to `F7`, a free-running 32-bit cycle counter `CYCLES`, the two lanes, and the 1024 x 32 program memory, which engines also read and write as data with `LD` and `ST` (section 4.7).

Pin arithmetic on engine pins wraps modulo 8. For example `OUT_BASE = 6` with `OUT pins, 4` drives pins 6, 7, 0, 1.

## 2. Time

**Tick.** Each engine runs on ticks from its own fractional divider. `DIV` is a 16.8 fixed-point value, at least `1.0` (`0x000100`). The divider is evaluated once per issue slot (architecture.md section 2: one slot per engine every 4 clocks, decision D-15):

```
when the engine starts: acc = 0
each slot:
  if acc < 0x100: tick = 1; acc = acc + DIV - 0x100
  else:           tick = 0; acc = acc - 0x100
```

The average tick period is exactly `DIV` slots. Example: `DIV = 0x0001_80` (1.5) ticks in slots 0, 1, 3, 4, 6, 7 and so on.

**Timing contract.** An instruction issues on a tick. If it does not stall, the next instruction issues exactly `1 + delay` ticks later. If it stalls, it re-evaluates its condition on every following tick; on the tick it completes, the `delay` count starts. Delay ticks never change pins or state.

**Visibility.** Pin and state changes made by an instruction issued at tick `t` are visible to the same engine at tick `t + 1`. The latency from issue to chip pad, and from chip pad to engine input, is fixed and given in architecture.md section 5.

**Sampling.** An engine samples its 8 inputs on every tick, including stall and delay ticks. Conditions that depend on edges compare the sample at this tick with the sample at the previous tick of the same engine. The previous sample is 0 when the engine starts.

## 3. Instruction format

Every instruction is 32 bits.

| Bits | Field | Meaning |
|---|---|---|
| 31:27 | `op` | Opcode (table below) |
| 26:22 | `delay` | 0 to 31 extra ticks after the instruction completes |
| 21 | `ss_en` | 1: apply side-set this instruction |
| 20:18 | `ss` | Side-set values for up to `SIDE_COUNT` pins from `SIDE_BASE` (bit 18 to the first pin) |
| 17:0 | operands | Opcode specific |

Side-set drives the selected engine pin outputs at the tick the instruction issues, even if the instruction then stalls. Side-set takes priority over the instruction's own write to the same pin. Side-set bits above `SIDE_COUNT` are ignored.

### Opcode map

| op | Mnemonic | op | Mnemonic |
|---|---|---|---|
| 0 | `NOP` | 16 | `ADD` |
| 1 | `JMP` | 17 | `SUB` |
| 2 | `CALL` | 18 | `AND` |
| 3 | `RET` | 19 | `OR` |
| 4 | `WAIT` | 20 | `XOR` |
| 5 | `SET` | 21 | `SHL` |
| 6 | `OUT` | 22 | `SHR` |
| 7 | `IN` | 23 | `CMP` |
| 8 | `MOV` | 24 to 29 | reserved |
| 9 | `PULL` | 30 | `HALT` |
| 10 | `PUSH` | 31 | reserved |
| 11 | `LANE` | | |
| 12 | `EVT` | | |
| 13 | `LD` | | |
| 14 | `ST` | | |
| 15 | reserved | | |

**Reserved encodings** (reserved opcodes, reserved operand values) halt the engine with status `ILLEGAL` and do not change any other state. The host sees this in the engine status register.

## 4. Instructions

Notation: `imm16` is bits 15:0, `addr` is bits 9:0, `idx` is bits 12:10.

### 4.1 Flow

| Instruction | Operands | Behavior |
|---|---|---|
| `NOP` | none | Nothing. Use with delay and side-set |
| `JMP cond, addr` | 17:13 `cond`, 12:10 `idx`, 9:0 `addr` | If `cond` holds, `PC = addr`, else `PC` advances |
| `CALL cond, addr` | same as `JMP` | If `cond` holds: push the address of the next instruction, `PC = addr`. Stack full: halt with `STACK` |
| `RET cond` | 17:13 `cond`, 12:10 `idx` | If `cond` holds: pop into `PC`. Stack empty: halt with `STACK` |
| `HALT` | none | Engine stops with status `HALTED`. Pins keep their values |

"`PC` advances" means: if `PC == WRAP_TOP`, `PC = WRAP_BOTTOM`, else `PC = PC + 1` (mod 1024). Taken jumps, calls and returns never wrap.

Conditions (`cond`, 5 bits):

| cond | Name | True when | Side effect |
|---|---|---|---|
| 0 | `always` | always | |
| 1 | `!x` | `X == 0` | |
| 2 | `x--` | `X != 0` | `X = X - 1` (always, as in PIO) |
| 3 | `!y` | `Y == 0` | |
| 4 | `y--` | `Y != 0` | `Y = Y - 1` (always) |
| 5 | `x!=y` | `X != Y` | |
| 6 | `pin` | engine input `idx` is 1 | |
| 7 | `!pin` | engine input `idx` is 0 | |
| 8 | `osre` | `osr_bits == 0` | |
| 9 | `!osre` | `osr_bits != 0` | |
| 10 | `z` | `Z == 1` | |
| 11 | `!z` | `Z == 0` | |
| 12 | `c` | `C == 1` | |
| 13 | `!c` | `C == 0` | |
| 14 | `t` | `T == 1` | |
| 15 | `!t` | `T == 0` | |
| 16 | `flag` | event flag `F[idx]` is 1 | |
| 17 | `!flag` | `F[idx]` is 0 | |
| 18 | `lane` | status bit `idx` of lane `LSEL` is 1 | |
| 19 | `!lane` | that bit is 0 | |
| 20 | `txe` | this engine's TX FIFO is empty | |
| 21 | `rxf` | this engine's RX FIFO is full | |
| 22 to 31 | reserved | | |

For `x--` and `y--` the test uses the value before the decrement. `X = 0` decrements to `0xFFFF`.

### 4.2 Pins and data

| Instruction | Operands | Behavior |
|---|---|---|
| `SET pins, mask, value` | 17:16 = 0, 15:8 `mask`, 7:0 `value` | For each engine pin `k` with `mask[k] = 1`: out `k = value[k]` |
| `SET pindirs, mask, value` | 17:16 = 1 | Same, on output enables |
| `SET x, imm16` | 17:16 = 2 | `X = imm16` |
| `SET y, imm16` | 17:16 = 3 | `Y = imm16` |
| `OUT dst, n` | 17:15 `dst`, 4:0 `n` (0 means 32) | Shift `n` bits out of `OSR` to `dst` |
| `IN src, n` | 17:15 `src`, 4:0 `n` (0 means 32) | Shift `n` bits from `src` into `ISR` |
| `MOV dst, src, op` | 17:14 `dst`, 13:10 `src`, 9:8 `op` | `dst = op(src)` |
| `PULL [block]` | 17 `block` | Load `OSR` from the TX FIFO |
| `PUSH [block]` | 17 `block` | Store `ISR` to the RX FIFO |

**OUT.** With `OUT_RIGHT = 1` the bits are `OSR[n-1:0]` and `OSR = OSR >> n`. With `OUT_RIGHT = 0` the bits are `OSR[31:32-n]` and `OSR = OSR << n`. In both cases `osr_bits = max(0, osr_bits - n)`. Destinations:

| dst | Name | Effect of the `n` bits `b` |
|---|---|---|
| 0 | `pins` | out pin `OUT_BASE + i = b[i]` for `i < n` (`n` above 8 uses only `b[7:0]`) |
| 1 | `pindirs` | Same, on output enables |
| 2 | `x` | `X = b` (zero-extended or truncated to 16) |
| 3 | `y` | `Y = b` |
| 4 | `null` | discard |
| 5 | `lane` | Append `b` to the TX queue of lane `LSEL`, `b[0]` first. Stalls until the queue has room for `n` bits |
| 6 | `pc` | `PC = b[9:0]` |
| 7 | `isr` | `ISR = b`, `isr_bits = n` |

With `AUTOPULL = 1`, an `OUT` that finds `osr_bits == 0` first performs a blocking `PULL` (stalling while the TX FIFO is empty), then shifts.

**IN.** The source value `s` is 32 bits. With `IN_RIGHT = 1`: `ISR = (ISR >> n) | (s[n-1:0] << (32 - n))`. With `IN_RIGHT = 0`: `ISR = (ISR << n) | s[n-1:0]`. Then `isr_bits = min(32, isr_bits + n)`. Sources:

| src | Name | Value |
|---|---|---|
| 0 | `pins` | engine inputs rotated so that `IN_BASE` is bit 0, zero-extended |
| 1 | `x` | `X` |
| 2 | `y` | `Y` |
| 3 | `null` | 0 |
| 4 | `lane` | The next `n` received bits of lane `LSEL`, first received in bit 0. Stalls until `n` bits are available |
| 5 | `crc` | CRC register of lane `LSEL`, after the lane's output reflection and final XOR |
| 6 | `osr` | `OSR` |
| 7 | `cycles` | `CYCLES` |

With `AUTOPUSH = 1`, after an `IN` that leaves `isr_bits >= PUSH_BITS`, the engine performs a blocking `PUSH` in the same instruction (stalling while the RX FIFO is full).

**MOV.** `op`: 0 none, 1 invert (bitwise NOT), 2 bit-reverse (over the destination width), 3 reserved. Sources are zero-extended or truncated to the destination width.

| Code | As `dst` | As `src` |
|---|---|---|
| 0 | `pins` (8 bits, all engine pins) | `pins` (8 bits, all engine inputs) |
| 1 | `pindirs` | `x` |
| 2 | `x` | `y` |
| 3 | `y` | `null` |
| 4 | `isr` (also `isr_bits = 0`) | `isr` |
| 5 | `osr` (also `osr_bits = 32`) | `osr` |
| 6 | `pc` | `status` (bits: 0 `Z`, 1 `C`, 2 `T`, 3 `OSRE`, 4 TX FIFO empty, 5 RX FIFO full, 15:8 event flags) |
| 7 | `tmo` | `cycles` (low 32 bits) |
| 8 | `lsel` (bit 0) | lane `LSEL` status (8 bits) |
| 9 to 15 | reserved | reserved |

**PULL.** If the TX FIFO has data: pop a word `w`. With `OUT_RIGHT = 1`, `OSR = w`; with `OUT_RIGHT = 0`, `OSR = w << (32 - PULL_BITS)`. `osr_bits = PULL_BITS`. If the FIFO is empty: with `block`, stall; without `block`, `osr_bits = 0` and `OSR` is unchanged (so `JMP osre` detects it).

**PUSH.** If the RX FIFO has room: push `ISR`, then `ISR = 0` and `isr_bits = 0`. If full: with `block`, stall; without `block`, drop the data, clear `ISR` and `isr_bits`, and set the sticky `RX_OVERFLOW` status bit for the host.

### 4.3 Waiting

`WAIT` operands: 17 `tmo_en`, 16 `pol`, 15:12 `src`, 11:0 source specific.

| src | Name | Completes on the first tick where |
|---|---|---|
| 0 | `pin idx` (bits 2:0) | engine input `idx == pol` |
| 1 | `edge idx` | input `idx == pol` and was `!pol` at the previous tick of this engine. `pol = 1` is a rising edge |
| 2 | `pattern` | `(inputs & X[15:8]) == X[7:0]` equals `pol` |
| 3 | `flag idx` (bit 3: `consume`) | `F[idx] == pol`. With `consume`, the flag is written to `!pol` when the wait completes |
| 4 | `lane idx` | status bit `idx` of lane `LSEL` equals `pol` |
| 5 | `ticks` | `X` further ticks have passed (`X = 0` completes at once) |
| 6 to 15 | reserved | |

The condition is first checked at the issue tick. A `WAIT` whose condition already holds completes at issue.

**Timeouts.** With `tmo_en = 1`: at issue, `T = 0` and an internal counter is loaded from `TMO`. On every tick the condition does not hold, the counter decrements; when it would go below zero, the wait completes and `T = 1`. A timed wait with `TMO = 0` checks once and times out at once if the condition is false. `T` is only changed by timed waits. A timeout completes the wait like the condition does, so `consume` writes the flag then too. The flag has that value already, so this shows only if the host clears it in the same clock: the set wins (R19, V-54).

### 4.4 ALU

Opcodes 16 to 23. Operands: 17 `dst` (0 `X`, 1 `Y`), 16 `src_kind` (0 immediate, 1 register), 15:0 `imm16` or, for a register, bit 0 selects `X` (0) or `Y` (1).

| Op | Result `r` | `C` |
|---|---|---|
| `ADD` | `dst + src` | carry out of bit 15 |
| `SUB` | `dst - src` | 1 if no borrow (`dst >= src` unsigned) |
| `AND`, `OR`, `XOR` | bitwise | unchanged |
| `SHL` | `dst << src[4:0]` | last bit shifted out (unchanged for 0) |
| `SHR` | `dst >> src[4:0]` (logical) | last bit shifted out (unchanged for 0) |
| `CMP` | `dst - src`, not written | as `SUB` |

All write `r` to `dst` except `CMP`, and set `Z = (r == 0)`. Shifts of 16 or more give 0.

### 4.5 Lanes

`LANE` operands: 17:15 `sub`, 14:0 argument. All act on lane `LSEL`, except `sel`.

| sub | Name | Behavior |
|---|---|---|
| 0 | `sel k` | `LSEL = k` (bit 0) |
| 1 | `mode m` | Write the lane `MODE` register (15 bits, architecture.md section 4.2) |
| 2 | `crc reset` (bit 0: TX, bit 1: RX, bit 2: `preset`) | Select CRC preset A (`preset` = 0) or B (1) for the named direction(s) and load their CRC register(s) with that preset's init value |
| 3 | `crc emit` | Queue the TX CRC (configured width, after reflection and final XOR) on the TX queue. Bits queued after it are not fed to the CRC. Stalls until the queue has room |
| 4 | `line s` | Line override, from the next lane bit boundary: 0 normal, 1 force `SE0` (both lines low), 2 force idle, 3 force active (K for USB) |
| 5 | `rx arm` | Clear the RX buffer, sync flag and error flags; start searching for the sync pattern (or accept all bits if the pattern is disabled) |
| 6, 7 | reserved | |

Lane commands in queue order (details in architecture.md section 4.5). `line s` applies to the bits queued after it and, with an empty queue, from the next bit boundary. `crc emit` acts when all bits queued before it have been sent; the TX half of `crc reset` acts just before the next bit queued after it is sent. The CRC takes no queue room: `crc emit` stalls only while an earlier emit is pending or being sent. `IN crc` reads the RX CRC.

**CRC presets (v1.4).** Each lane holds two CRC configurations, preset A and preset B. A preset is a full set of CRC parameters: width, polynomial, init value, final XOR, residue and output reflection (architecture.md sections 3.1 and 4.5). The TX CRC and the RX CRC each have a 1-bit preset select, 0 (A) after reset. `crc reset` writes the select of each direction it names, from bit 2:

- **TX:** the select is stored with the TX reset marker and takes effect together with it, just before the next queued bit is sent. If several TX resets wait for the same bit, the last one's preset applies.
- **RX:** the select takes effect at once, together with the RX reset.

From then on, that direction uses only its selected preset: for feeding bits, `crc emit` (width and final XOR), `IN crc` (width, final XOR, reflection) and `CRC_OK` (residue). This lets one engine check a USB token's CRC5 and a data packet's CRC16 on the same lane: it reads the PID, then issues `lane crc reset rx` with the preset that PID needs. v1.3 programs write 0 in bit 2, so they use preset A, the registers they already configure.

### 4.6 Events

`EVT` operands: 17:16 `action`, 7:0 `mask`.

| action | Name | Behavior |
|---|---|---|
| 0 | `sig mask` | Set every flag `F[k]` with `mask[k] = 1` |
| 1 | `clr mask` | Clear those flags |
| 2 | `irq code` | Raise the host interrupt with this engine's `IRQ_CODE = mask` |
| 3 | reserved | |

If two engines write the same flag in the same clock, set wins over clear.

### 4.7 Memory (v1.4)

`LD` and `ST` read and write the shared 1024 x 32 program memory as data. Lookup tables, USB descriptors, jump tables, mailboxes between engines and capture buffers live in the same memory as the programs.

Operands: 17:15 `reg`, 14:13 `base`, 12 `inc`, 11:10 unused, 9:0 `off`.

| Field | Meaning |
|---|---|
| `base` | 0 `abs`: address `off`. 1 `x`: address `(X + off) mod 1024`. 2 `y`: address `(Y + off) mod 1024`. 3 reserved |
| `inc` | With `base` `x` or `y`: that register increments by 1 (16 bits, `0xFFFF` wraps to 0) on the completion tick. Ignored with `base` `abs` |
| `off` | 10-bit offset or absolute address |

**LD reg, address.** Reads word `w`:

| reg | Name | Effect on the completion tick |
|---|---|---|
| 0 | `x` | `X = w[15:0]` |
| 1 | `y` | `Y = w[15:0]` |
| 2 | `xy` | `X = w[15:0]`, `Y = w[31:16]` |
| 3 | `osr` | `OSR = w`, `osr_bits = 32` |
| 4 | `isr` | `ISR = w`, `isr_bits = 32` |
| 5 | `pc` | `PC = w[9:0]` (jump table). The next instruction is fetched from the new `PC` |
| 6, 7 | reserved | |

If `inc` names a register that `LD` also loads (for example `ld x, [x++]`), the loaded value wins.

**ST reg, address.** Writes word `v`:

| reg | Name | `v` |
|---|---|---|
| 0 | `x` | `X`, zero-extended |
| 1 | `y` | `Y`, zero-extended |
| 2 | `xy` | `Y` in 31:16, `X` in 15:0 |
| 3 | `osr` | `OSR` (unchanged) |
| 4 | `isr` | `ISR` (unchanged, `isr_bits` unchanged) |
| 5 | `pins` | Engine inputs as `IN pins` sees them (rotated so `IN_BASE` is bit 0), zero-extended |
| 6 | `cycles` | `CYCLES` at the issue tick |
| 7 | reserved | |

**Timing.** `LD` and `ST` always take exactly two ticks: the issue tick `t` and the completion tick `t + 1`. They never stall for any other reason. The next instruction issues at tick `t + 2 + delay`.

- The address uses `X` or `Y` as they are at tick `t`. `ST` takes `v` at tick `t` (for `pins`, the input sample of tick `t`).
- The memory access takes the clock of the engine's next fetch: issue in slot clock `s`, access in clock `s + 2` (architecture.md section 2). Nothing else waits for it, so every engine stays cycle-exact.
- `LD` changes its register, and `inc` its index register, on the completion tick. Before that tick, both keep their old values.
- `ST` changes the memory word at the end of clock `s + 2`. Any fetch or `LD` in a later clock, by any engine, sees the new word. This includes the writing engine's own next instruction, so self-modifying code is well defined.
- Side-set applies on both ticks (R3). Between the ticks, STATUS shows the engine as stalled, and `PC` stays on the instruction until the completion tick, as debug `PC` and the trace port show (RTL-02). The completion tick acts on the instruction as it issued; a write to its word between the ticks does not change it (RTL-03). The trace port marks the issue at tick `t` and the retire at tick `t + 1`.
- **Commands between the ticks.** A stop before the completion tick freezes the engine as for any stall (R16). Resume completes the instruction: `LD` writes the word it read in clock `s + 2`, held across the stop. A start abandons the completion.
- Commands act only at slot clocks, so the access in clock `s + 2` always happens once the instruction has issued. An `ST` write is never undone.
- **Faults.** A reserved `reg` or `base` halts with `ILLEGAL` and has no effect (R4). No memory access happens.

Engines can write any word, including code that is running. Keeping programs and data apart is the job of the program and the assembler, which places data with `.word` (section 5). The host reads memory written by `ST` through the same port as programs (host-interface.md section 3.1).

## 5. Assembler syntax (summary)

```asm
.program name           ; starts a program
.side_set n             ; SIDE_COUNT for this program
.wrap_target / .wrap    ; WRAP_BOTTOM / WRAP_TOP
label:
    op operands [side v] [delay]
```

Examples: `out pins, 1`, `jmp x--, bitloop`, `wait 1 edge 2 timeout`, `add x, 3`, `mov isr, ~osr`, `lane crc emit`, `evt sig 0b0001 side 1 [3]`. The full grammar ships with the assembler in `tools/chameleon/asm.py`.

v1.4 additions: `ld osr, [y + table]`, `ld x, [0x3F0]`, `st isr, [y++ + buffer]`, `ld pc, [x + jumps]`, `lane crc reset rx preset b`. The directive `.word value` places a 32-bit data word at the current address, and a label on it names the address.

## 6. Worked example: UART transmit

```asm
; 8N1, LSB first. One tick = half a bit: DIV = 60e6 / (4 * 2 * baud) slots.
; Config: SIDE_BASE = 0, OUT_BASE = 0 (engine pin 0 is TX), PULL_BITS = 8, OUT_RIGHT = 1.
.program uart_tx
.side_set 1
    set pindirs, 1, 1 side 1   ; drive engine pin 0 (needed when TX goes to a bidirectional pin)
.wrap_target
    pull block      side 1     ; idle high until a byte arrives
    set x, 7        side 0 [1] ; start bit: 2 ticks
bitloop:
    out pins, 1                ; data bit: out + jmp = 2 ticks
    jmp x--, bitloop
    nop             side 1     ; stop bit: this tick plus the next pull
.wrap
```

Every bit lasts exactly 2 ticks. The stop bit is the `nop` tick plus the `pull` tick; if no byte is waiting, `pull` stalls and the line stays idle. The library version of this program is checked against sigrok's UART decoder.

## 7. Decisions behind this ISA

1. Engines are time-sliced on one pipeline, one slot every 4 clocks (D-15).
2. Helpers are grouped into two identical lanes (D-16).
3. `x--` decrements whether or not the jump is taken (PIO semantics).

## 8. Rulings (v1.1, owner, 2026-12-14)

The RTL agent and the verification agent each found gaps in v1 while building from it independently. Where their answers differed, the owner ruled. IDs refer to `docs/ai-log.md`. These rules override any looser wording above.

| # | Topic | Rule |
|---|---|---|
| R1 (V-01, V-02) | Input sampling | Inputs are sampled on every tick, stall and delay ticks included. The stored previous sample is 0 when the engine starts |
| R2 (V-03) | Stalls | A stalled instruction commits nothing except its side-set, `T` and its wait counter. All other effects (shifts, pops, pushes, register writes, pin writes) happen on the tick it completes, using that tick's input sample |
| R3 (V-04) | Side-set | Side-set is applied on every tick the instruction is evaluated (issue, stall, completion) and wins over the instruction's own write to the same pin |
| R4 (V-09, V-11) | Faults | An instruction that halts with `STACK` or `ILLEGAL` has no effect at all: no side-set, no `x--`/`y--`, no write. `PC` stays on it. A `HALT` instruction applies its side-set; `PC` stays on the `HALT` |
| R5 (V-09) | CALL at wrap | The return address `CALL` pushes is the advanced address, so `WRAP_BOTTOM` when `PC == WRAP_TOP` |
| R6 (V-05) | Unused bits | Operand bits no field uses are ignored. The assembler writes them as 0. Only listed reserved codes halt with `ILLEGAL`. `LANE sel` uses bit 0; `crc reset` uses bits 1:0 (2:0 from v1.4) and `line` bits 1:0; `MODE` stores all 15 bits |
| R7 (V-06) | Assembler | Bare `pull` and `push` are errors: write `block` or `noblock` |
| R8 (V-07) | `CYCLES` | 32-bit count of clocks since reset was released, starting at 0. An instruction executing in clock `c` reads `c` |
| R9 (V-08) | Config reset | `ENTRY` 0, `WRAP_BOTTOM` 0, `WRAP_TOP` 1023, `DIV` 1.0, `OUT_RIGHT` 1, `IN_RIGHT` 1, `PULL_BITS` 32, `PUSH_BITS` 32, `AUTOPULL` 0, `AUTOPUSH` 0, all bases 0, `SIDE_COUNT` 0 |
| R10 (V-08) | `DIV` below 1.0 | The register keeps the written value; the divider behaves as 1.0 |
| R11 (RTL) | Start and resume | A host start or resume of engine `e` takes effect at engine `e`'s next slot clock `s` (the divider accumulator is cleared there); the first instruction issues at slot `s + 4` |
| R12 (V-10) | Flag races | Engines never write flags in the same clock (one slot per clock). "Set wins over clear" applies when a host write and an engine `EVT` hit the same flag in one clock |
| R13 (RTL) | ALU details | `SHL`/`SHR` by 17 or more give `C = 0`. `MOV` invert and bit-reverse apply after the source is fitted to the destination width. `WAIT ticks` ignores `pol` |
| R14 (V-15) | Command in own slot | A host command pulsed in the engine's own slot clock `c` does not affect that clock's execution; it takes effect at `c + 4` |
| R15 (V-16) | Several pending commands | Each command has its own pending flag. At the slot, start wins over stop, which wins over resume. Order inside the wait does not matter |
| R16 (V-17) | Stop and resume | Stop freezes all state, including delay ticks left, stall state, wait counters and the previous input sample. Resume continues as if no time had passed. Stop and resume act in any run state; resuming a `HALTED`, `ILLEGAL` or `STACK` engine re-evaluates the instruction at `PC` |
| R17 (V-18) | Start keeps pins | Start resets all other engine state but keeps the engine's pin values and output enables, so restarting an engine never glitches a live bus. Chip reset still clears them to 0 |
| R18 (V-19) | FIFO races | A host push or pop is judged against the FIFO level at the start of the clock. A push to a FIFO full at the start of the clock is ignored, and a pop of one empty at the start returns nothing, even if an engine changes the level in that clock |
| R19 (V-20) | Host flag writes | A host flag write in clock `c` is visible to engines from `c + 1`. `WAIT flag ... consume` counts as an engine write, so a set from either side wins over a clear in the same clock |
| R20 (D-22) | Resume of a running engine | Resume acts as in any other state: nothing executes in slot `s` and the divider accumulator clears, so the engine loses one tick. Hosts should not resume a running engine. Kept because both sides already do this |
| R21 (D-22) | Resume after a fault on a started `WAIT` | A fault changes nothing, so the stall state is kept: resume continues the `WAIT` as still stalled (no new issue, no `T` reset, no timeout reload). No instruction can fault after stalling in v1.2, so this cannot happen yet |
| R22 (V-24) | Start clears `IRQ_CODE` | Start clears `IRQ_CODE` to 0 along with the sticky `IRQ` bit, so a code never outlives the interrupt it belongs to. Resume and stop keep it |

### Where the frozen chip differs

Three bugs were found after the second freeze. They stay in the chip (D-42, D-60), and this text says what is right. No program in the repository meets them.

| Bug | What this page or the host page says | What the chip does | When it shows |
|---|---|---|---|
| B-03 | A reserved host address reads 0 | Global offsets 8 to 15 read `HOST_STATUS` | A host reads an address that nothing uses ([host-interface.md](host-interface.md) section 3.3) |
| B-04 | R1: inputs are sampled on every tick | On the tick of a fault they are not | The host replaces the faulting word by an edge `WAIT` and resumes. It can then see an edge from before the fault |
| B-05 | R21: a `WAIT` that has started does not reset `T` | `T` is cleared | Another engine's `ST` puts a timed `WAIT` over an instruction that is stalled |

`python3 formal/isa/deviations.py` shows B-04 and B-05 ([explainer](explainers/25-the-engine-proof.md)).

## 9. Changes in v1.4 (D-28, 2026-12-20)

The owner reopened the RTL for one bounded change after the first freeze (tag `rtl-freeze`). Each item is backward compatible: a v1.3 program assembles to the same words and behaves the same.

| Change | Section | Why |
|---|---|---|
| `LD` (opcode 13) and `ST` (opcode 14) on the shared program memory, two ticks each, in the engine's own fetch clock | 4.7 | Tables and descriptors on chip (a USB device that enumerates without the host in the loop), capture to memory and replay, jump tables, mailboxes between engines. Replaces the planned capture unit and `FIFO_LINK` |
| A second CRC preset per lane, chosen per direction by `crc reset` bit 2 | 4.5 | One lane checks both a USB token's CRC5 and a data packet's CRC16. Before, only the host could change CRC parameters |
| Opcode 15 stays reserved | 3 | |
