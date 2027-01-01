# Verification in Detail

Who checked what, how much, and what each check found. The short version is section 5 of the [write-up](writeup.md). [evidence.md](evidence.md) has the CI run behind each number.

![Verification flow: one specification, two agents, lockstep between RTL and model, rulings back into the specification, and the checks on RTL and layout](images/verification.svg)

## Six Faults, and Which Check Found Them

No layer found all of them. That is the reason for having so many. Each fault has a number in [ai-log.md](ai-log.md) or [firmware-verification.md](firmware-verification.md).

| Fault | Found by | Why the others had missed it |
|---|---|---|
| **B-02, in the RTL.** After two `lane crc emit` in a row the second checksum was wrong | The model, at clock 1042 of a random run | No test sent two in a row. It had been there since v1.3 |
| **V-44, in the model.** A stalled instruction is fetched again, so an `ST` written over it runs at once | A formal check of the RTL | The model had assumed otherwise, and so had its tests |
| **V-49 to V-52, in the model.** Corners that the specification had left open, such as clock recovery while receive is off | Longer random runs: 32 programs of 5,000 clocks | The short run passed. Each fix exposed the next one |
| **B-01, in the RTL.** USB receive lost one word in each burst | A protocol test | The fault was in the host interface, outside the block that is compared with the model |
| **B-03, in the RTL.** Eight reserved addresses read a status register instead of 0 | A proof ([explainer 16](explainers/16-the-shell-proof.md)) | A test had read one of them while that register was 0. The fault is harmless and stays in the chip (D-42) |
| **FV-05, in firmware.** The answer to an ARP request went to the Ethernet sender, not to the address inside the request | A second reader with the standard ([explainer 17](explainers/17-the-second-reader.md)) | A real Linux kernel had accepted it. On an ordinary host the two are the same |

## Is the Engine Right?

| Check | What it compares | Result |
|---|---|---|
| Expect tests | Every opcode, condition, wait, timeout, stall and lane mode | 107 tests in `hw/test/` |
| Lockstep | The RTL against a model whose author never read it, every output on every clock | 184.3 million clocks in 288 runs, no mismatch left. They are 92.2 million random clocks, run once without and once with the lanes. The last one found was on 2026-12-25, a fault of the model. New seeds every night (`test/lockstep/`) |
| Engine proof | The RTL against the instruction set, written down a second time before the RTL was opened | All 2^32 instruction words, from every state, with no limit on time. It found B-04 and B-05, both harmless ([explainer 25](explainers/25-the-engine-proof.md)) |
| Lane proof | One lane into itself: any number of bits, bit length, stuff length, CRC width and polynomial | Every bit comes back once, in order, with the right CRC ([formal/lane](../formal/lane/README.md)) |

The engine proof takes the lanes and the memory as free inputs. The model itself has hundreds of tests in `tools/tests/`.

## Is the Rest of the Chip Right?

| Check | What it compares | Result |
|---|---|---|
| Proofs of the blocks | FIFO, crossbar, host SPI, and all of the chip outside the engine core, against the [host interface](host-interface.md) | Part of 30 unbounded proofs and 24 bounded checks (`formal/`) |
| Chip tests | The whole chip through its pins, with a model of the SRAM and a host in Python | 837 of 837. They reach every line of the RTL |
| SystemVerilog testbench | Three protocols at once, with the rules of each bus as assertions | 2,000 random rounds, and 18 of 18 planted faults noticed ([testbench](../testbench/README.md)) |
| The chip in the browser | The JavaScript of the website against Hardcaml's own simulator | 706,476 clocks, no mismatch ([playground](../playground/README.md)) |

Of the 837, 450 come from the authors of the programs and 387 from second readers. Fifteen longer tests run on demand.

A bounded check says nothing past its depth. The FIFO, the crossbar and the host SPI are proved for all time, with two exceptions. The exact MISO bits are checked to 450 clocks. And input filters may change their length only right after a reset, because the specification does not say what a filter does in the middle of a count.

## Do the Protocols Work?

| Check | Who judges | Result |
|---|---|---|
| Decoders | sigrok reads the pins | In 280 of the chip tests ([protocols](protocols.md)). Counted on 2026-12-27, by logging every call of a decoder |
| Real software | Linux (USB, I2C, network), OpenOCD, GDB | [The digital bench](bench.md) |
| Second judges | Linux's infrared decoders, pymodbus, python-dali, rtl_433, multimon-ng | 11 protocols, on demand ([second-judges.md](second-judges.md)) |
| [Recordings of real devices](recordings.md) | sigrok reads the same recording | 416 recordings for 31 programs. sigrok hears a message in 407, and in 373 of these the chip hears every one. Six programs failed at first and are fixed |
| Second readers | Mostly a session with the standard, but without the program or its test. Some faults came from data sheets, other judges, recordings and slow wires | 85 faults, 83 fixed ([all of them](firmware-verification.md)) |
| Real rate | sigrok, with the divider that a user would set | All 23 slow protocols of the sealed list, one message each ([real-rate.md](real-rate.md)) |
| More seeds | The random tests of 31 sealed protocols, again | 1,704 passed. 2 failed, both from one fault ([seed-runs.md](seed-runs.md)) |
| [Who can make it late](../formal/ontime/README.md) | A script follows every path of a program, a checker from another author accepts its certificate, and every predicted deadline is then tried | 160 of 161 programs followed completely. Of 902 deadlines pushed first, 780 are right to the clock on the model, 56 hold with room to spare, 66 were not measured, none is wrong. The first run called 14 wrong, and the measurement was at fault. On the RTL, 63 of 66 are right to the clock, and the other 3 hold |
| Timing proofs | The receivers of 10BASE-T, USB, CAN and UART, against any movement of the edges | The exact limit of each ([receivers](../formal/timing/receivers.md)) |

The judge can be wrong too. For seven of sigrok's decoders, [decoder-faults.md](decoder-faults.md) shows it from the documents of the parts.

## Is a Breakpoint Safe on a Live Bus?

| Bus | Searched | Result |
|---|---|---|
| I2C | Every legal controller and device around the words of `i2c_break` | The bus is never damaged, and the right byte stops ([proofs](../formal/breakpoints/breakpoints.md)) |
| Serial line | Any sender around `uart_break` | No byte is lost, added or stopped too late ([formal/serial](../formal/serial/README.md)) |
| USB low speed | Any computer and device around `usb_break` | No report is lost. Damaged packets, bus resets and whole control transfers are left out ([formal/usb](../formal/usb/README.md)) |

All of this is on clean wires. For slow edges, noise and spikes there are trials instead of proofs ([bad-wires.md](bad-wires.md)). One run has no model of mine on the bus: Linux's own I2C driver at one end and the monitor of a QEMU graphics card at the other.

## Is the Layout the Design?

| Check | Result |
|---|---|
| Yosys EQY, routed netlist against RTL | Equivalent. All 4,414 state bits match, with the SRAM as a black box |
| Chip tests on the netlist | 215 of 215 |
| The same with the delays of the slow corner | 107 of 107, in the newest run. The longest tests are left out ([netlist-checks.md](netlist-checks.md)) |

## Would the Checks Notice?

A test that passes means little if it could not have failed. So scripts change one operator or one instruction at a time, and the checks have to notice.

| What is broken | Judge | Noticed |
|---|---|---|
| Engine core with both lanes | Lockstep | 148 of 150. A proof shows that the other 2 change nothing ([mutation-core.md](mutation-core.md)) |
| Engine block | The engine proof | 155 of 160. The other 5 change nothing that a program can see ([formal/isa](../formal/isa/README.md)) |
| Every operator outside the core | Chip tests | 522 of 527. A host that keeps to the specification cannot see the other 5 ([mutation-chip.md](mutation-chip.md)). I ran all 527 again on 2027-01-01, with the tests of today: the same 522 are noticed and the same 5 are not ([run](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/53136041702)) |
| The same 527 | The proof of that part | 527 of 527 |
| One instruction in 66 programs | The two tests of the protocol | 247 of 330, and 64 have no effect. Of the rest, 18 were closed with new tests ([mutation-firmware.md](mutation-firmware.md)) |

The first rounds were worse, and that was their use. No lockstep test had ever overflowed a FIFO. Lane 1 had never sent a CRC. In 28 of 150 cases nobody noticed. Outside the core, a write to one register could change another, and no test looked at the other one. The proof that found B-03 came from that gap.

## What Is Not Independent

- **The first tests** of the protocol programs, the crossbar and the lanes come from sessions that had read the RTL. The register map in the proof of B-03 does too.
- **The device in a test** often has the same author as the program. That is why a second session tested every program in `programs/` again.
- **Two early protocols have no usable sigrok decoder.** WS2812 is judged by the timing in its data sheet. 10BASE-T is judged by zlib, scapy and a decoder written from IEEE 802.3, and by Linux.
- **Every agent is the same kind of model.** Two of them can misread a sentence in the same way.
