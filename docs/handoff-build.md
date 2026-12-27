# Handoff from the Build session

For the session that owns the README, the write-up and the website. Delete this page when it is used up. Everything here is simulation, and nothing in `hw/` or `src/` changed.

**No hardware bug was found.** The published numbers of the random protocols (927 of 1,000) and of the translator (471 of 500) held.

## The pieces

### 1. A circuit for each of 1,000 protocols

> For each of 1,000 invented protocols, Hardcaml built a circuit that speaks only that one. One chip, frozen before, talks to 927 of them.

- **Number:** 927 pass, 0 fail. The other 73 have a circuit, but the compiler refuses to write a program for the chip, so their circuit exists alone. Pairs of the translator: 471 of 500.
- **Can it fail?** The circuit was built from a sheet with one wrong detail, once for each protocol: noticed 927 of 927 times.
- **The other judge:** the two read 52,238 frames and differ in one, where the sheet does not say what is right (protocol 694, the last stuffed bit). No value differs.
- **Area:** a receiver and a sender take 14,368 µm² in the middle. The chip without its memory is as large as 41 of them. All 1,000 together are as large as 24 chips. Not fair to the circuits: they have no host port and no buffer. Not fair to the chip: it can also answer on a bus, hold a wire at a breakpoint and run four programs at once.
- **Link:** [judge/](../judge/README.md). **Picture:** [judge/circuits.svg](../judge/circuits.svg)
- **Does not show:** both judges read the same data sheets, which one session wrote. The [ten protocols that exist](../judge/README.md) have sigrok as a third reader: 10 of 10.

### 2. A second random number

> Then a random number that did not exist yet invented 1,000 more, and only the circuits judged: 938 pass, none fails.

- **Number:** 938 of 1,000 pass, 0 fail, 62 refused. Pairs: 456 of 500, 0 fail, 44 refused. It stands next to the first number and is never added to it.
- **Link:** [judge/second-number/](../judge/second-number/README.md). The rules were pushed at 04:57 UTC, the number appeared at 05:40.

### 3. A virtual demo board

> The first power-up script already runs, on a virtual copy of the board: the real MicroPython on an emulated microcontroller, wired to the chip.

- **Number:** 38 of 38 rows of the self-test pass, and 11 of 11 broken boards are noticed, each by the rows that need the broken pin.
- **It is the board with an RP2040.** A new chip would get one with an RP2350, for which there is no emulator that runs this firmware.
- **Links:** [board/](../board/README.md), and the page of the website [/board/](https://vigneshnagarajan.me/Chameleon-ASIC/board/). The site's first page did not get heavier. A link from there is yours to add.
- **New on that page:** pick one of ten protocols that exist, or type a number from 1 to 1,000. MicroPython loads the program that the compiler wrote, and the Hardcaml circuit for just that protocol reads the wire in the browser.
- **What it found in our files:** one stuck pin among the `ui` or `uo` pins, and the board does not find the project at all. `bringup/README.md` did not say so. It does now.
- **Does not show:** voltages, contacts, or how fast silicon is.

### 4. The same board, with the chip as gates

> The self-test, typed into the real MicroPython, also passes when the chip is its routed gates.

- **Number:** 38 of 38 rows on the routed netlist of the frozen chip ([run 52066398151](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52066398151)), and 38 of 38 on the netlist of the FPGA. One run takes one to two minutes.
- **Link:** [board/gates/](../board/gates/README.md)
- **Does not show:** timing. A gate answers at once here.

### 5. The FPGA build

> The chip also builds for a common FPGA board. Nobody has loaded it yet.

- **Number:** 42 MHz in the middle of ten placements (38.8 to 44.0), not 60. The bitstream is built for 30 MHz. 24 chip tests pass on the mapped netlist, and two planted faults fail.
- **Link:** [fpga/](../fpga/README.md). Its second line says that it has never run on a board. Please keep that next to every mention.

### 6. Speed limits read from code

> We read each program's speed limit from its code, with the line that sets it, and then measured the same limit on the chip.

- **Number:** 26 of 26 limits that were predicted first equal the measured ones. 14 of the 26 are just the smallest divider. In 297 programs with a planted delay, the tool never said "fine" when the wires broke a rule: 0 false.
- **Also:** programs that follow a clock from outside, and programs that send with a lane.
- **Link:** [tools/chameleon/speed/](../tools/chameleon/speed/README.md)
- **Does not show:** what happens when the host is late.

## What to correct in your files

1. **`docs/rates.md`:** `spi_target` is listed as good at 16 clocks a bit and `i2c_target` at 35. The code says 17 and 36. The chip agrees: one clock lower, it goes wrong from one of the four places in a tick where a clock edge can fall. The safe rates are 1.76 MHz and 833 kHz.
2. **Nine I2C hosts of the second round** say 400 kHz, and hold the clock low for 1.20 µs. The standard wants 1.30. `DIV` 6 is legal, at 312 kHz. At the 100 kHz setting the hold time after a START is 3.73 µs and not 4.0. No result changes: the rules of that round name no time. [The table](../tools/chameleon/speed/README.md#what-it-found-in-this-repository).
3. **`ws2812_framebuffer`:** the low time at the end of a word is 1,133 ns. The data sheet allows 1,000.
4. **`docs/random-protocols/README.md`:** the compiled receiver never reads the lane's flag for a wrong stuffed bit. A frame in which noise inverted just that bit is accepted. It is a gap in the compiled programs, not in the chip.
5. **`.github/workflows/playground.yaml`:** please add `board/**`, `bringup/**` and `judge/src/**` to its paths. Else a change there does not reach the website.

## Rows to paste

**Decision log** (the next free number is yours to give)

| ID | Decision | Status | Date | Reason |
|---|---|---|---|---|
| D-xx | **A second judge, built as hardware.** One circuit pair for each data sheet, generated by Hardcaml in a session that had not seen the compiler or the first judge ([judge/](../judge/README.md)) | Decided, by delegation | 2026-12-27 | The first judge was written by the session that wrote the compiler. Rejected: a second judge in Python, which would show less |
| D-xx | **A second public random number, never added to the first** ([rules and result](../judge/second-number/README.md)) | Decided, by delegation | 2026-12-27 | The first thousand were known when the second judge was built. A new number is the only test that nobody could prepare for |
| D-xx | **The virtual board is the RP2040 one** ([board/](../board/README.md)) | Decided, by delegation | 2026-12-27 | No emulator of the RP2350 runs the board's firmware. The Python that drives the chip is the same |
| D-xx | **The FPGA build is published with "never run on a board" in its first lines** ([fpga/](../fpga/README.md)) | Decided, by delegation | 2026-12-27 | No hardware is bought or rented. A file that somebody can load is worth more than none, if it says what it is |

**AI log**

| Date | Who | What | Notes |
|---|---|---|---|
| 2026-12-27 | Claude Code in a cloud container, "Build" | Built the [second judge](../judge/README.md) as Hardcaml circuits, the [virtual board](../board/README.md), the [FPGA build](../fpga/README.md) and the [speed limits](../tools/chameleon/speed/README.md) | The judge's reading of the data sheets and the speed predictions were pushed before the results were opened: branches `judge-first`, `speed-first`, `second-number`. Mistakes of its own that its checks found: the listener of a slow second protocol did not see idle line first, a pad of the FPGA read what the design drove, and the reset of the JavaScript chip ended one clock early |

**Evidence page**

| Claim | Measured | Evidence | Does not check |
|---|---|---|---|
| A circuit built for only one protocol agrees with the chip, for every protocol that has a program | 927 of 927, both directions, and 471 of 471 pairs. 927 of 927 wrong details noticed | [run 52057692598](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52057692598), [judge/](../judge/README.md) | Both judges read the same data sheets |
| The same for 1,000 protocols of a random number that did not exist when the rules were pushed | 938 pass, 0 fail, 62 refused | [run 52059267601](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52059267601), [rules](../judge/second-number/README.md) | The kinds of protocols are the ones of the first thousand |
| The first power-up script runs in the real MicroPython | 38 of 38 rows, 11 of 11 broken boards noticed | [board/](../board/README.md) | An emulated RP2040, a board with an RP2350 is different |
| The design runs on the netlist of an FPGA | 24 chip tests, 2 of 2 planted faults noticed, 42 MHz | [fpga/](../fpga/README.md) | Never loaded into an FPGA |
| A program's speed limit can be read from its code | 26 of 26 equal to the measured ones, predictions pushed first | [speed/](../tools/chameleon/speed/README.md) | 14 of the 26 are the smallest divider. A late host is not followed |

**Limitations**

| Area | Limitation |
|---|---|
| Circuits as a judge | They sample a clean digital wire with 0.5 % clock error and 5 % jitter. Draw and sheets have one author |
| Virtual board | An RP2040, not the RP2350 of a new board. Nothing here is analog |
| FPGA | Built for 30 MHz, never loaded into a board |
| Speed limits | Edges of one engine or lane. A late host and a second engine on the same pin are not followed |

## Branches that have to stay

`judge-first` (`0fdefa3`), `speed-first` (`efec16a`) and `second-number` (`798deb3`). Their dates are evidence: they were pushed before the results were opened, or before the random number existed. `night-build` and `judge-full` may go.
