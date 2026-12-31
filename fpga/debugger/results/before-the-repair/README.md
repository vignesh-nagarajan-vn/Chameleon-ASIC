# Starts that stopped at the self-test

On 2026-12-31 the kit of commit `5469b36` started twice on `pi-sw2-p47` and once on `pi-sw2-p43`. All three stopped at the self-test, and so did three more of the same program on `p43`. No other step ran. The 20,480 words were right each time, but the Pi saw 2 to 5 of the 300,000 edges of the first wire too few, and up to 2 of the 150,000 of the second.

**The cause was in the self-test, not in the design or the recorder.** The recorder leaves out its first 8 words, 25.6 us, because they can be old. The self-test started its pattern so soon that the first steps fell into that time. `record_go()` in [witness.h](../../witness.h) now waits 1 ms. On `p43` the same source, built with and without that line, ran in turn: 5 of 5 pass with it, and 0 of 5 without it.

The rule is the same as before: every edge has to be seen. The FPGA's design, the programs, the judges and the scores did not change. On `pi-sw2-p44` the kit did not get so far: that Pi has 1 GB of memory, and `gdb-multiarch` did not fit.
