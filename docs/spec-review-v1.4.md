# Review of the ISA v1.4 spec, before the RTL and model are built

**Date:** 2026-12-21. **Scope:** `docs/isa.md` sections 4.5, 4.7 and 9, `docs/architecture.md` sections 2, 3.1 and 4.5, and `docs/host-interface.md` v0.2. **Reviewer:** a separate Claude Code session that read only these specs and the existing programs and tools, not `hw/` or `src/`.

The RTL agent and the verification agent build v1.4 from these specs in parallel on Dec 22 and 23. Any point either side has to guess turns into a lockstep disagreement later, so this list tries to find those points first. Nothing here changes a spec. The owner, or the planner session that owns the specs, decides each item.

Severity: **high** means the spec as written contradicts itself or allows two incompatible builds. **Medium** means a builder has to guess. **Low** means wording that a reader could misread.

## Summary

| # | Severity | Topic | Proposed fix |
|---|---|---|---|
| S-01 | high | A host memory access and an engine's `LD` or `ST` can be granted the same SRAM clock | Deny the host grant in a clock that holds an engine's data access |
| S-02 | medium | Firmware has about 39 clocks to switch the RX CRC preset after a USB PID | State the budget in isa.md 4.5; test it in the USB device firmware |
| S-03 | medium | `crc reset tx` followed by `crc emit` with no data bits between | Say whether the reset applies before the emitted CRC bits |
| S-04 | medium | Where `PC` points between the two ticks of `LD` and `ST` | `PC` stays on the instruction until the completion tick |
| S-05 | low | `LD isr` and `AUTOPUSH` | `LD` never pushes |
| S-06 | low | `LD osr` ignores `PULL_BITS` and the shift direction | Add one sentence of warning |
| S-07 | low | architecture.md 4.1 lists "reflect in and out"; 4.5 says there is no reflect-in bit | Drop "in" from 4.1 |
| S-08 | low | `inc` with `base` `abs` | Assembler rejects `[addr++]` |
| S-09 | note | The host cannot read a capture buffer while all four engines run | Document it in the capture and replay program README |

## S-01 (high): host and engine can both be granted the SRAM in one clock

**Text.** architecture.md 3.1: host program memory writes "take the port only in a clock where that engine will not execute (not RUNNING, or a start or stop is pending), and are acknowledged in that clock. Such an engine has no `LD` or `ST` in flight, so host and engine accesses never meet." The `pm_ack` paragraph gives the same rule for reads.

isa.md 4.7: an `LD` or `ST` issued in slot clock `s` accesses memory in clock `s + 2`. "Commands act only at slot clocks, so the access in clock `s + 2` always happens once the instruction has issued."

**The conflict.** Engine `e` issues `ST` in slot clock `s`. The host pulses `stop` for engine `e` in any clock from `s` to `s + 2` (R14: a stop in the engine's own slot clock acts at `s + 4`). In clock `s + 2`:

- the port belongs to engine `e`, whose slot is two clocks later;
- a stop is pending for `e`, so the host grant condition holds and `pm_ack` goes high;
- the `ST` data access is due in the same clock.

The same happens with a pending `start`, and with host reads (`pm_re`). So "Such an engine has no `LD` or `ST` in flight" is false for one clock after each issue.

**Why it matters.** This is the normal way to read a capture buffer: the host stops the capture engine, then reads memory. A host that stops an engine in the middle of a capture loop hits the window about once every few instructions. Two builds can follow the text and disagree. One gives the port to the host and loses the `ST` write, or returns the wrong read data. The other gives it to the engine and delays `pm_ack`. Lockstep would then fail on a case neither side can call a bug.

**Proposed fix.** In architecture.md 3.1, change the grant rule to: the host gets the port in a clock where the engine whose slot is two clocks later will not execute **and has no `LD` or `ST` data access in that clock**. The host then waits at most 4 clocks more, which the existing 4-clock give-up in host-interface.md 3.1 already covers. Delete the sentence "Such an engine has no `LD` or `ST` in flight". Add a lockstep or expect test: `ST` in a loop, host `stop` pulsed in each of clocks `s`, `s + 1` and `s + 2`, then a host read of the stored word.

**Check for the give-up limit.** With the fix, a host write can wait for one data access and then one slot. Confirm the 4-clock limit in host-interface.md 3.1 still never drops a write when one engine is stopped. If the RTL counts the 4 clocks from the request, a request that arrives in clock `s + 1` might need up to clock `s + 6`. Either raise the limit to 8 clocks or say that `PM_BUSY` can also be set in this case.

## S-02 (medium): time to switch the RX CRC preset after a USB PID

**Text.** isa.md 4.5: "This lets one engine check a USB token's CRC5 and a data packet's CRC16 on the same lane: it reads the PID, then issues `lane crc reset rx` with the preset that PID needs." architecture.md 4.5: "A `crc reset` of RX in the same clock as a received bit acts first."

**The gap.** USB does not cover the PID with the CRC. The RX CRC must be reset after the PID's last bit and before the first bit after it is fed. At low speed (`LDIV` 40.0), the DPLL samples that bit about 40 clocks after the PID's last bit. The firmware path is: `RX_AVAIL` rises (seen from the next clock), the engine's next tick (up to 4 clocks), `WAIT lane` completes, `IN lane, 8`, a test of the PID type and a jump, then `lane crc reset rx`. That is about six ticks, or 24 to 28 clocks at `DIV` 1.0. It fits, with about 10 clocks to spare. At `DIV` 2.0 it does not fit.

**Proposed fix.** No hardware change. Add to isa.md 4.5: "After `rx arm`, a preset change takes effect for bits received from the next clock. A USB device at low speed must issue it within 39 clocks of `RX_AVAIL`, so it runs at `DIV` 1.0." The USB device firmware (H1) should carry a test that delays the reset by a few instructions and sees `CRC_OK` fail, so the margin is measured, not assumed.

Today's `programs/usb_ls/usb_ls_rx.cham` already issues `lane crc reset rx` right after `in lane, 8`, two ticks after the PID, so the window is met for one preset. The open question is only the extra decision v1.4 adds.

**Cheaper alternative for firmware.** Tokens carry exactly 16 bits after the PID (11 data bits and CRC5) and data packets at least 16. Firmware can reset the RX CRC with preset A (CRC5) on every PID, without deciding first, and switch to preset B only for DATA0 and DATA1. A token then needs no decision in the 39-clock window. Only data packets do, and their PID test is one masked compare.

## S-03 (medium): TX preset reset with no data bits before an emit

**Text.** isa.md 4.5: the TX select "takes effect together with [the reset marker], just before the next queued bit is sent". architecture.md 4.5: "The CRC itself takes no queue room."

**The gap.** Take `lane crc reset tx preset b` immediately followed by `lane crc emit`, with no `OUT lane` between. CRC bits are not queued bits. So the reset marker waits for a later data bit, and the emit sends the old register with the old preset's width and final XOR. A builder could instead treat the emitted CRC as "the next bit sent" and apply the reset first. No current program does this: `programs/usb_ls/usb_ls_tx.cham` sends at least one data byte. But a zero-length USB data packet (DATA1 with no payload, the status stage of every control transfer) does exactly this. With that program's order (`out lane, 16` for SYNC and PID, `lane crc reset tx`, then the data bytes, then `lane crc emit`), a zero-length packet has nothing between the reset and the emit. This is not new in v1.4, but v1.4 adds the preset select to the same marker, and H1 needs zero-length packets.

**Proposed fix.** Say which one holds. Recommended: the TX reset marker also applies before a CRC emit that follows it in queue order. A zero-length packet then emits the preset's init value after the final XOR, which for USB CRC16 is `0x0000`, the right answer. The other reading makes the status stage of USB enumeration need a workaround in firmware.

## S-04 (medium): `PC` between the two ticks

**Text.** isa.md 4.7 says the register and `inc` change on the completion tick, and STATUS shows the engine as stalled between the ticks. It does not say when `PC` advances.

**Why it matters.** The debug port reads `PC`. A host that stops an engine between the ticks sees one of two values, and lockstep compares debug reads (or will, once config readback is in lockstep, PLAN 7.2). R2 suggests the answer (a stalled instruction commits nothing), but `LD` and `ST` are not stalls in the `WAIT` sense: they never re-evaluate.

**Proposed fix.** Add: "`PC` stays on the `LD` or `ST` until the completion tick, where it advances (or, for `ld pc`, takes the loaded value)."

## S-05 (low): `LD isr` and autopush

`LD isr` sets `isr_bits = 32`. With `AUTOPUSH = 1` and `PUSH_BITS` of 32 or less, `isr_bits` is now at the push threshold. isa.md 4.2 defines autopush only "after an `IN`". Add to 4.7: "`LD isr` never pushes. The next `IN` pushes if `AUTOPUSH` is on."

## S-06 (low): `LD osr` and `PULL_BITS`

`PULL` places a word as `w << (32 - PULL_BITS)` when `OUT_RIGHT = 0` and sets `osr_bits = PULL_BITS`. `LD osr` always sets `OSR = w` and `osr_bits = 32`. That is a clear rule, but a program that replaces `pull` with `ld osr` in a left-shifting program sends the wrong bits. One sentence in 4.7 saves a debugging session: "`LD osr` ignores `PULL_BITS` and `OUT_RIGHT`. For left-shifting programs, store the word left-aligned."

## S-07 (low): reflect-in

architecture.md 4.1 says the CRC supports "reflect in and out". Section 4.5 says "There is no reflect-in bit, because the line order already fixes the bit order". Section 4.5 is the built behavior. Change 4.1 to "reflected output".

## S-08 (low): `inc` with an absolute address

isa.md 4.7: `inc` is "ignored with `base` `abs`". The encoding is fine. The assembler should reject the source form `[0x3F0++]` instead of silently dropping the `++`, the same way R7 made bare `pull` an error. The verification agent owns the assembler, so this is a note for them.

## S-09 (note): reading a capture buffer while all engines run

host-interface.md 3.1: with all four engines RUNNING, a host memory access is dropped and sets `PM_BUSY`. A capture and replay demo that uses all four engines has to stop one engine before the host can read the buffer. That is a fair rule, not a spec gap. The capture program's README should say so, and its chip test should check `PM_BUSY` stays clear.

## Checked and found consistent

- `ST cycles` stores `CYCLES` at the issue tick, which matches R8 ("an instruction executing in clock `c` reads `c`").
- Self-modifying code: an `ST` writes at the end of clock `s + 2`, and the writing engine's next fetch is at `s + 6` at the earliest, so it sees the new word as 4.7 says.
- `LD pc` and the fetch of the next instruction: `PC` changes on the completion tick, and the next fetch is two clocks before the next issue slot, so it reads the new `PC`.
- `ld x, [x++]`: the loaded value wins, stated in 4.7. `ld xy, [x++]` follows from the same sentence.
- Faults (reserved `reg` or `base`) are found at the issue tick, two clocks before the access, so "no memory access happens" can be built.
- Programs are placed at an absolute base by the assembler (`tools/chameleon/asm.py`), so a label used as an `LD` or `ST` address resolves the same way as a jump target. No relocation rule is missing.
- Opcodes 13 and 14 were reserved in v1.3, so a v1.3 program cannot contain them, and backward compatibility holds as section 9 says.
