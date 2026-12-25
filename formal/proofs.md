# The Proofs of Branch cloud/timing-proofs

For the session that reviews and merges. Every command runs from the repository root, needs no RTL tools, and ends with exit code 0 only if every check passes.

## Commands, Times, Assumptions

| Proof | Command | Time | Assumes |
|---|---|---|---|
| USB low-speed and CAN receive on a lane | `python3 formal/timing/lane_rx.py` | 16 s | Clean edges, a clock off by at most d, each edge at most J from its place. CAN: the receiver follows one sender, no arbitration |
| UART receive, on an engine and on a lane | `python3 formal/timing/uart_rx.py` | 20 s | The same. The host reads the FIFO in time |
| `i2c_break` damages no bus | `python3 formal/breakpoints/prove.py` | 25 s | One legal controller, legal devices, lines that change at once, SDA changes once while SCL is low. The short run follows two bits of a byte |
| The same for all eight bits and standard-mode devices | `python3 formal/breakpoints/prove.py --long` | 15 min | The same. About 8 GB of memory |
| A breakpoint stops the right byte | `python3 formal/breakpoints/which_byte.py` | 33 s | One fixed bus timing. No breakpoint on a read of device 0 at register 0 |
| Four breakpoints at once | `python3 formal/breakpoints/which_byte.py --long` | 2.5 min | The same |
| Tests of part A | `python3 -m pytest tools/tests/test_timing_lane_rx.py tools/tests/test_timing_uart_rx.py` | 37 s | |
| Tests of part B, with the seven old faults | `python3 -m pytest tools/tests/test_timing_breakpoints.py` | 90 s | |

Times are from a cloud machine with 4 cores. Part A needs Python only. Part B needs `g++` and `z3-solver`; its tests skip without them, so CI has to install `z3-solver` for them to count.

Details: [timing/receivers.md](timing/receivers.md) and [breakpoints/breakpoints.md](breakpoints/breakpoints.md).

## Where a Proof and the Repository Disagree

| Claim in the repository | What the proof says | Which is right |
|---|---|---|
| `programs/uart_rx/README.md`: dividers from 1 to 4.9 were tested with senders 1% fast | At DIV 1.059 a sender may be 0.29% fast, at DIV 1.086 only 0.24% | The proof. On the full model a steady sender 0.5% fast spoils 2 of 300 zero bytes |
| `docs/rates.md`: `can_rx` passes at -4.8% | The limit is -4.76% | The proof. At -4.8%, 48 of 150 random frames of 60 bits lose bits on the model |
| `programs/i2c_break/README.md`: without a pointer of its own, no register breakpoint stops a device | One does: a read of device 0 at register 0 | The proof. `S 91 55* P` on the model. I2C has no device there |

## Not Done

- **Part C was not started:** the lane's receive path, one CRC step, and the round trip of stuffing and line codes. 24 of the 45 formal tasks are still bounded.
- **The explainer** `docs/explainers/21-*.md` is not written.
- **Result 2 of the breakpoints holds for one bus timing.** Result 1 covers all timings but does not know the register. Together they are not one proof of "the right byte at any timing".
- **`--long` of the two part A programs** was stopped after 14 minutes without a result. Its short run passes.
- `scripts/check.sh` was not run. The branch changes no file that it builds from.

## Proposed Sentences

For `docs/writeup.md`:

> The breakpoint program is also proved. A search went through every state that the program can reach between a legal controller and a legal device, about 90 million of them for the slowest devices, with no limit on the length of a transfer. No byte is lost, added or changed, and no clock stops for good. I took the search back to four older versions of the program. It fails on all of them, and with a second proof it finds all seven faults that tests had found there.

> For four receivers, a program computes the exact limit: how far the sender's clock and its edges may be off before a bit is lost, for any data. At USB low speed an edge may move 146.7 ns with a clock 0.5% off. One step more fails, and the failing signal is replayed on the model.

For `docs/limitations.md`:

> **Breakpoint proofs:** they assume clean lines and one controller. That a breakpoint picks the right byte is proved for every value but for one bus timing. A breakpoint on a read of device 0 at register 0 also stops other devices; I2C reserves that address.

> **`uart_rx` near its top rate:** with a divider just above 1 it takes less clock error. At DIV 1.086 a sender may be 0.24% fast. From DIV 2 to 4 the weakest divider takes 1.46%.

For `docs/verification.md`:

> [formal/breakpoints](../formal/breakpoints/breakpoints.md) searches all states of `i2c_break` between two I2C buses and proves which byte a breakpoint stops. Both proofs fail on the versions before FV-32 to FV-34, FV-36 and FV-47 to FV-49.

> [formal/timing](../formal/timing/receivers.md) gives the exact timing limits of the USB low-speed, CAN and UART receivers.

For `programs/uart_rx/README.md` and `docs/rates.md`, if the owner agrees: the 1% claim needs the dividers it holds for, and the -4.8% of `can_rx` should become -4.7%.
