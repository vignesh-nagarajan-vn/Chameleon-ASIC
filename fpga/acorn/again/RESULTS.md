# Results of 2026-12-31

One board, `pi-sw2-p47`, from 20:26:51 to 20:52:11 UTC. The rules are in [README.md](README.md), pushed before as `a924b95`. Raw output: [results/p47](results/p47).

| Part | Result |
| --- | --- |
| A | 14 of 14 tests passed |
| B | 30 of 30 passed: `gdb-i2c`, `gdb-history` and `humidity`, ten each |
| C | 1,000 bytes of 200 programs: the right process 1,000 times, the right line 998 times, the whole call stack 984 times |

**The two misses in C** are seeds 490 and 566. GDB stopped at the right byte, in the right process and the right function, but named another line of that function (28 for 16, and 58 for 48). Both programs were built with `-Os`. The compiler had joined two equal calls, from two branches, into one instruction. So nothing in the program said which line it was. The machine code of both programs shows it: with `-fno-crossjumping` the missing call is there again.

**A broken start.** The first start, at 20:25 UTC, could not install `gdb-multiarch`, because the package lists of the Pi were empty. So `all.sh` ended before it loaded the chip, and the other parts found no host program. No test gave a result. Its output is in [results/p47-broken](results/p47-broken). After `apt-get update` everything ran once.

## The second run of part C

The same board, from 21:14:09 to 21:33:16 UTC, by the [rule](README.md#a-second-run-of-part-c-written-before-it) pushed before as `05c4e1f`. Raw output: [results/p47-keep](results/p47-keep). The 200 programs are new, seeds 601 to 800, and are compiled so that every call stays.

| Programs | Bytes | Right process | Right line | Whole call stack |
| --- | --- | --- | --- | --- |
| 200 | 1,000 | 1,000 | 1,000 | 1,000 |

The four levels, `-O0`, `-Og`, `-Os` and `-O2`, have 250 bytes each. The chip and its program are those of the first run.

**This does not replace the 998.** A program that is compiled as usual can still have one instruction for two lines, and then GDB names one of them. The two numbers are not added.

**Before it,** the nine programs with a miss in the first run, in the line or in the stack, ran again with the new options: 45 of 45. They do not count, because the change was made for them. Their output is in [results/p47-keep/before](results/p47-keep/before).

**How many runs:** 14 and 30 tests and 400 programs, 444 together, are now in the count of [fpga/acorn](../README.md#results). The broken start and the nine programs are not in it.
