# Loads, stores and the second CRC preset (ISA v1.4)

## What was added

- **`LD` and `ST`.** An engine can read and write the 1024-word program memory as data. Tables, USB descriptors, jump tables, capture buffers and mailboxes between engines now live on the chip, in the same memory as the programs.
- **A second CRC setup per lane.** Each lane holds two complete CRC configurations, A and B. A program picks one with `lane crc reset ... preset b`. One lane can now check a USB token's CRC5 and the data packet's CRC16 without the host stepping in.

Every v1.3 program runs unchanged. The ID register reads version 2 so a host can tell the chips apart.

## How an engine uses memory without slowing anyone down

There is one SRAM with one port, and four engines take turns, one clock each in every four. Two clocks before an engine's turn, the memory is read for that engine's next instruction. That clock belongs to the engine. Nobody else ever uses it.

An `LD` or `ST` borrows that clock. The engine's turn goes like this:

1. **Issue tick.** The engine works out the address (an absolute address, or X or Y plus an offset) and, for `ST`, the value. Nothing visible changes yet.
2. **Two clocks later**, in the engine's own memory clock, the memory is read or written instead of fetching the next instruction.
3. **Completion tick**, the engine's next turn. `LD` puts the word in its register, and `inc` adds 1 to X or Y. The next instruction is fetched as usual before the turn after that.

So every `LD` and `ST` takes exactly two ticks, always. No engine waits for another, and the host never delays an engine. A test runs one engine through a timed loop twice, once next to an idle engine and once next to an engine doing loads and stores in a tight loop. The issue clocks match exactly.

## Why it fits in the existing design

- **No second memory port, no new memory.** A second SRAM macro was rejected (D-28): a new floorplan and power stripes, too much risk for the time.
- **The ring stays.** Engine state moves around a ring of registers, one place per clock (explainer 06). The word an `LD` reads arrives from the memory just as the engine's state passes one point in the ring, and it is stored there. No selector picks one engine's state, which is what made the old design unroutable.
- **Few new flops.** The read word, or the value to store, sits in the flops that `WAIT` uses for its counters. An engine is never in a `WAIT` and an `LD` at the same time. Each engine also keeps the waiting instruction (20 bits), its address (10 bits) and two flags, so the completion does not depend on fetching the instruction again.

## The edge cases, and what the hardware does

- **Stopped between the ticks.** The engine freezes, as in any stall. The word it read stays with it. Resume finishes the `LD` with that word, even if memory changed while it was stopped.
- **Started between the ticks.** Start throws the half-done instruction away. A store has already happened and is not undone.
- **The host asks for memory while a stop is pending.** The store or load still owns its clock, so the host waits for the next free one. The spec said such an engine has no load or store in flight; that is not true for a stop that arrives one clock after the issue. This is logged as a proposed spec fix.
- **Self-modifying code.** A store is done before the engine's next fetch, so the next instruction sees it. The test overwrites a `HALT` with a `SET` just before reaching it.
- **Reserved encodings** stop the engine with ILLEGAL and change nothing, not even memory.

## The CRC presets

A lane's CRC has a width, polynomial, start value, final XOR, residue and output reflection. Preset A is at lane registers 1 to 5 as before. Preset B is at 8 to 12.

- **Receive:** the choice takes effect at once, with the reset.
- **Transmit:** the choice travels with the reset marker in the queue. Bits already queued keep the old preset. This matters because a program queues the next packet while the last one is still going out. A test queues a token with its CRC5, then switches to preset B and queues the data packet. The token still goes out with CRC5, and the data packet gets CRC16.

## What it cost

Measured with `scripts/area.sh` (Yosys, typical corner, before placement), against `main` before v1.4 (`a8d789d`):

| | Before | v1.4 | Change |
|---|---|---|---|
| Chip cells | 25,767 | 28,938 | +3,171 (+12%) |
| Chip flops | 3,937 | 4,404 | +467 |
| Chip area with the SRAM | 0.539 mm² | 0.588 mm² | +0.049 mm² |
| Engine block cells | 15,464 | 16,331 | +867 |

Most of the new flops are preset B's registers: 134 per lane. Loads and stores add 128 flops, 32 per engine. The harden result is in PLAN section 16.

## How it was checked

- Hardcaml expect tests, each failing without its change: every `LD` and `ST` register, addressing and wrap, `inc` with a load that wins over it, timing and side-set, stop and resume, start, host access, cycle-exactness, a mailbox, reserved codes; presets on both directions; `ID` and the lane window.
- Chip tests through the pins (`test/test_mem_chip.py`): a table played with `LD` and captured with `ST pins` by a second engine, and a USB token and data packet with CRC5 and CRC16 on one lane.
- Mutation: removing the host-wait rule, never clearing the access flag, letting start keep the half-done instruction, and making the transmit preset act at once each fail a test.
- The verification agent builds its own model of v1.4 from the spec, without reading this RTL, and lockstep compares the two.
