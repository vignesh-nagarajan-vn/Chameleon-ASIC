# AI usage log

Chameleon is built with Claude Code. The owner makes the design decisions; Claude Code writes RTL, tools, tests and documents. This log records how AI was used, spec disputes between the RTL agent and the verification agent (differentiator D6), and provisional decisions taken while the owner was away. It feeds the "How it was built" section of the write-up.

## Sessions

| Date | Agent role | Work | Notes |
|---|---|---|---|
| 2026-12-04 | Planner | Competition analysis, `docs/PLAN.md`, `CLAUDE.md`, README | Owner reviewed and set priorities |
| 2026-12-14 | Planner and RTL (day 1, started a day early) | User-space toolchain script, Tiny Tapeout template merge, ISA v1 and architecture v1 drafts, Hardcaml UART transmitter for gate G1, cocotb tests | Owner away. Provisional decisions D-15, D-16 logged in PLAN section 14 |
| 2026-12-14 | Verification | `tools/chameleon`: ISA table, assembler, golden model, VCD simulator, pytest and hypothesis tests; `programs/uart_tx` | Built from `docs/isa.md` and `docs/architecture.md` only, without reading `hw/` or `src/`. Found the ambiguities V-01 to V-14 below |

## Spec disputes (RTL agent against verification agent)

Each entry records the spec text, what each side built, which side was wrong, and the spec fix. Rows V-01 to V-14 are ambiguities the verification agent found while writing the golden model, before any lockstep run against the RTL. The model's choice is provisional until the owner answers; a lockstep mismatch on one of them is resolved by the answer, not by changing whichever side is easier.

| # | Date | Spec section | Disagreement | Resolution |
|---|---|---|---|---|
| V-01 | 2026-12-14 | isa.md 2, Sampling | "Samples its 8 inputs once per tick, at issue." Delay ticks have no issue. Does an engine sample during delay ticks (and stall ticks)? This sets which sample `wait edge` compares against after an instruction with delay. | Open. Model samples on every tick, delay and stall ticks included |
| V-02 | 2026-12-14 | isa.md 2, 4.3 | Reset value of the "previous tick" sample used by `wait edge`. If it is 0, a pin already high on the first tick counts as a rising edge. | Open. Model resets it to 0. Combined with the 3-clock input pipeline, which also resets to 0 |
| V-03 | 2026-12-14 | isa.md 4.2, IN with AUTOPUSH; OUT with AUTOPULL | When the push (or the lane queue) stalls, has the shift already happened? If the shift commits at issue and only the push waits, a re-evaluation must not shift again; if nothing commits, the pin sample shifted in comes from the completion tick. Same question for `OUT lane` with autopull: is the FIFO popped before the lane has room? | Open. Model commits nothing until the whole instruction can complete; the sample is from the completion tick |
| V-04 | 2026-12-14 | isa.md 3, side-set | Side-set applies at issue "even if the instruction then stalls" and "takes priority over the instruction's own write". When a stalled instruction completes on a later tick (for example `out pins` waiting on autopull) and writes the side-set pin, which wins? | Open. Model re-applies side-set on every evaluation tick, after the instruction's writes, so side-set wins |
| V-05 | 2026-12-14 | isa.md 3, 4.5 | Operand bits no field uses (NOP 17:0, OUT/IN 14:5, WAIT 11:4 for most sources, ALU register form 15:1, EVT 15:8): reserved (halt `ILLEGAL`) or ignored? `LANE` gives no bit positions for `sel k`, `crc reset`, `line s`, and does not say if `MODE` bits 14:12 written nonzero are illegal. | Open. Model ignores unused bits; only listed reserved codes are illegal. Assembler emits 0. Model takes `sel` from bit 0, `crc reset` and `line` from bits 1:0, and stores all 15 `MODE` bits |
| V-06 | 2026-12-14 | isa.md 4.2, 5 | `PULL [block]` reads as "block is optional, default non-blocking", but PIO's bare `pull` blocks. Which does the assembler use for bare `pull` and `push`? | Open. Assembler rejects bare `pull`/`push` and requires `block` or `noblock` |
| V-07 | 2026-12-14 | isa.md 1, 4.2 | `CYCLES`: what value does an instruction in slot clock c read (c, c + 1, cycles since engine start)? When does it start counting? The MOV table says "low 32 bits" of a counter section 1 calls 32-bit. | Open. Model: `CYCLES` = c, counted from 0 at the first clock after reset; slot e owns clocks with c mod 4 = e |
| V-08 | 2026-12-14 | isa.md 1, 2 | Reset values of the configuration registers (`ENTRY`, `WRAP_*`, `DIV`, `OUT_RIGHT`, `IN_RIGHT`, `PULL_BITS`, `PUSH_BITS`, ...) are not given, and `DIV` must be at least 1.0, so a reset value of 0 is invalid. Behavior when the host writes `DIV` below `0x100` is unspecified. | Open. Model defaults: `ENTRY` 0, wrap 0 to 1023, `DIV` 1.0, both shift directions right, 32-bit thresholds, autopull and autopush off, bases 0. Model refuses `DIV` below 1.0 |
| V-09 | 2026-12-14 | isa.md 4.1, CALL | At `PC == WRAP_TOP`, is "the address of the next instruction" `WRAP_BOTTOM` (wrapped) or `PC + 1`? Also: does `call x--` on a full stack still decrement `X` before the `STACK` halt? | Open. Model pushes the wrapped address and decrements `X` before halting |
| V-10 | 2026-12-14 | isa.md 4.6 | "If two engines write the same flag in the same clock, set wins over clear." With time slicing only one engine executes per clock, so this cannot happen between engines. Does it mean a host write racing an engine, or is it left over from the independent-engine draft? | Open. Model has no host flag writes yet |
| V-11 | 2026-12-14 | isa.md 4.1, 4.3 | `HALT`: "Pins keep their values." Does a `HALT` with side-set still apply the side-set? Does a `CALL`/`RET` that halts with `STACK` apply its side-set? | Open. Model applies side-set for both (the instruction issued); only reserved encodings skip it |
| V-12 | 2026-12-14 | isa.md 6 | The UART example never sets `pindirs`, and engine `oe` resets to 0. It only drives the pad when TX is routed to a plain output, whose crossbar `oe_src` is constant 1 (architecture.md 5). | Open. Suggest the spec note this, or add `set pindirs, 1, 1` to the example |
| V-13 | 2026-12-14 | architecture.md 5 | Latency is given for pin values only. Is the output enable also 2 clocks? What is the extra input latency with the glitch filter on (1, 2, 4 or 8 clocks)? | Open. Model uses 2 clocks for `oe` and has no filter |
| V-14 | 2026-12-14 | isa.md 2 | The text calls D-15 "provisional", but PLAN section 14 records D-15 as decided. | Editorial. Drop "provisional" |

## Notes on independence

- The gate G1 UART transmitter and its tests were written by the same session. That is acceptable for G1, whose purpose is proving the flow, not the design. From day 2, the verification agent works only from `docs/isa.md` and `docs/architecture.md`.
