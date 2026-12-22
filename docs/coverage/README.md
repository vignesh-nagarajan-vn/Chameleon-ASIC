# Chip coverage

`scripts/coverage.sh` runs the chip tests on `src/chameleon.v` with Verilator
counters and writes [summary.txt](summary.txt). Only the generated RTL
counts. The SRAM model and the testbench do not.

| Run | Verilator | Tests | Lines | Bits that toggled |
|---|---|---:|---:|---:|
| 2026-12-21 | 5.038 | 61 | 5,748 of 6,050 (95.01%) | 33,047 of 43,577 (75.84%) |
| Same 61 tests, counted again | 5.055 | 61 | 7,082 of 7,390 (95.83%) | 33,047 of 43,577 (75.84%) |
| With `test/test_tables_chip.py` | 5.055 | 79 | 7,390 of 7,390 (100.00%) | 35,306 of 43,577 (81.02%) |
| With the 10BASE-T receive and demo board tests | 5.055 | 94 | 7,390 of 7,390 (100.00%) | 35,564 of 43,577 (81.61%) |
| With the CAN node and ping tests ([summary.txt](summary.txt)) | 5.055 | 111 | 7,390 of 7,390 (100.00%) | 36,043 of 43,577 (82.71%) |

Verilator 5.055 counts more lines than 5.038 for the same file, so the first
two rows differ. The 302 lines missed on 2026-12-21 are all among the 308
missed in the second row. The first run's "toggle directions" were bits: a
bit counted once, for a change either way. The summary now shows both
measures. By direction the last run reaches 70,898 of 87,154 (81.35%).
One more test, `board_real_sdk`, is skipped: it needs a checkout of the demo
board SDK.

Line coverage says a line ran. It does not say a test checked the result.
[mutation-core.md](../mutation-core.md) and lockstep cover that side.

## The 308 lines

[classified.json](classified.json) has one entry per line range: the
hardware, the class, and the test, proof or reason.

| Class | Lines |
|---|---:|
| Reachable, now hit by a test that checks the result | 308 |
| Unreachable, unbounded proof | 0 |
| Not reached within a bounded proof | 0 |
| Unreachable, written reason | 0 |
| Unexplained | 0 |

No line needed a proof, because every line could be reached through the pins.
302 of them are arms of `case` tables: the protocol tests used some rows of a
table and not others. The other 6 are register writes that only Verilator
5.055 counts: CRC preset B of lane 1 (5 registers) and its forced line state.

| Table | Lines | Test in `test_tables_chip.py` |
|---|---:|---|
| Lane input selects `XL` | 86 | `chip_every_lane_input` |
| Glitch filter codes 5 to 7 | 78 | `chip_unused_filter_codes` |
| Engine input selects `XI1` to `XI3`, codes 10 and 13 to 15 | 34 | `chip_unused_input_selects` |
| Pin base rotations | 32 | `chip_every_pin_base` |
| CRC bit position, 32-bit CRC | 30 | `chip_stuff_kind_and_crc32` |
| Stuffing kinds, both lanes | 20 | `chip_stuff_kind_and_crc32` |
| Jump conditions and their indexes | 12 | `chip_every_condition` |
| `PULL_BITS` and `PUSH_BITS` | 6 | `chip_every_pull_and_push_width` |
| CRC preset B, lane 1 | 5 | `chip_stuff_kind_and_crc32` |
| `MOV` sources | 4 | `chip_every_mov_source` |
| Forced line state, lane 1 | 1 | `chip_line_states` |

The expected values come from the specs and, for the CRC, from Python's
`zlib`. The session that wrote these tests read the generated RTL to find the
rows, so it is not the independent verification agent.

Each entry was checked alone: a run of only the named test hits every line
the entry lists.

The report compares the SHA-256 in `classified.json` with the RTL and stops
if they differ, because line numbers mean nothing in another file. It also
stops if the text of a line differs, or if a test hits a line that an entry
calls unreachable. A line whose named test no longer reaches it counts as
unexplained.

## Bits that never toggle

8,013 of 43,577 bits did not change in the run with 94 tests. The counts in this
section come from `scripts/toggle_groups.py`, run on that run's data. The goal
here is to know why, not to raise the number.

**4,775 of them are constants.** They are literals and wires tied to a
literal, such as the zero upper half of a 16-bit value on a 32-bit bus. No
test can toggle them. They were found by propagating the literals through the
netlist, without simulation. Another 1,036 constant bits count as toggled,
because they settle to 1 at time 0.

The other 3,238 are 750 register bits and 2,488 wires. Each wire is listed
with the nearest register that also has bits that never toggled.

| Group | Register bits | Wires | Why |
|---|---:|---:|---|
| Lane TX mark queues: line state, CRC reset mark, preset | 125 | 881 | A mark enters the 32-bit queue behind the bits already there. No test sets one with more than 16 bits queued |
| Lane bit clocks: `LDIV` and accumulators | 89 | 480 | Every test uses a bit time below 128 clocks, and most use a whole number of clocks, so the high bits and most fraction bits stay 0 |
| Lane CRC polynomials, residues, final XORs, sync patterns, widths | 134 | 188 | Constants of the protocols tested |
| `TMO`, the WAIT timeout | 56 | 154 | One program sets a timeout, always 24 ticks |
| FIFO words | 149 | 33 | Some words only carry bytes |
| Second call level | 44 | 123 | No chip test nests two calls. See below |
| `IRQ_CODE` | 22 | 114 | Tests use few codes |
| Host SPI address and command | 10 | 118 | The memory map ends at `0x140F`, and commands use the low 2 bits |
| `LD` and `ST`, the held instruction | 36 | 69 | Bits that no chip program sets |
| Engine clock dividers, bits 15 to 23 | 36 | 63 | No accumulator reaches 128 clocks |
| First call level, address bits 6 to 9 | 16 | 40 | Calls sit in the first 64 words |
| `CYCLES` bits 21 to 31 | 11 | 41 | They need more than 2 million clocks |
| Lane `MODE` bits 12 to 14 | 6 | 25 | Reserved, always written 0 |
| Other registers | 16 | 46 | One bit each |
| No such register nearby | 0 | 113 | Not traced further |

One group was a function that no chip test used, not only unused values: a
call inside a call. `test/test_calls_chip.py` covers it since, on all four
engines, and was added after this run. It fails when the second stack slot is
broken on purpose.
