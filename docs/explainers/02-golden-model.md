# The golden model and the assembler

## What they are

`tools/chameleon/` is a Python copy of the chip's engines, written from the spec alone. It has four parts:

| File | Does |
|---|---|
| `isa.py` | One table of every opcode, field and operand code in `docs/isa.md`. Encode, decode and disassemble |
| `asm.py` | Turns `.cham` text into 32-bit words plus the engine settings the program needs (wrap, side-set count) |
| `model.py` | Runs those words clock by clock, the way the chip should |
| `sim.py` | Command line: assemble, run, write a waveform file (VCD) |

## Why it exists

The chip is checked against the model, not against itself. A second agent wrote the model without ever reading the RTL (differentiator D6). If the RTL and the model disagree, either one of them has a bug or the spec can be read two ways. Both outcomes are useful: the first finds a bug, the second fixes the spec. Each case goes in the disputes table in `docs/ai-log.md`.

## How the model keeps time

The model counts clocks, not instructions. Clock `c` belongs to engine `c mod 4`. In that clock, the engine's fractional divider decides whether this slot is a tick. On a tick, the engine either issues an instruction, re-checks a stalled one, or burns a delay tick.

Pins have the fixed delays from `docs/architecture.md` section 5. A value the engine writes in clock `c` reaches the pad in clock `c + 2`. A pad value from clock `c - 3` is what the engine sees in clock `c`. A started engine spends its next slot clearing the divider and issues its first instruction one slot later (ruling R11). This is why a test can say "at `DIV = 3.0` the UART start bit reaches the pad at exactly clock 30" and mean it.

## Where it is honest about guessing

Some behavior the spec does not pin down, such as whether an engine samples its inputs during delay ticks. The model made one choice and logged the question in `docs/ai-log.md` (V-01 to V-14). The owner answered all of them in ISA v1.1 (`docs/isa.md` section 8, rulings R1 to R13), and the code cites the ruling it follows. In two cases (faults, and a `DIV` below 1.0) the RTL agent had built the gap differently and the ruling went its way, so the model changed. That is the process working: neither side could see the other's code, so the disagreement had to surface through the spec.

## How it is tested

- Every instruction form goes through encode, decode, disassembly and the assembler and must come back bit for bit (hypothesis, thousands of random cases).
- Timing tests use clock numbers worked out by hand from the spec: divider patterns, delay, stalls, pin latency.
- The ALU is compared against a reference that shifts one bit at a time.
- The UART program from the spec runs on the model, and a separate 8N1 decoder must read back the bytes that were sent, at random baud rates.

## What it does not do yet

Lanes are a stub: they hold queued bits and report status, but do not serialize, stuff, encode or compute CRCs. The crossbar, host SPI interface, capture and debug commands are not modeled. Lockstep comparison against the RTL comes next, through cocotb.
