# Proofs Beyond the Bounded Checks

The engine, timing, the three breakpoint programs, and the lane on streams of any length.

Every command runs from the repository root and ends with exit code 0 only if every check has the expected result. The other SymbiYosys tasks are in the other folders here, and [docs/verification.md](../docs/verification.md) lists them.

## Every Proof

The searches end when no new state is left, and the lane proofs use induction. None has a depth limit.

| Proof | Command | Time | Assumes |
|---|---|---|---|
| **The engine does what the instruction set says**, for all 2^32 words, from every state. 17 tasks | `cd formal/isa && sby -f isa.sby TASK` | 1 s to 2 min each | Lanes and memory are free inputs. Two listed differences (B-04, B-05). [Full list](isa/README.md) |
| **The engine of the searches below agrees with that**, also for unknown bits | `python3 formal/isa/cpp/agree.py` | 1.5 h, by hand | DIV 1.0, no wrap, no autopull. Not the three places where a search replaces the engine. [Full list](isa/cpp/README.md) |
| **10BASE-T receive:** no bit is lost up to 8.328 ns of jitter at 100 ppm | `python3 formal/timing/eth10_rx.py` | 2 s | No extra edges. Up to the line decoder, without the program behind it |
| **USB low-speed and CAN receive** on a lane, with their limits | `python3 formal/timing/lane_rx.py` | 16 s | Clean edges, a clock off by at most d, each edge at most J from its place. CAN: the receiver follows one sender, no arbitration |
| **UART receive** on an engine and on a lane, with its limits | `python3 formal/timing/uart_rx.py` | 20 s | The same. The host reads the FIFO in time |
| **`i2c_break` damages no bus** | `python3 formal/breakpoints/prove.py` | 25 s | One legal controller, legal devices, lines that change at once, SDA changes once while SCL is low. This run follows two bits of a byte |
| The same for all eight bits and standard mode | `... prove.py --long` | 15 min, 8 GB | The same |
| The same with a register position for each device (`wirebreak.positions`) | `... prove.py --long --positions` | 15 min, 8 GB | The same. Which byte stops is tested there, not proved |
| **A breakpoint stops the right I2C byte** | `python3 formal/breakpoints/which_byte.py` | 33 s | One bus timing. No breakpoint on a read of device 0 at register 0 |
| The same with four breakpoints at once | `... which_byte.py --long` | 2.5 min | The same |
| **Timing does not change which byte stops** | `python3 formal/breakpoints/order.py` | 35 s | As the first `i2c_break` proof. Two bits of a byte |
| The same for all eight bits and standard mode | `... order.py --long` | 15 min, 8 GB | The same. With this, the right byte stops at any timing |
| **`uart_break` receives every byte** into its ring | `python3 formal/serial/receiver.py` | 90 s | 8N1, clean edges, the clock limits in the table there |
| The same at 115,200 baud | `... receiver.py --long` | 16 min | The same, without moving edges |
| **`uart_break` sends every byte once**, in order, and the ring never overflows | `python3 formal/serial/ring.py` | 45 s | At most 16 bytes after "stop". The slot code comes from `serialbreak.py` |
| The same, with 60 random runs of the golden model | `... ring.py --long` | 5 min | The same |
| **`usb_break` loses no report and leaves no report endpoint out** | `python3 formal/usb/endpoints.py` | 1 min | Whole packets, no bus reset, reports of one byte. [Full list](usb/README.md#what-is-proved). Only IN requests on endpoint 0 |
| The same with SETUP or OUT requests | `... endpoints.py --long` | 12 min, 9 GB | The same, with any two of IN, SETUP and OUT in one run. Not all three |
| **The lane:** round trip of NRZ, NRZI, both Manchester codes and stuffing, and the CRC against its definition, for streams of any length. 12 tasks | `cd formal/lane && sby -f stream.sby TASK` | 2 to 26 s each | One command a clock, settings written once, a queue that does not run empty. [Full list](lane/README.md) |

The lane proofs need SymbiYosys and `formal/build/lane.v`, which `scripts/formal.sh` writes. That script and `scripts/check.sh` run them with the other formal tasks. The 37 tasks of this file and the 16 older ones of the lane took 7 minutes on 4 cores. The others need Python, `g++` and `z3-solver`. The [proofs](../.github/workflows/proofs.yaml) workflow runs them, and these tests:

| Tests: each proof must fail on old and planted faults | Time |
|---|---|
| `python3 -m pytest tools/tests -k timing`, 100 tests | 5 min |

Times are from a cloud machine with 4 cores and 15 GB.

Details: [timing/README.md](timing/README.md), [timing/receivers.md](timing/receivers.md), [breakpoints/breakpoints.md](breakpoints/breakpoints.md), [serial/README.md](serial/README.md), [usb/README.md](usb/README.md), [lane/README.md](lane/README.md).

## What Each Proof Found

| Proof | Found |
|---|---|
| The engine | Two harmless differences between chip and text (B-04, B-05), and a status bit that the golden model showed wrong (V-55) |
| The engine of the searches | A jump on an unknown `T` went one way only. No result changed |
| 10BASE-T receive | The margin report called settings from 2.000 to 2.496 good that lose frames |
| USB, CAN and UART receive | Two limits in the documentation were too good, see below |
| `i2c_break` | A breakpoint on address byte 1 also stops other devices. The GDB bridge refuses it now |
| The right byte at any timing | No fault in the program. The older proof left one case out, a read that breaks off after an ACK. It is in now and holds |
| `uart_break` | No fault. The limits in its README hold. The first version of this proof had six gaps, which a second session found with random changes to the program. They are closed |
| `usb_break` | **FV-59.** If the computer asked for one endpoint twice as often as for the other, and the device always had a report on the first, the second one never got a turn. Tests had missed it. The program is repaired and the search closes |
| The lane | No fault |

## What the Proofs Corrected

The pages on the left now say what the proof says, and the GDB bridge refuses the breakpoint in the last row.

| Claim in the repository | What the proof says | Which is right |
|---|---|---|
| `programs/uart_rx/README.md`: dividers from 1 to 4.9 were tested with senders 1% fast | At DIV 1.059 a sender may be 0.29% fast, at DIV 1.086 only 0.24% | The proof. On the full model a steady sender 0.5% fast spoils 2 of 300 zero bytes |
| `docs/rates.md`: `can_rx` passes at -4.8% | The limit is -4.76% | The proof. At -4.8%, 48 of 150 random frames of 60 bits lose bits on the model |
| `programs/i2c_break/README.md`: without a pointer of its own, no register breakpoint stops a device | One does: a read of device 0 at register 0 | The proof. `S 91 55* P` on the model. I2C has no device there |

## Not Done

- **`usb_break` with IN, SETUP and OUT requests in one run** needs more than 15 GB. Any two of the three are done. A control transfer that moves data uses all three. Damaged packets, bus resets, the data toggle and long reports are not in the model.
- **`uart_break` at 115,200 baud with moving edges** needs more than 15 GB too.
- **24 of the 45 older formal tasks are bounded as before.** For the 14 of them on the lane there is now a proof without a bound. The 9 on the engine now have one too: `formal/isa`. The exact MISO bits of the host SPI have none.
- **The lane with a sender on another clock**, inverted lines and the mirrored `IN crc` are not in the new proofs.
- **`--long` of `lane_rx.py` and `uart_rx.py`** was stopped after 14 minutes without a result. Their short runs pass, and no result depends on it.
