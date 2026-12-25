# Proofs Without RTL Tools

Four receivers and the three breakpoint programs. The SymbiYosys tasks on the RTL are in the other folders here. Every command runs from the repository root, needs no RTL tools, and ends with exit code 0 only if every check passes.

## Commands, Times, Assumptions

| Proof | Command | Time | Assumes |
|---|---|---|---|
| USB low-speed and CAN receive on a lane | `python3 formal/timing/lane_rx.py` | 16 s | Clean edges, a clock off by at most d, each edge at most J from its place. CAN: the receiver follows one sender, no arbitration |
| UART receive, on an engine and on a lane | `python3 formal/timing/uart_rx.py` | 20 s | The same. The host reads the FIFO in time |
| `i2c_break` damages no bus | `python3 formal/breakpoints/prove.py` | 25 s | One legal controller, legal devices, lines that change at once, SDA changes once while SCL is low. The short run follows two bits of a byte |
| The same for all eight bits and standard-mode devices | `python3 formal/breakpoints/prove.py --long` | 15 min | The same. About 8 GB of memory |
| A breakpoint stops the right byte | `python3 formal/breakpoints/which_byte.py` | 33 s | One fixed bus timing. No breakpoint on a read of device 0 at register 0 |
| Four breakpoints at once | `python3 formal/breakpoints/which_byte.py --long` | 2.5 min | The same |
| The right byte at every bus timing | `python3 formal/breakpoints/order.py` | 35 s, `--long` 15 min | As the first row of `i2c_break` |
| `uart_break`, the receiving engine | `python3 formal/serial/receiver.py` | 90 s | Clean edges, a clock off by at most d. `--long` adds 115,200 baud |
| `uart_break`, the sending engine and the ring | `python3 formal/serial/ring.py` | 40 s | The sender starts at most 16 bytes after "stop" |
| `usb_break`, two report endpoints | `python3 formal/usb/endpoints.py` | 70 s, `--long` 4 min | No control transfer under way, no bus reset, packets whole or missing |
| Tests of part A | `python3 -m pytest tools/tests/test_timing_lane_rx.py tools/tests/test_timing_uart_rx.py` | 37 s | |
| Tests of part B, with the old faults | `python3 -m pytest tools/tests -k "timing and not rx"` | 5 min | |

Times are from a cloud machine with 4 cores. Part A needs Python only. Part B needs `g++` and `z3-solver`; its tests skip without them, so they count in the [proofs](../.github/workflows/proofs.yaml) workflow, which installs both. It runs every command of this table.

Details: [timing/receivers.md](timing/receivers.md) and [breakpoints/breakpoints.md](breakpoints/breakpoints.md).

## What the Proofs Corrected

The pages on the left now say what the proof says, and the GDB bridge refuses the breakpoint in the last row.

| Claim in the repository | What the proof says | Which is right |
|---|---|---|
| `programs/uart_rx/README.md`: dividers from 1 to 4.9 were tested with senders 1% fast | At DIV 1.059 a sender may be 0.29% fast, at DIV 1.086 only 0.24% | The proof. On the full model a steady sender 0.5% fast spoils 2 of 300 zero bytes |
| `docs/rates.md`: `can_rx` passes at -4.8% | The limit is -4.76% | The proof. At -4.8%, 48 of 150 random frames of 60 bits lose bits on the model |
| `programs/i2c_break/README.md`: without a pointer of its own, no register breakpoint stops a device | One does: a read of device 0 at register 0 | The proof. `S 91 55* P` on the model. I2C has no device there |

## Not Done

- **The lane** is proved for streams of any length, in [lane](lane/README.md). A sender with another clock is not part of that. 24 other tasks are still bounded.
- **USB control transfers** through `usb_break`. That search did not finish.
- **`--long` of the two part A programs** was stopped after 14 minutes without a result. Their short runs pass, and no result depends on it.
