# Handoff: Real Driver Bugs

For the session that owns the write-up, the README, the website and the video. Written on 2026-12-27 on the branch `real-bugs`. The page is [demos/real-bugs](../demos/real-bugs/README.md). Everything in it is simulation.

## The Sentence

> I took 20 bugs that Zephyr had already fixed, from its public history. 18 of them sent a wrong byte. Chameleon stopped on all 18. In 6 of them the innermost line of the driver was already in the code that the fix changed, and in 14 some line of the call stack was.

The 6 is the strict score. [The list](../demos/real-bugs/list.md) was fixed before the runs, and it says that both numbers are shown and the strict one comes first. Never say "finds bugs". It goes from a wrong byte that somebody knows to the code that sends it.

One line more, if there is room:

> The list, the wrong bytes and the scoring were pushed [before any driver ran](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/real-bugs-first), and two bugs of a second project, RIOT, came in the same way. Both score "Line".

The page answers the first thing that readers say about `demos/wire-to-code`: "You wrote the program it debugs, and you put the bug in." Here others wrote the driver, made the bug and repaired it.

## The Three Best Bugs

The files for the website are in [demos/real-bugs/web/](../demos/real-bugs/web), one for each bug that ran, in the format of `playground/web/code.json`. The top of [export.py](../demos/real-bugs/export.py) lists the differences. The recording holds only the messages around the byte.

| File | In one line | What Chameleon names |
|---|---|---|
| `lp5562.json` | Somebody switches an LED off, and it goes to full brightness: `0xFF` instead of `0x00` | `lp5562_led_off`, one call up. The line itself says `LED_BRIGHTNESS_MAX`, and the fix changes this very statement |
| `pcf8563.json` | A clock is set to 2026, and the year goes out as `0xC6` instead of `0x26` | `pcf8563_set_time`, the innermost line. The page also shows GDB going back in time here |
| `2smpb_02e.json` | Somebody wrote `0x101` where binary `101` was meant: `0x25` instead of `0xB5` | The very statement, as the innermost line |

The first one is the easiest for a stranger. It needs no knowledge of clocks or number formats.

## What It Does Not Show

- It does not find unknown bugs. Somebody has to know which byte is wrong.
- The rule picks bugs that put a wrong byte on an I2C bus. Most driver bugs do something else: of the first 121 fixes that the search found, 20 fitted.
- Simulation. The devices are tables of registers, and a small stand-in takes the place of the kernel.
- The processor makes the bus itself. With an I2C block or DMA, the call stack would show something else.
- An AI read the history and chose the 20 by the rule. It was wrong about two: `icm40627` and `lsm9ds0_gyro` send no byte at all. That is on the page.

## Rows for Other Pages

**Decision log**, PLAN section 14:

```text
| D-69 | **Real driver bugs, with the fix as the answer key** ([demos/real-bugs](../demos/real-bugs/README.md)) | Provisional | 2026-12-27 | Readers said that the bug in the main demo is ours. So the bugs come from Zephyr's public history, by a rule that was pushed before the first run. Rejected: choosing the bugs that look best, and changing the scoring after the first misses |
```

**AI log**, sessions:

```text
| 2026-12-27 | Claude Code in a cloud container, real driver bugs (D-69) | Wrote the rule, the list of 20 fixed Zephyr bugs and the scoring, and pushed them before any run ([real-bugs-first](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/tree/real-bugs-first)). Then ran the drivers before and after each fix on the simulated chip ([demos/real-bugs](../demos/real-bugs/README.md)) | The first breakpoint used `watch`, which does not stop when a register gets its old value again, and missed a bug. It is `awatch` now. The list was wrong about two bugs that send no byte at all. Four misses are explained on the page |
```

**Evidence page.** `scripts/evidence.py` writes that page, so the row belongs into the script, next to the one for `demos/wire-to-code`. The numbers are in `demos/real-bugs/results.json`:

```text
| It names the code behind bugs that others made and repaired | 20 bugs that Zephyr had fixed, chosen by a rule before any run. 18 sent a wrong byte, and GDB stopped on all 18. The innermost line of the driver is in the code that the fix changed in 6, and some line of the call stack is in 14. Two more from RIOT: 2 of 2. sigrok reads the same bytes, and the repaired drivers do not stop | [workflow](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/real-bugs.yaml), [demos/real-bugs](../demos/real-bugs/README.md) | RTL in simulation. The bugs were known, and the breakpoint needs somebody who knows the wrong byte. The device models and the stand-in for the kernel are from this project |
```

**Limitations**, under Breakpoints:

```text
| **Real driver bugs** | It goes from a known wrong byte to the code that sends it, and not from a symptom to the byte. If one function works out the value and another one sends it later, the call stack shows only the second one: `bma4xx` and `bmi270` on [the page](../demos/real-bugs/README.md#the-misses) |
```

## For the Owner

- The branch `real-bugs-first` has to stay as it is. Its date shows that the list came before the results.
