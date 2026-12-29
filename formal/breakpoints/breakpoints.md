# Proofs for the I2C Breakpoints

`programs/i2c_break` sits in the middle of an I2C bus. These programs prove that it does not damage the bus and that a breakpoint stops the right byte, at any timing. All run the assembled words of the program.

## Results

**1. The bus is safe** ([prove.py](prove.py)). *Whatever a legal controller and a legal device do, and whenever breakpoints stop the bus, both sides get the same bytes and answers in the same order, none is lost or added, the chip's own timing keeps the limits of I2C, and the chip never gets stuck.* While a breakpoint holds, both clocks stay low until the host lets go, and only the stopped byte can change.

**2. The right byte stops** ([which_byte.py](which_byte.py)). *A breakpoint stops exactly the byte that the README describes, for every address, pointer, register, index and data byte.* There is one exception: [address byte 1](#address-byte-1).

**3. Timing does not matter for result 2** ([order.py](order.py)). *The order in which the program reads, writes and tests its data words depends only on what happens on the buses and on the values, never on how long anything took.* [How this joins the two](#the-right-byte-at-any-timing).

**Together:** for every legal controller and device, at every timing in the list below, the bus is safe and a breakpoint stops exactly the byte that the README describes.

The searches have no depth limit. They end when no new state is left.

## Run Them

| Command | Does | Time |
|---|---|---|
| `python3 formal/breakpoints/prove.py` | Result 1 in fast mode for two of the eight bits of a byte, the old faults, and the comparison with the golden model | 25 s |
| `python3 formal/breakpoints/prove.py --long` | Result 1 for all eight bits, in fast mode and with standard-mode devices | 15 min |
| `python3 formal/breakpoints/prove.py --long --positions` | The same with a [position for each device](#a-position-for-each-device) | 15 min |
| `python3 formal/breakpoints/which_byte.py` | Result 2 for each kind of breakpoint | 33 s |
| `python3 formal/breakpoints/which_byte.py --long` | The same with four breakpoints at once, two of each kind | 2.5 min |
| `python3 formal/breakpoints/order.py` | Result 3 in fast mode for two of the eight bits, and random runs of the golden model | 35 s |
| `python3 formal/breakpoints/order.py --long` | Result 3 for all eight bits, in fast mode and with standard-mode devices | 15 min |
| `python3 -m pytest tools/tests/test_timing_breakpoints.py` | The tests, with all seven old faults | 65 s |
| `python3 -m pytest tools/tests/test_timing_order.py` | Faults that only some timings show | 50 s |

Times are from a cloud machine with 4 cores. The programs need `g++` and `z3-solver`. The standard-mode searches need about 8 GB of memory and run one at a time.

## What Result 1 Assumes

- **One controller.** START, address, data and STOP as in [NXP UM10204](https://www.pololu.com/file/0J435/UM10204.pdf) rev. 7. It may break off with a START or a STOP in any clock, also in the middle of a byte. Every wait has the minimum of fast mode and no maximum, which includes every slower controller.
- **One device at a time answers.** It acknowledges or not, sends any data, changes SDA at any time up to tVD;DAT, and may hold SCL for any time.
- **Each side changes SDA at most once while SCL is low.**
- **Lines change at once.** There are no slow edges and no noise. Time goes in steps of 66.7 ns, the rate at which the engine looks at its pins.
- **Two settings:** `halfbit` 20 with fast-mode devices, and `halfbit` 75 with standard-mode devices. The glitch filter is at 8 clocks. Fast mode was also searched without the filter.
- **The code in the breakpoint slots** may take any time and may pick any byte. It must leave the pins alone and end at the next slot or at `hit`, as the README asks. A slot that the host has written only in part is not covered.
- **The host** changes the byte only during a stop, and reads the trace in time or loses words.

One bit of each byte is followed with its value. The others are unknown as soon as they are stored, and a branch on an unknown bit goes both ways. So each of the eight searches holds for all data, and the eight together cover a byte.

## What Result 2 Assumes

- **One fixed timing of the bus.** Result 3 carries it over to every timing of result 1.
- **The limits in the program's README:** one pointer, the last one sent to any device; a refused byte counts; 256 registers.
- **The index counts to 65,535 and starts again**, in the program and in the statement.
- **No breakpoint on a read of device 0 at register 0**, see below.

It is an induction over bytes. From each of the places between two bytes, with any values that fit an invariant, every next event runs once on formulas.

## The Right Byte at Any Timing

Result 1 runs every timing but does not know the register. Result 2 knows the register but runs one timing. The link is that timing cannot change what the program does with its data.

1. **The data instructions.** `order.py` finds them in the assembled words. They are every store to a data word, every branch on a position word, and every instruction whose result one of these uses, back to a load, a constant or the pins. There are 56, and the breakpoint slots count as one more.
2. **The order.** `which_byte.py` writes down which of them complete after each event: START, STOP, address byte, byte, ACK or NACK. That gives an automaton with 113 states. In each state one instruction comes next, or an event, or a branch on a data word decides. Both kinds of breakpoint give the same automaton.
3. **Every timing.** The search of `prove.py` runs next to the automaton. After every slot the program has to be where the automaton says. The search also checks that the bytes stored as address and pointer are the bytes that the controller sent.

It closes for all eight bits, in fast mode and with standard-mode devices, with up to 89.8 million states. All 113 states are reached. So for the same events and values the same instructions run on the same operands, and the program picks the byte that result 2 proves.

**One exception, and why it is sound.** The search does not know the data, so after a branch on a data word it also tries ways that no value allows. Where `which_byte.py` rules out such a way for every value, the search drops it. Up to that branch the program did the same with the same values, so it goes the same way. This is used after one branch only, `jmp !c, counted`, which asks whether the pointer belongs to the device. In 200,000 random slots with real values it was never needed.

**What it assumes** is what results 1 and 2 assume, but for the fixed timing. A breakpoint that the host changes in the middle of a transfer is not covered.

**It can fail.** Two faults were planted that only a quick START shows. Both pass `which_byte.py` and fail here, and so does the old version with FV-49.

**It found a gap in result 2.** Until this step `which_byte.py` never broke off a read with a START or STOP after a byte that the controller had acknowledged. Its controller held SDA low there. The two orders did not agree, and that showed it. The case is in now, and the proof still closes.

## A Position for Each Device

`wirebreak.positions` adds 32 instructions and a table of 128 words to the program. **Result 1 holds for that program too.** The search does not know what is in the table: every load from it gives 32 unknown bits. It does check the place. A load or store outside the 128 words ends the search with an error, and a planted fault, an address that is not shifted, gives that error.

**Results 2 and 3 were not extended.** They are about the program with one pointer. That the right byte stops with the table rests on a [chip test](../../test/test_i2c_break_chip.py) and on [1,000 bytes on real boards](../../fpga/acorn/README.md#the-second-run).

## Address Byte 1

**This is a real fault of the program with its host module, and it has no effect on a legal use.** It is not a limit of the proof, and nothing about it is unfinished.

The program writes address byte 1 for "this device has no pointer of its own", and uses register 0 with it. The comment in the program says that this matches no breakpoint. It does match one: `breakpoint(program, 0, device=0, register=0, read=True)`. With that breakpoint armed, the shortest trace is the first transfer after the start:

```text
S 91 55* P        a read of device 0x48; the star is the stop
```

The README says: "When another device is read before it got a pointer of its own, no register breakpoint stops there." So no stop is right. The golden model shows the stop as well, for both kinds of breakpoint. It was not run on the RTL. The bus itself is not harmed: result 1 covers a stop at any byte.

I2C has no device to put such a breakpoint on. 0x01 is the START byte, and no device may acknowledge it (UM10204, 3.1.12 and 3.1.15). With every other breakpoint the proof closes, also for device 0 at registers 1 to 255. The GDB bridge (`exists` in `demos/breakpoints/bench.py`) refuses a breakpoint on a read of device 0. `tools/chameleon/wirebreak.py` and the program were left as they are.

## The Proofs Can Fail

Tests had found seven faults in this program (FV-32 to FV-34, FV-36 and FV-47 to FV-49 in [firmware-verification.md](../../docs/firmware-verification.md)). [old/](old) has the program as it was before each fix. **The proofs fail on all seven.** Each failure gives a trace, and the golden model shows the same wrong behavior. A star is a stop, S and P are START and STOP.

| Fault | Program before | What the proof finds |
|---|---|---|
| FV-32 | `75a9e49` | `S 02 00 00 P S 03 00 P`: register 1 of device 1 is read and does not stop |
| FV-33 | `75a9e49` | `S 00 00 P S ff 00* P`: the pointer of device 0 counts for device 127 |
| FV-34 | `75a9e49` | `S 80 ff 00 P S 81 00 P`: the device goes on from 0xFF to 0, and register 0 does not stop |
| FV-36 | `75a9e49` | `S 40 ff P S 41 00 00* P`: a read of device 32 stops at a breakpoint for a write to 33 |
| FV-47 | `5479b8b` | `S 4a ff 00 P S 45 00* P`: the pointer 0xFF is taken for an address byte |
| FV-48 | `30d0827` | Address with ACK, then a STOP instead of the first byte: the chip holds SDA low and the STOP is lost |
| FV-49 | `89e6339` | Address with NACK, then a START in the ninth clock: the program misses it and sends a clock too many |

How much of this was found without help:

- **All seven were known to the author of the proofs.** The rules of the bus were committed (`a21ab93`) before the program was opened. The statement about the right byte was written after the list of faults had been read.
- **FV-49 hides FV-48** in the first search, because it comes earlier. `break_ninth=0` leaves its trigger out, and then FV-48 appears. `which_byte.py` also finds FV-48 by itself, as "loses the bus".
- **The five others** came out of `which_byte.py` without a hint, in runs of 5 to 8 seconds.

The rules of the bus changed after `a21ab93` in these points. A START that follows another START with no byte between them may be merged. A repeated START may be left out if a STOP follows it before any address. A set-up time was counted one step too long. The device got its own timing. Each side now changes SDA once in a low phase.

**Random damage.** The session that merged these proofs changed one random bit of the program, 48 times. The short runs of the two proofs reject 23 of the 48, and standard-mode devices reject one more. The other 24 pass. Read one by one, 23 of them change a field that the instruction ignores, a delay of a few clocks, or a condition that always holds at that place. The last one drops a clock pulse before a repeated START inside a byte; it was tried with fast-mode devices only.

The same was done again with 160 changes. The bus proof rejects 59 and `which_byte.py` another 12. Two jump out of the program, and there the search did not end. Of the 86 others, 85 change nothing that matters. One skips a half-bit delay before a repeated START. It passes with fast-mode devices, and with standard-mode devices the search broke no rule in 40 million states but did not finish.

More guards against a proof that says nothing:

- A search that never sent a START, a STOP, a refused byte, a read, a write or a stop, or never ran some instruction of the program, counts as a failure. This caught a real mistake during the work: a controller that never got to its first clock.
- The search engine in C++ and the formulas in Python are compared with the golden model, register by register, on random buses.
- The same random runs compare the search engine with itself, once with every bit known and once with unknown bits. **Until 2026-12-28 this second comparison did nothing:** by a mistake both sides knew every bit. The mistake came out when the table was added. Repaired, the comparison finds no difference, and the proofs did not depend on it.
- The engine alone has more: a proof that it leaves out nothing that the RTL's engine can do, for every instruction word ([formal/isa/cpp](../isa/cpp/README.md), [explainer 25](../../docs/explainers/25-the-engine-proof.md)). It found one jump on an unknown `T` that went one way only. With the repair `prove.py` visits as many states as before. The buses, the delay of the pins and the filter have only the comparison.
- Dead registers become unknown and not zero, so a mistake in [liveness.py](liveness.py) can add behavior but cannot hide any.
- A visited state is kept as a 128-bit fingerprint. The chance that two of 10^8 states share one is about 10^-23.
