# A Second Judge, Built as Hardware

The chip learned 927 of 1,000 random protocols. The judge that says so was written in the same session as the compiler. This folder is a second judge, written by a session that had seen neither. From the data sheet of a protocol, a Hardcaml generator builds two circuits that speak only that protocol: a receiver and a sender. All 927 pass here too. Then a [second public number](second-number/README.md) invented 1,000 more, and of those 938 run.

Everything here is simulation. The short version is in [explainer 26](../docs/explainers/26-a-judge-made-of-circuits.md).

## 1. What Was Read Before Writing It

| Read | Not opened until the generator was committed |
|---|---|
| Sections 1 and 7 of [docs/random-protocols/README.md](../docs/random-protocols/README.md), `example.json`, `beacon.json` | The other sections, `results.json`, `round.py` |
| `sheet.py`, `draw.py` in `tools/chameleon/protogen/` | `compiler.py`, `wire.py`, `bench.py`, `bench.cpp`, `known.py`, `translate.py`, `known_pairs.py`, the pages of the playground |

The branch `judge-first` keeps the first version of the generator with its dates.

## 2. How Every Item of a Data Sheet Is Read

| Item | Reading | Where it comes from |
|---|---|---|
| Rate | One chip lasts 1 / `chip_rate` seconds. A circuit samples the line 16 times a chip with a clock of its own | Text |
| Idle, gap | The line rests at `idle`. A sender leaves at least `gap` chips after a frame | Text |
| Head | A sender sends all of it. A receiver compares the last `mark` chips, with idle chips in front if the head is shorter | `mark()` |
| When to look for a mark | Only after 12 chips of idle line. No frame holds the line still for more than 10 chips, and a gap has at least 20 | **Q1** |
| Line code | `table[state][value]` gives chips and the next state. The first bit on the wire is the highest bit of the value. Any other chip sequence is an error | Text |
| First state | The last chip of the head for a code with `level`, else 0 | `start_state()` |
| Stuffing | After `n` equal bits of the kind, one opposite bit. The last chip of the head, read as a bit, is the first bit of the count. A stuffed bit is the first bit of the next count | `head_bit()`, `longest_run()` |
| Stuffing at the end | If the last bits of a frame make the count full, the stuffed bit is still sent | **Q2** |
| Bits around a unit | `before`, the data, the parity bit, `after`, for every unit of every field | `longest_run()` |
| Parity | Over the data bits of the unit. Even: data and parity together have an even number of ones | **Q3** |
| Bit order | `msb`: the highest bit of the field is first on the wire. A field longer than 16 bits is cut only for the bits around units, so its order runs over the whole field | `split()` |
| Constant | A receiver refuses another value | Text |
| Length | Units of payload + `add`. A receiver refuses a number of units below 1 or above `max` | Text |
| CRC | A register of `bits` bits, shifted to the left. Input bits in the order of the wire, without stuffed bits and bits around units. `poly` without its highest term. The value is the register XOR `xorout`, sent in the order of the field | **Q4** |
| Sum, XOR | Over the values of the units, from field `start` to the field before the check. Longer units lose their high bits. Then XOR `xorout` | **Q5** |
| Whitening | An LFSR in the same form as the CRC register, with no input: the highest bit goes out and is XORed with a payload bit, then the register shifts left and takes `poly` if that bit was 1. It starts from `seed` in every frame and runs on through all units | **Q6** |
| Check and whitening | The check is over the payload before whitening | **Q7** |

## 3. Questions That the Text Leaves Open

Each has a name in [reading.ml](src/reading.ml), with the first answer as the default. They were answered before the first judge was opened.

| | Question | First answer | Why |
|---|---|---|---|
| Q1 | May a receiver look for a mark right after a frame? | No, only after idle line | The end of a frame followed by idle line can contain the mark of some sheets, and `check()` promises only that the mark is not found early after idle line |
| Q2 | Is a stuffed bit sent after the last bit of a frame? | Yes | The rule names no exception. USB does it too |
| Q3 | Does the parity cover the bits around the unit? | No | A UART does not |
| Q4 | Which bit goes into the CRC first? | The first on the wire | It is what the word CRC means for a serial line |
| Q5 | What happens to a unit that is longer than the sum or the XOR? | Its high bits are dropped | Arithmetic modulo 2^bits. Folding is the other choice |
| Q6 | Which kind of LFSR, and which bit goes out? | Galois, shifted left, highest bit out | `poly` is always odd, as for the CRC, and the sheet prints both alike |
| Q7 | Is the check over the plain or the whitened payload? | Plain | In Bluetooth LE and in the radio chip CC1101 the CRC comes first and the whitening after it |
| Q8 | Is a parity bit over the plain or the whitened unit? | Whitened | It belongs to the unit on the wire, like a start bit. A UART adds it last |

## 4. The Circuits

- **Receiver** ([receiver.ml](src/receiver.ml)): two flops bring the line into its clock, every edge sets the phase again, and a chip is read in its middle. Then a comparator for the mark, the line code as a small state machine, the count of equal bits, a counter for the place in the frame, and the check. It gives out values, `ok`, and the name of what was wrong.
- **Sender** ([sender.ml](src/sender.ml)): one clock is one chip.
- **Definition** ([definition.ml](src/definition.ml)): the same reading as plain software, with the CRC as long division. The circuits are tested against it.

The clock of a receiver is 16 times the chip rate, and not exactly: the tests run it 1 % slow and fast, with every edge moved by up to 0.1 chip.

## 5. Checks Before It Met the Chip

```bash
cd judge && dune build --root . && dune test --root .
python3 sheets.py beacon > /tmp/sheets && _build/default/bin/selfcheck.exe 3 < /tmp/sheets
_build/default/bin/selfcheck.exe 12 faults < /tmp/sheets
_build/default/bin/prove.exe < /tmp/sheets
```

| Check | Result |
|---|---|
| Circuits against the definition, 1,000 sheets, 3 random frames each | 1,000 senders and 1,000 receivers agree |
| Receiver built from a sheet with one wrong detail, 12 kinds of detail | 1,000 of 1,000 noticed within 12 frames |
| CRC circuit is long division, for every state and input, by SAT (`hardcaml_verify`) | 618 of 618 drawn CRCs, 29 widths |
| Definition against published CRC values and frames worked out by hand | [test_definition.ml](test/test_definition.ml) |

What this does not show: that the reading is the one the author of the sheets had in mind. The circuits and the definition share it.

## 6. The Bench

[bench/](bench/) puts the Verilog of the circuits next to `src/chameleon.v` in Verilator. [run.py](run.py) compiles a sheet with the first session's compiler, loads the program over the chip's SPI pins, and runs both directions at once:

- The chip sends four frames of random values. The receiver circuit has to report the same values.
- The sender circuit sends six frames, two of them damaged: one bit of the payload is wrong before the line code, or one chip is inverted on the wire. The chip has to report what the receiver circuit on the same wire accepts.
- Each circuit has a clock of its own, wrong by up to 0.5 %, and every edge moves by up to 5 % of a chip. These are the numbers of the [published test](../docs/random-protocols/README.md). Each round has new values, clocks and edges.
- A pair of the translator has a sender circuit of the first protocol before the chip and a receiver circuit of the second behind it.
- The first judge reads the same wires. The two are compared frame by frame.

For the protocols that the compiler refuses there is no program. Their circuits are built, tested against the definition and counted in the area. They never meet the chip.

```bash
python3 judge/run.py protocols 1 20 --rounds 4      # needs OCaml with Hardcaml, Verilator, and a path without spaces
python3 judge/run.py pairs 1 10
python3 judge/run.py faults 1 20
```

The [workflow](../.github/workflows/judge.yaml) runs a few on every change. A push to the branch `judge-full` runs everything.

## 7. Results

![The chip and the 1,000 circuits to scale](circuits.svg)

<!-- results: written by report.py -->

From [run 52057692598](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52057692598) on `b53f98f`, 4 rounds of every protocol and pair.

|  | Pass | Fail | No program | Same result as the first judge | Frames | Runs where the two judges read a frame differently |
|---|---|---|---|---|---|---|
| 1,000 protocols, both directions | **927** | 0 | 73 | 927 of 927 | 30,142 | 1 |
| 500 pairs of the translator | **471** | 0 | 29 | 471 of 471 | 22,096 | 0 |

23.7 billion clocks of the chip. The circuits refused 10,405 damaged frames.

**A wrong detail in the circuit.** One detail of the sheet is changed, and the circuit is built from the wrong sheet. The chip still has the program for the right one. The judge has to notice.

| Changed | Noticed |
|---|---|
| Start, stop or parity bit | 19 of 19 |
| Constant field | 45 of 45 |
| Final XOR of the check | 91 of 91 |
| Head of the frame | 119 of 119 |
| What the length counts | 89 of 89 |
| Line code | 119 of 119 |
| Bit order of a field | 135 of 135 |
| Bit order of the check | 91 of 91 |
| Polynomial | 57 of 57 |
| Start value of the check | 114 of 114 |
| Stuffing length | 22 of 22 |
| Whitening | 26 of 26 |
| **All** | **927 of 927** |

In 917 of the 927 both directions fail, and in the others only one does.

**One inverted chip on the wire.** The last two frames of every round are one with a single inverted chip and a good one right behind it. They do not count for pass or fail, because the published test has no such frame.

| The chip | Rounds | Protocols and pairs |
|---|---|---|
| does what the circuit does | 5,549 of 5,592 | 958 |
| accepts the frame that the circuit refuses | 26 | 24 |
| misses the good frame behind | 8 | 8 |
| reads something else | 9 | 8 |

**Area.** Yosys, the cells of the chip's process, no layout. The chip is counted the same way, with its SRAM macro (140,000 µm²).

|  | Smallest | Half are below | Largest |
|---|---|---|---|
| Receiver | 4,811 µm² | 8,826 µm² | 14,547 µm² |
| Sender | 3,061 µm² | 5,492 µm² | 8,968 µm² |
| Both | 8,250 µm² | 14,368 µm² | 23,424 µm² |

The chip: 604,714 µm². So **41 average circuits are as large as the chip**, and all 1,000 are 24 times as large.

<!-- end of results -->

## 8. What the Second Judge Found

**The published numbers hold.** The first judge came from the session that wrote the compiler. This one was written from the sheets alone, and committed to the branch `judge-first` before the compiler and the first judge were opened. Its reading did not have to change. In 52,238 frames the two judges differ on one.

**The one difference: protocol 694, the last stuffed bit.** The sheet stuffs a bit after three equal ones, and the frame ends with three. Both judges send a stuffed bit there (Q2). When noise inverts just that bit, my circuit refuses the frame, and the first judge accepts it. It stops at the last field and does not look at the bit behind it. The chip accepts it too. The text of the sheet does not say who is right. No value is wrong in any of the three readings.

**A receiver that does not look at the stuffed bits.** When a stuffed bit is wrong, both judges refuse the frame. The chip sometimes accepts it, or counts bits wrongly and misses the frame behind it. The lane has a flag for this, `STUFF_ERR`, and the compiler's receiver never reads it. A protocol with a check still finds a wrong value by the check. This is a gap in the compiled programs, not in the chip: the lane sets the flag as [architecture.md](../docs/architecture.md) says. The published test has no frame of this kind, so its number is not touched, and the frames do not count here either. I did not change the compiler: its version is part of the published result.

**A fault of this bench.** In its first full run some pairs failed. The first protocol was so fast that the translated frame came out before the circuit of the slow second protocol had seen any idle line after its reset. A frame from a board that was just switched on would be missed the same way. The bench now waits for 20 chips of the slower line.

## 9. The Same for Ten Protocols That Exist

The random protocols could all be easy in a way that real ones are not. The first session described ten real protocols as sheets of the same form ([known.py](../tools/chameleon/protogen/known.py)). The generator of this folder has never seen them, and it builds their circuits unchanged. The chip runs the compiled program at the real rate, and **sigrok reads both wires as a third reader**, with a decoder that neither session wrote.

NEC, SIRC, RC-5, DALI, DSI, LIN, DMX512, S.Bus, CEC and Qi: **10 of 10 pass**, both directions, 4 rounds each, with two damaged frames in each round after the first. With one wrong detail in the sheet of each circuit, 10 of 10 are noticed.

```bash
python3 judge/known.py                  # needs sigrok (pip install -r test/requirements.txt), about 7 minutes
python3 judge/known.py --faults
```

Two things in the bench had to change for them. NEC has 1,777.8 chips a second, and the generator, which only writes the rate into a comment, wants a whole number. S.Bus puts a value of the host after the payload on the wire, while the chip reports the values of the host first.

What it does not show: that the chip speaks the whole protocol. A sheet describes frames of one wire, not the answers, addresses or timeouts above them.

## 10. How It Can Fail

- **A wrong detail in the circuit** has to be noticed, for each of the protocols that run. The table is above.
- One of the planted faults was not noticed at first, protocol 435. The whitening polynomial was changed in a bit that does not reach the wire within the four bits of its payload. That is no fault, so the generator now draws another one when the two sequences are the same ([fault.ml](src/fault.ml)).
- A run in which the chip sends too few frames, or the simulator ends early, is a failure.
- `python3 judge/report.py --check` fails if the tables do not follow from the rows in [results/](results/).

## 11. What It Does Not Show

- **The kinds of protocols are the first session's.** This judge reads the same sheets. It cannot say that the sheets are like real protocols.
- **Both sessions are the same AI model.** What a sheet says in words that both misread the same way stays unseen. The eight questions are where I noticed a choice.
- The bench shares [sheets and draw](../tools/chameleon/protogen/) with the compiler, and the values of the payload come from them.
- Clock errors and jitter are the ones of the first test. This is not a second search for the limits.
- **The comparison of area is not fair to the circuits.** One of them alone is far smaller than the chip, a real design would share parts between them, and a team that knows its protocol needs one and not a thousand. It is not fair to the chip either: it runs four engines at once, and its area here includes the host port and the crossbar, which the circuits do not have. The number says one thing: from about that many protocols on, a circuit for each is larger than one chip for all.
- Everything is simulation.
