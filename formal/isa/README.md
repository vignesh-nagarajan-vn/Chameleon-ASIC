# The Engine Does What the Instruction Set Says

`docs/isa.md` says in words what each instruction does. The chip has a circuit for it. This folder proves that the two agree: for every one of the 2^32 instruction words, from every state the four engines can be in, with every input free, and with no limit on time.

It is a proof about the RTL in simulation tools. No chip has been made yet.

```bash
bash scripts/formal.sh                  # all formal tasks; writes the Verilog they need
cd formal/isa && sby -f isa.sby all     # the whole statement at once, 75 s
cd formal/isa && sby -f isa.sby         # every task below
```

## The Reference

[isa_step.sv](isa_step.sv) is one slot of one engine: the state before, the word, the inputs, and the state after. [isa_ref.sv](isa_ref.sv) puts four of them in the chip's timing, with the FIFOs, the flags, the memory port and the host port.

**Written before reading the RTL.** The author worked only from `docs/isa.md` and `docs/architecture.md`, and pushed both files as commit `018726d` (on the branch `proof-engine`, which keeps the original dates) before opening `hw/src/` or `src/chameleon.v`. The same session then read the RTL to match up registers. What changed in the reference afterwards:

| Change | Why |
|---|---|
| A port renamed, the trace pulse of a faulting instruction (V-23) | Before the RTL was opened |
| The counters of a `WAIT` are kept only when that `WAIT` uses them | The specification gives no value here (V-57) |
| Inputs `any_wt` and `any_wx` | The same: they stand for the values without a rule |
| Switches `B04` and `B05` | The two places where the chip differs from the text, see below |

It was also compared with the golden model, one random slot at a time ([step_vs_model.py](step_vs_model.py)). 300,000 slots showed one difference, a mistake in the model (V-55, repaired).

## What Is Proved

`engine_block.v` and the reference stand side by side and get the same free inputs. `same` says that each of the 241 registers of the block (2,163 bits) has the value that the reference gives it.

| Task | Shows | Time |
|---|---|---|
| `base` | One clock of reset makes `same` true, from any state | 5 s |
| `step_none` | From any state with `same`, a clock without an instruction keeps `same`: delays, the divider, stopped engines, start, stop, resume. Every output in that clock is right | 74 s |
| `step_alu`, `step_flow`, `step_move`, `step_out`, `step_in`, `step_wait`, `step_evt`, `step_mem`, `step_lane`, `step_illegal` | The same for a clock with an instruction of that class | 10 to 120 s each |
| `all` | Both together without the split, by induction over the clock. Reset may come back at any time | 75 s |
| `apart` | A slot changes no register that belongs to another engine | 1 s |
| `core` | This block is the one inside the chip: its copy in the chip's netlist gives the same 64 outputs in every clock. With `formal/split` the result holds for `src/chameleon.v` | 9 s |
| `cover` | The assumptions can be met: 17 situations are reached from reset, among them an instruction of every class | 68 s |
| `b04`, `b05` | Without the switch for a known difference, the proof must fail | 1 min each |

Times are from 4 cores with four tasks side by side. The step tasks need no depth: they start in any state at all that satisfies `same`, reachable or not. Every word belongs to exactly one class, because the class is a function with a default, and there is a task for each value. `all` does not use the classes, so it would show a gap in them.

## What Is Assumed

- **The lanes are free inputs.** The proof shows what an engine asks of a lane (send these 5 bits, reset the CRC) and what it does with an answer. It does not show what the lane does with the request. The lane has [its own proofs](../lane/README.md).
- **The memory is outside.** The word an engine runs is the one on the memory's output. That the memory returns what was written is a property of the SRAM macro.
- **The host port** may do anything the port allows, in any clock.
- **Two clocks of one edge.** No timing, no glitches, no metastability. The input synchronizers are outside the block.
- **The tools.** Yosys reads the Verilog, Boolector and ABC decide.

## Where the Chip Differs From the Text

Both are in the frozen chip and stay there. Neither can happen in a program that does not write over its own code while it stalls or after it has faulted. [deviations.py](deviations.py) shows both in simulation.

- **B-04.** `WAIT` with an edge compares with the pin at the last tick. On a tick in which an instruction faults, the chip does not note the pin. If the host then writes an edge `WAIT` over the faulting word and resumes, it can see an edge that came before the fault.
- **B-05.** A timed `WAIT` clears `T` when it starts. If another engine writes such a `WAIT` over an instruction that is already stalled, the chip clears `T` although this `WAIT` counts as started.

## Can the Proof Fail?

[faults.py](faults.py) changes one operator or one reset value in `engine_block.v` and runs the proof on the result. 155 of 160 random changes are rejected, and each class of instructions rejects at least one. The other five change nothing that a program can see: four add or subtract 1 on a register of one bit, and one is a reset value that nobody reads. [faults.md](faults.md) lists all 160 with the task that rejects each.

An earlier run with 64 changes let one through that could be seen at the memory port: a read and a write in the same clock. The proof had no rule against it. It has one now, and rejects that change.

## The C++ Engine of the Breakpoint Proofs

The proof that [`i2c_break` damages no bus](../breakpoints/breakpoints.md) searches a program on a C++ copy of the engine. [cpp/](cpp/README.md) proves that this copy agrees with the reference here.

## What Is Not Covered

- What the lanes do, the memory, and everything outside the engine block. [formal/shell](../shell) and [formal/lane](../lane/README.md) are about those.
- Whether `docs/isa.md` says what a user expects. The proof compares two readings of one text.
- The netlist after synthesis and routing. Another check compares it with the RTL ([docs/verification.md](../../docs/verification.md)).
