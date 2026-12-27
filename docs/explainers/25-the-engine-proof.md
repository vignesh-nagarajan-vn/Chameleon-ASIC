# 25. The Engine Proof

**What it shows.** The engine on the chip does what `docs/isa.md` says. For
every one of the 2^32 instruction words, from every state the four engines can
be in, and for all time. Before this, tests had compared the two on 122.9
million random clocks. A proof leaves out no case.

**Where it fits.** The project makes a strong promise: a breakpoint on an I2C
bus harms no legal bus. That promise is a chain, and a chain needs every link:

| Link | Before | Now |
|---|---|---|
| The words of `i2c_break` harm no legal bus | Proved over all states, on a C++ copy of the model (`formal/breakpoints/engine.hpp`) | The same |
| That C++ copy = the instruction set | Random runs only | Proved: a run of the real engine is always among the runs that the copy tries (`formal/isa/cpp`) |
| Golden model = RTL engine | Lockstep, 122.9 million random clocks | The engine is proved against the instruction set directly (`formal/isa`). The model is no longer a link in this chain |
| Everything outside the engine core = its spec | Proved without a bound (`formal/shell`), except exact MISO bits past 450 clocks and changes of the input filters while running | The same |
| Routed netlist = RTL | Proved (Yosys EQY) | The same |

**How it works.** Write the instruction set down a second time, as a small
machine. Put it next to the real engine block. Give both the same inputs, and
let a proof tool choose them. Then ask one question: *if both are in the same
state now, are they in the same state one clock later?* If yes for every
state, and both start equal, they stay equal forever. That is induction, and
it is why there is no limit on time.

"The same state" is the hard part. The block has 241 registers with 2,163
bits, and each of them needs a sentence that says what it means in the
instruction set. The tool checks all sentences together.

**The second link.** The bus proof does not run the real engine. It runs a
C++ copy that knows a third value besides 0 and 1: *unknown*. That makes the
search small enough. The question for that copy is different. It may try too
much, but it must never miss something that the real engine can do. A program
called KLEE follows every path through the copy, with symbols in place of
numbers, and shows that.

**What it found.** Two bugs in the chip, both harmless and both in corners
that need a program to be overwritten while it runs:

- **B-04.** After a fault, the chip forgets to look at the pins for one tick.
- **B-05.** A stalled instruction is replaced by a `WAIT` with a time limit.
  The chip then clears `T` where the text says that nothing starts anew.

The chip is frozen, so they stay and the log says so. Three more were in our
own tools. The golden model showed a wrong status bit after `HALT` (V-55). The C++
copy did not try both ways of one jump when the flag was unknown, and it
accepted words that are illegal on the chip. None of them changed an earlier
result: the bus proof visits as many states as before with the repaired copy.

**Can the proof fail?** We changed one operator or one reset value in the
engine block, 160 times. The proof rejects 155. The other five change nothing
that a program can see: "plus 1" and "minus 1" are the same on one bit. The
first round let one real change through. The proof had no rule against
reading and writing the memory in the same clock. Now it has one. The C++ link
was tried with 27 mistakes and finds them all.

**What it does not show.**

- *What a lane does.* The proof shows what the engine asks of a lane, for any
  answer. The lane has its own proofs.
- *That the memory works.* The word that comes out is taken as it is.
- *The whole breakpoint in one proof.* The buses, the pins' delay and the
  filter in the bus search are still a model. Random buses compare it with
  the golden model.
- *Speed.* A proof about logic says nothing about nanoseconds.

**Questions a judge may ask.**

- *Who wrote the second description?* The same session that then made the
  proof, but before it opened the RTL. The commit is there to check
  (`018726d` on the branch `proof-engine`). It still has one author, who also read the project's
  documentation. A misreading of the text by the same mind on both sides is
  possible. That is why the two differences are worth something: they show that
  it was not copied.
- *Why did the tests miss B-04 and B-05?* Both need a program word to be
  replaced while an engine is stuck on it, by a `WAIT` of one certain kind, and
  then an instruction that looks at what was lost. Random programs almost
  never do all three.
- *Does "every state" include states that never happen?* Yes. That makes it
  stronger. It was possible because the sentences about the registers are
  exact.
- *Why not one proof for all?* The whole chip with a program is too much for
  the tools. Each link is small enough to close, and the links meet at one
  text: `docs/isa.md` and its form as `isa_step.sv`.
