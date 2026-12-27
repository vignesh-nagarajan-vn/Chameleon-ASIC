# The Serial Breakpoint Program, Proved

`uart_break` sits in a serial line. The statement is in [statement.md](statement.md). It was committed before the program was opened (`49c42f4`). All eight points hold, with the assumptions below. No fault was found.

| Command | Time | Shows |
|---|---|---|
| `python3 formal/serial/receiver.py` | 70 s | Every byte that comes in goes to the next place of the ring |
| `python3 formal/serial/receiver.py --long` | 14 min | The same at the 115,200 baud of the demo |
| `python3 formal/serial/ring.py` | 40 s | Every byte in the ring goes out once, and the ring never overflows |
| `python3 formal/serial/ring.py --long` | 8 min | The same, compared with 60 random runs of the golden model |
| `python3 -m pytest tools/tests/test_timing_serial.py` | 25 s | The proofs fail on two old faults and on 19 planted ones |

## The Theorem

A sender sends 8N1 bytes, any bytes, with any pauses. Its clock is off by no more than the table says. After the chip says stop, it starts at most 16 more bytes. The host may stop any byte for any time. Then every byte that comes in goes out once, in order, and unchanged unless the host changed it. Each bit is 32 ticks long and each stop bit is at least that. At most 63 bytes wait.

**Assumed:**

- Clean edges, and stop bits of at least one bit. Edges that move are in the third table.
- The code in the breakpoint slots comes from `serialbreak.py`: each slot has four instructions of one tick, with jumps only forward.
- The host writes 0 to `hold` only after the interrupt. It changes only bytes that wait, and only at a stop.
- The two engines run from the start with the configuration of `serialbreak.configs`.

## How the Two Parts Fit

1. **Receiving engine** ([receiver.py](receiver.py)). The method of [the other receivers](../timing/README.md): the program on the golden model's engine, against every sender, until nothing new can be reached. It writes the byte into the ring first and then counts it in `head`, 73 ticks after the start bit.
2. **Sending engine** ([ring.cpp](ring.cpp), [ring.py](ring.py)). All 1.4 million states of the program between a sender, a receiver and a host that do anything at any time. Every instruction takes a fixed number of ticks, so this holds for every divider.
3. **Between them.** The second part assumes that at most one byte arrives between two looks at `head`. The search finds that these are at most 78 ticks apart. Two bytes are at least 308 ticks apart, by the first part.
4. **The places.** The search counts places from `tail`. That the program does the same at all 64 places and with all 64 distances is checked one by one.

## Results

| Baud | Bits longer, up to | Bits shorter, up to | |
|---|---|---|---|
| 468,750 | 6.25% | 3.75% | Proved, and 0.01% more fails on the golden model |
| 460,800 | 5.98% | 3.71% | The same |
| 115,200 | 6.17% | 3.74% | Proved with `--long`, and 0.01% more fails on the golden model |
| 9,600 to 230,400 | 6.17% or more | 3.74% or more | By hand, with the formula that the search confirms above |

A sender that is a little too fast fails late: at 468,750 baud and 3.76% it takes 38 bytes back to back. A test with a few bytes does not see it.

| Baud | Clock off by | Every edge may move by |
|---|---|---|
| 468,750 | 0 | 400.0 ns |
| 468,750 | 2% | 208.0 ns |
| 460,800 | 0 | 373.6 ns |
| 460,800 | 2% | 203.6 ns |
| 115,200 | any | Not done. The search needs more than 15 GB |

| Question | Answer |
|---|---|
| How many bytes after "stop"? | 16 are proved, for bytes that come up to four times too fast. With a real sender, 3.7% fast, 18 come through and the 19th destroys the ring |
| How soon does a byte leave that nothing holds? | Within 71 ticks, 2.2 bits |
| How soon does the chip say "go" again? | Within 38 ticks, 1.2 bits, of 20 free places |
| How late may a breakpoint be set? | The last look is at most 26 ticks, 0.8 bit, before the start bit |
| How late may the receiver say stop? | 11 ticks, 0.3 bit, before a start bit. After that one more byte comes |
| Which noise is ignored? | A low pulse of up to 0.500 bit, if the next falling edge comes 0.625 bit or more after it began. The README says half a bit and about 0.65 |

## The Proofs Can Fail

- **FV-35**, the noise pulse that became a byte: the version before `135dcd7` fails in `receiver.py`.
- **FV-50**, the breakpoint that came too late while the receiver held the line: the version before `d65613f` fails in `ring.py`.
- **Planted:** three faults in the receiving engine and 16 in the sending engine. Each fails with the reason that it should.
- **Random changes:** a second session flipped single bits of the assembled program, 924 times. Twelve of the changes that did harm passed the first version of these proofs. They showed six gaps, now closed: the byte before was not checked, a counter stopped below its limit, the output drivers and the level at the start were taken for granted, noise could move the place in the ring, "go" after "stop" had no time limit, and the 64 places were compared without a stop. The program had none of these faults.
- **Nothing is left out:** every instruction of the sending engine runs in the search.
- **The search is the model:** each tick of random runs of the golden model, with both engines and real breakpoints, is a step of the search.

One slip on the way: my formula by hand was one tick short. It allowed 4.17% where the limit is 3.75%. The search disagreed, and the golden model agreed with the search.

## Not Covered

- Edges of a real cable, and a line that is cut in the middle of a byte.
- A breakpoint that the host has written half. It can stop at a byte that nobody asked for, but it cannot lose one.
- Whether the slots compare correctly. The proof shows that they see the byte before and the byte itself.
- The RTL as a whole. The engine of this search is proved to agree with the RTL's engine block ([formal/isa](../isa/cpp/README.md)), but only outside the buffer (`ring_at`). Lockstep compares the rest with the golden model.
