# After the freeze: new protocols in firmware, and how strong the tests are

## The blind challenge

The competition's main question is whether the chip can learn protocols it was not designed for. A claim like that is easy to make and hard to check, so we made it checkable. On 2026-12-20 we tagged the RTL `rtl-freeze` and pushed the tag to the public repo. From then on, `hw/` and `src/` change only for logged bug fixes. Anyone can run:

```bash
git log rtl-freeze.. -- hw/ src/
```

and see that the only hardware commit since the tag is the B-01 bug fix. Every protocol added afterwards is a program in `programs/`, a host helper in `tools/chameleon/host.py` and a chip test in `test/`.

| Protocol | What it needed from the chip |
|---|---|
| USB low-speed receive | A lane: clock recovery, NRZI, destuffing, sync match, CRC16 check |
| CAN 2.0A transmit | A lane: CRC15 by register, stuffing after 5 identical bits |
| WS2812 LEDs | An engine: side-set and delays shape each pulse |
| JTAG controller | An engine: two instructions per bit; the host builds the TAP sequence |
| SWD controller | An engine: turnaround, ACK branch, parity with the ALU |
| PS/2 device | An engine: open drain through output enables, odd parity, host inhibit |

**Why it counts.** None of these needed a register or opcode named after the protocol. CAN is a CRC polynomial, a stuff rule and 12 instructions. SWD is about 90 words of program, most of it the parity fold and the three paths after the ACK.

**What to concede if asked.** The lane helpers (CRC, stuffing, NRZI) were chosen with USB and CAN in mind, as the helper matrix in architecture section 4 shows. So USB receive and CAN test the design's generality less than WS2812, JTAG, SWD and PS/2, which nobody considered during design.

## How the new protocols are checked

Each test has a judge that does not share code with the program:

- sigrok's decoders for CAN, JTAG, SWD and PS/2;
- target models written in the test: a JTAG TAP, an SWD debug port, an open-drain PS/2 bus;
- datasheet timing windows for WS2812 and PS/2.

The SWD target answers WAIT once and sends one bad parity bit on purpose. That way, the error paths of the program run too.

## Mutation testing

Passing tests only show the tests did not see a bug. Mutation testing asks the opposite question: if there were a bug, would the tests notice? `scripts/mutate.py` copies the engine block's generated Verilog and changes one operator at a time: `&` to `|`, `==` to `!=`, a swapped mux, a flipped constant. For each change, it runs the 12 lockstep tests against the golden model. A mutant is killed if any test fails. The kill rate is a measure of test strength. The list of survivors shows where the tests are thin. Results are in [docs/mutation.md](../mutation.md).

**Why survivors are expected.** Some changes do not alter behavior, for example a swapped mux whose two inputs are always equal when it is used. Others change logic that the lockstep tests do not reach, such as debug readback paths.
