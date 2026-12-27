# A Second Judge, Built as Hardware

The chip learned 927 of 1,000 random protocols. The judge that says so was written in the same session as the compiler. This folder is a second judge, written by a session that had seen neither. From the data sheet of a protocol, a Hardcaml generator builds two circuits that speak only that protocol: a receiver and a sender.

Everything here is simulation.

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
