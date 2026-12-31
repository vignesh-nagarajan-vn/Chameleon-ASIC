# Results of 2026-12-31

One board, `pi-sw2-p47`, from 20:26:51 to 20:52:11 UTC. The rules are in [README.md](README.md), pushed before as `a924b95`. Raw output: [results/p47](results/p47).

| Part | Result |
| --- | --- |
| A | 14 of 14 tests passed |
| B | 30 of 30 passed: `gdb-i2c`, `gdb-history` and `humidity`, ten each |
| C | 1,000 bytes of 200 programs: the right process 1,000 times, the right line 998 times, the whole call stack 984 times |

**The two misses in C** are seeds 490 and 566. GDB stopped at the right byte, in the right process and the right function, but named another line of that function (28 for 16, and 58 for 48). Both programs were built with `-Os`. A likely cause is that the compiler joined two equal calls into one. That was not checked.

**A broken start.** The first start, at 20:25 UTC, could not install `gdb-multiarch`, because the package lists of the Pi were empty. So `all.sh` ended before it loaded the chip, and the other parts found no host program. No test gave a result. Its output is in [results/p47-broken](results/p47-broken). After `apt-get update` everything ran once.
