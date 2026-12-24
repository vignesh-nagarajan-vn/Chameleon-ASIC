# 16. The Shell Proof

**What it shows.** Everything on the chip outside the engine core does what
`docs/host-interface.md` says, for every input, for all time. "Outside the
core" is the host SPI, the register map, the pin crossbar and the wires
between them. This is the part the host and the outside world touch.

**Why it was needed.** Mutation testing broke this part of the chip on
purpose, one operator at a time, and ran all the chip tests on each broken
chip. A few broken chips passed. Most of them had the same fault: a write to
one register also changed another one, and no test looked at the other one.
New tests catch those. But there are thousands of pairs of addresses, and a
test tries only some. A proof covers them all.

**How it works.** Take the engine core out of the chip and let the proof tool
play its part. The tool may set every core output, every pin and the reset to
anything in any clock. Next to the real shell stands a second one, built from
the spec:

- the SPI decoder and the crossbar, each already proved from the spec on its
  own;
- the register map, written again from the tables in the spec.

The proof says that both shells agree in every clock: on every pin, and on
every command to the core. There are no assumptions about the host. It may
send broken frames, toggle the clock at any speed, or reset the chip halfway.
Two limits come with the blocks proved before: the exact bits on MISO are
checked to 450 clocks, and the crossbar proof lets the input filters change
only right after reset.

**What it found.** Bug B-03. Eight reserved addresses should read 0 and read
the status register instead. In Hardcaml, a `mux` with too few entries repeats
the last one. A chip test did read one of those addresses. It passed, because
the status register was 0 at the time. The bug is harmless, so it stays, and
the spec now says so (D-42).

**Can the proof fail?** Yes. The mutation run used it as the judge on all 527
broken chips. It rejects every one, and accepts the chip without a change.
That shows that the proof looks at every operator. It does not show 527 real
faults: the proof also tries host clocks far above the 5 MHz limit and core
outputs that the real core never gives. One of the rejected chips is proven
equal to the real one at every pin.

**Questions a judge may ask.**

- *Is it independent?* In part. The SPI and crossbar proofs were written by
  the agent that never read the RTL. The register map in this proof was
  written by a session that had read it.
- *Is the shell under proof the real one?* It comes from the same Hardcaml
  source, with the core as a separate block. `scripts/formal_shell.py` turns
  the wires to the core into ports and changes nothing else.
- *What about the core?* The core is checked against the golden model by
  lockstep, on every output and every clock, and by its own formal tasks.
  Those checks are bounded. This one is not.
- *Why so fast?* Most registers in the two shells always hold the same value.
  The tool proves that first and merges them, and little is left.
