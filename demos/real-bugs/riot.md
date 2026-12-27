# A Second Project: RIOT

This page was written and pushed before either of these drivers was run. The scoring is the one of [the first list](list.md). The question: does it only work on Zephyr?

[RIOT](https://github.com/RIOT-OS/RIOT) is another operating system for microcontrollers, under the LGPL 2.1. The rule is the same, with three differences:

- The history up to [`a7b03a00`](https://github.com/RIOT-OS/RIOT/commit/a7b03a00e71155571747de2b1cb6ff1e9cd9b4e8) of 2026-12-27, with no first year, because there are fewer drivers.
- The folder is `drivers/`, where each driver has a folder of its own.
- The search stops at three bugs. There were only two.

The search of [`candidates.py`](candidates.py) with these settings (`--riot`) finds 57 commits. An AI (Claude Code) read their subjects, and the changes of those that can touch a byte on the bus.

| No. | Fix, author, date | Name | What was wrong | What the test program does | Device and place | Wrong byte | Right byte | Source of the right byte |
|---|---|---|---|---|---|---|---|---|
| 17 | [`cbae0186ca`](https://github.com/RIOT-OS/RIOT/commit/cbae0186ca69ccff988bca3e3edea8088eb94c52), Benjamin Valentin, 2020-07-21 | `stmpe811` | The interrupt is set to a level instead of an edge. | stmpe811_init with a callback | `0x41`, register `0x09` | `0x01` | `0x03` | commit message; STMPE811 data sheet, INT_CTRL |
| 52 | [`d188293b15`](https://github.com/RIOT-OS/RIOT/commit/d188293b15cdfbe26390bf4475d553d6794584b2), Ruediger Bartz, 2015-11-20 | `tcs37727` | The value of a register is sent as its address, and the address is missing. | tcs37727_init with 200 ms | `0x29`, register `0xAD` | `0x00` | nothing goes there: `0xAD` belongs into register `0x81` | the driver's own names; TCS3772 data sheet, ATIME |

The breakpoint for number 52 stops at any byte written to `0xAD`. The sensor reads this as its register CONFIG (`0x0D`), with the bits for a command and for counting up. The program has no reason to write there.

## Looked at twice and left out

| No. | Fix | Driver | Why not |
|---|---|---|---|
| 7 | `a9f3ce121a` | ft5x06 | The corrected register addresses are defined, and the driver before the fix does not use them. Point 5 |
| 11 | `fcece44394` | l3gxxxx | A name in the build settings. Point 5 |
| 14 | `27265095cd` | ccs811 | Only the answer to the caller was wrong. Point 5 |
| 18 | `2581fdee66` | apds99xx | A byte was missing, and no wrong one was sent. Point 5 |
| 35 | `fb65067d3a` | adxl345 | One bit of the byte is repaired, and the byte still does not match the data sheet. So this fix does not give a right byte. Point 6 |
| 53 | `cb6f3e9566` | l3g4200d | The order of starting the bus. Point 5 |
| 54 | `d317ea2d3a` | hdc1000 | It uses a number as an address in memory. Point 7 |

The others change how a reading is converted, a build, a comment, or a lock.
