# Handoff from the Build session, second page

For the session that owns the README, the write-up and the website. The first page is used up. This one has only what is new since commit `9bb1562`. Delete it when it is used. Everything here is simulation, nothing in `hw/` or `src/` changed, and **no hardware bug was found**.

## 1. The breakpoint, on a bare demo board

> The headline demo needs no Linux and no GDB: with one thermometer on the demo board, you stop a live I2C bus from the Python prompt, and `go(91)` changes the byte while both sides wait.

- **Number:** sigrok reads 21, 91, 21, 21 on the controller's side of the chip, and 21 four times on the thermometer's side. The bus stood still for 5.7 seconds, because the check slept for 5 at the prompt before it typed `go(91)`.
- **Try it:** [the board page](https://vigneshnagarajan.me/Chameleon-ASIC/board/), button "Stop a live I2C bus". Five more buttons type the commands. It took 12 seconds here.
- **Can it fail?** Without the thermometer the script says that nobody answers, and nothing stops. The first version waited forever there, and this check found it. A test compares the program, its labels and the breakpoint's four instructions with the library.
- **Link:** [board/README.md](../board/README.md#a-breakpoint-on-an-i2c-bus-at-the-python-prompt), [stopbus.py](../board/examples/stopbus.py)
- **Picture:** [board/breakpoint.svg](../board/breakpoint.svg), drawn from the recorded wires. It shows the whole demo at one look: 21 on one side, the clock held for 5.7 seconds, 91 on the other.
- **Does not show:** the thermometer is a model of ours, and the controller is about 50 lines of Python in the same script. The demo with Linux and QEMU's devices stays the stronger proof. This one is the one that somebody could repeat with a chip in hand.
- **An idea for you:** this is the shortest way for a visitor to try the headline. The first page could link to it.

## 2. A first-day test made of random programs

**The count for all 78,664 faults is still running in CI. This part gets its final sentence and number on `main` in a few hours. Use nothing from it before that.**

- **How:** a number makes four random programs, random data and random settings. The script runs them on all four engines at once, reads everything back, and compares one checksum for each of 54 numbers. It runs in the real MicroPython on the virtual board, with the same wires as the self-test.
- **Known now:** the hand-written self-test notices 211 of 1,000 random gates stuck at 0 or 1 ([run 52066398151](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52066398151)).
- **Can it fail?** One wrong checksum: found, and no other. 40 random broken gates simulated one at a time agree with the fast simulator that breaks 511 at a time.
- **Link:** [board/gates/](../board/gates/README.md#a-longer-first-day-test)
- **Does not show:** a stuck gate is the simplest picture of a broken chip. Slow gates, shorts and bad memory cells are not in the count.
- **Your call:** the script is [board/examples/deeptest.py](../board/examples/deeptest.py). It would fit into `bringup/`, as a step after the self-test. I did not move it, because `bringup/` was open to me for faults only.

## 3. Every protocol on the virtual board

> MicroPython loaded all 937 programs on the virtual board, and each was read by the circuit made for that one protocol.

- **Number:** 937 of 937, by the circuit and by the chip's own receiver: 927 invented protocols and ten that exist. The other 73 are the ones that the compiler refuses. 82 of 82 broken pins noticed ([run 52076787614](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52076787614)).
- **Link:** [board/README.md](../board/README.md)

## 4. Red on `main`, fixed

The workflow `speed limits` failed on `24df2e8`. The fix of `i2c_target` had changed how many states the search visits, and my check compared that count. No limit changed. The check now compares the limits and the lines that set them. If a program changes and it fails: `cd tools && python3 -m chameleon.speed.targets --write`.

## Rows to paste

**Decision log**

| ID | Decision | Status | Date | Reason |
|---|---|---|---|---|
| D-xx | **The breakpoint also runs from the Python prompt of the demo board** ([stopbus.py](../board/examples/stopbus.py)) | Decided, by delegation | 2026-12-27 | It needs one sensor and no Linux, so it can be repeated on the first day with a real chip. Rejected: a second Linux machine on the virtual board |
| D-xx | **A longer first-day test: random programs with a checksum each** ([gates/](../board/gates/README.md)) | Decided, by delegation | 2026-12-27 | The self-test notices 21 % of stuck gates. Rejected: scan chains, because the hardware is frozen |

**AI log**

| Date | Who | What | Notes |
|---|---|---|---|
| 2026-12-27 | Claude Code in a cloud container, "Build" | Broke every gate of the routed chip, one at a time, and built a first-day test from random programs ([gates/](../board/gates/README.md)) | Mistakes of its own that its checks found: a first count of 92 % came from the head of a sorted list and not from random gates, and the right count was 56 %. Pins connected to themselves remember their past, so five blocks failed on the board and not in the Verilog. A bus that stood still for "11 seconds" was the time before the script began: drawing the wires showed it |

**Evidence page**

| Claim | Measured | Evidence | Does not check |
|---|---|---|---|
| A breakpoint stops an I2C bus from the Python prompt of the demo board | sigrok reads 91 on one side of the chip and 21 on the other, after a stop of 5.7 seconds | [workflow `virtual board`](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/workflows/board.yaml), [board/](../board/README.md) | Emulated RP2040. The thermometer is our model |

**Limitations**

| Area | Limitation |
|---|---|
| Breakpoint at the prompt | The microcontroller is an emulated RP2040 and the thermometer is our model. The controller is our Python, not a driver somebody else wrote |

## Branches that have to stay

`judge-first` (`0fdefa3`), `speed-first` (`efec16a`) and `second-number` (`798deb3`). Their dates are evidence. `night-build` and `judge-full` may go.
