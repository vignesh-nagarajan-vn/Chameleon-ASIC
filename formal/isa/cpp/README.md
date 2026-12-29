# The C++ Engine Agrees With the Instruction Set

The searches of [formal/breakpoints](../../breakpoints/breakpoints.md) and [formal/serial](../../serial/README.md) do not run the RTL. They run a C++ copy of one engine, `formal/breakpoints/engine.hpp`, because it can hold *unknown* bits. Until now that copy was compared with the golden model on random runs only. This folder proves that it agrees with the reference of [formal/isa](../README.md), and so with the RTL's engine block.

```bash
python3 formal/isa/cpp/agree.py             # every opcode, every path
python3 formal/isa/cpp/agree.py --faults    # 27 planted mistakes, each must be found
python3 formal/isa/cpp/same.py HEADER       # the translation of the reference, see below
```

## The Statement

A state of the C++ engine has bits that are 0, 1 or unknown, so it stands for many real states. A branch on an unknown bit goes both ways. For a search over all its states to say something about the real engine, this has to hold:

> Take any state of the C++ engine and any real state that it stands for. Let the reference do one slot from the real state. Then one of the ways on that the C++ engine tries stands for the real state after the slot, or the C++ engine refuses the instruction with an error.

An error ends the search without a proof, so a refused instruction cannot hide anything. With the first state (`the beginning`) this gives by induction: every run of the real engine is among the runs that the search visits.

It holds for **all 2^32 instruction words, every PC, every value of every register, and every choice of known and unknown bits**. "Every bit known" is one of those choices.

## How

[KLEE](https://klee-se.org) runs a program on symbols in place of numbers and follows every path to its end. [agree.cpp](agree.cpp) includes the unchanged `engine.hpp`, sets up both states, does one slot on each side and checks the relation. A job counts as proved only if every path has ended, none by a time limit, and at least one completes the instruction.

| Job | Shows |
|---|---|
| `op N` | One slot with opcode N, or with a delay that runs. `OUT`, `MOV`, `LD` and `ST` have a job for each register. `OUT` to the pins has one for each count up to 7 and four for 8 to 32 |
| `dead values` | Making a dead value unknown keeps the relation, whatever the tables call dead. So a mistake in `liveness.py` cannot hide a way on |
| `the beginning` | The first state stands for the engine after reset and a start command |
| `no pair missing` | The function that sets up the two states leaves out no pair |

The reference is Verilog. [net_to_c.py](net_to_c.py) has Yosys turn it into a list of operators and writes each as one line of C++. [same.py](same.py) compares that with the Verilog in Verilator, on 5 million random slots. **This one step is a test and not a proof.** So are the four small library headers in [lib/](lib), which KLEE needs in place of the C++ library. They carry the choices and the error texts, and no value of the engine.

## What It Found

| In `engine.hpp` | Did it matter? |
|---|---|
| **`JMP !T` on an unknown `T` went one way only.** Its comments promise that unknown values give more behavior and never less | It could have hidden a fault if `liveness.py` had called `T` dead where it is read. It never did: with the repair, `prove.py` visits as many states as before in each of its three searches |
| `LD` and `ST` with base 3, and `EVT` with action 3, ran. The chip stops with ILLEGAL | No program has these words. The copy refuses them now |
| `LD` into a register that does not exist was refused one slot late | No program has it. It is refused at once now |

## What Is Assumed

- **The host leaves the engine alone:** no stop or start in the middle, the FIFO is read before it is full, and nobody else writes the program's data words or flags while a slot runs. The searches model the host's one write, between two slots.
- **The settings of these programs:** DIV 1.0, no wrap, no autopull or autopush, no side-set, `IN` shifts left. Which pins `IN` and `OUT` use, and the direction of `OUT`, are free.
- **The memory** returns what was written.
- **Not covered:** the three places where the search puts something else in place of the engine, `slots_at` (any code of the host), `ring_at` (a buffer whose words are not followed) and `table_at` (the same for a table that is also written). `table_at` came on 2026-12-28, after the last run of this proof, which was not repeated. All of it is behind one test that is false here. And everything around the engine in the search: the buses, the delay of the pins and the input filter. Those are compared with the golden model on random buses, as before.

## Can It Fail?

`agree.py --faults` plants 27 mistakes in a copy of `engine.hpp`, at least one for each instruction that it models: a carry that is always known, an edge taken for a level, a swapped store. **Each one is refuted by a check that fails.** A change that only makes a bit unknown where it was known is accepted, and has to be: the copy then tries more, not less. One such change was among the first 27 and was replaced.

## The Tools

Yosys, KLEE 3.1 and the Clang it was built with (13). Nixpkgs has KLEE and Clang ready to download, and those builds were used here. `KLEE`, `CLANGXX` and `LLVM_AS` name the three programs if they are not on the path:

```bash
KLEE=/path/to/klee CLANGXX=/path/to/clang++ LLVM_AS=/path/to/llvm-as python3 formal/isa/cpp/agree.py
```

All 90 jobs follow 12,275 paths and take 5.4 hours of processor time, so about 1.5 hours on 4 cores. The longest takes 45 minutes. The planted mistakes take 5 minutes. It is not part of `scripts/check.sh` or of CI, because KLEE is not there. It is run by hand after a change to `engine.hpp`, `bits.hpp` or `isa_step.sv`.
