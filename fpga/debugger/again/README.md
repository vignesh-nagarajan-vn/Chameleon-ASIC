# The recordings of the repaired programs, on a board again

The rules below were written and pushed before the run.

**Result, 2026-12-31, on `pi-sw2-p43`:** 13 of 13 recordings without a difference, on every one of 1,057,625,869 clocks, and 40 of 40
planted errors reported at their clock. It was the first start of the replay. [summary.txt](summary.txt) is what the script
says, and [results.jsonl](results.jsonl) has a line for each recording and each planted error.

The live tests had run on another board earlier that day, and [their results](../../acorn/again/RESULTS.md) were not on this branch yet. So the script
began them again. That was stopped after about a minute and counts for nothing ([how it went](../results/p43-notes/README.md)). The replay
then ran with `LIVE=no`.

## The rules

On 2026-12-30 I repaired six programs ([FV-85 to FV-90](../../../docs/firmware-verification.md#slow-wires)). No
board had played a recording of them when this was written. [The live tests](../../acorn/again/README.md) have their own rules, and
these are the rules for the replays. The hardware, the bitstream (`bf8c8df8`), the host program and
the way to compare are those of [the first runs](../../acorn/README.md), unchanged. One board, 60 MHz.

**What runs.** 13 recordings, made again from the repaired programs. They are the ones listed in
[Programs that changed after these runs](../../acorn/README.md#programs-that-changed-after-these-runs):

| Recordings | Program in them | File |
| --- | --- | --- |
| Chip tests of `cec`, `lin`, `am230x` and `sle44xx`, from the sealed list | `cec_rx`, `lin_node`, `am230x_sensor`, `sle44xx_reader` | `tests.xz` |
| Chip tests of `ps2`, two modules | `ps2_device` | `tests.xz` |
| Chip tests of `i2c_break` and `uart_break` | `i2c_break` | `tests.xz` |
| Five recordings of real CEC devices | `cec_rx` | `cec.xz` |

Each one passed its own bench in the simulation first. The `.json` next to a file says so and has the
number of clocks. They were made at commit `a924b95` with [record.py](../../acorn/record.py), in which `src/` is the
frozen chip and the six programs are those of the repair, `803e9bc`. Icarus 12.0, cocotb 2.1.0 and Verilator 5.020 ran the
benches. Together they have 1,057,625,869 clocks. `python3 fpga/debugger/sim/test_again.py programs`
reads the words that the host loads in each recording. In all 13 they are the repaired program, and in none the old one.

**A pass.** A recording passes if every clock of it was compared and none differs, on all 24 output bits. A
difference stays in the result, with its first clock. The script then plays that recording twice more, to
see whether it comes again, and that changes nothing in the count.

**Control.** Before and after, the board gets 20 recordings with one wrong output bit: each of the 13 once,
and seven more. The places are drawn from a fixed seed. The board has to report each one at its clock and for its
length. If it misses one, the replay does not count, and I write that down.

**One run counts.** It is the first one that reaches its end. If the board, the network or the time breaks it
off, everything is played again, and what the broken run said stays in the file. A difference in a broken run is reported too.

**What I expect:** no difference. A replay compares the board with the simulation of the same
program. So it can show a fault of the hardware on the board, and it cannot show that a repair is right.

The numbers are never added to the 7,525 replays or the 12,203 runs of the first page.

## How to run it

On the Raspberry Pi of the card, from a fresh clone:

```bash
bash fpga/debugger/pi/again.sh
```

[again.sh](../pi/again.sh) first runs the live tests, if they have no result yet, and then the recordings
with [play.py](../pi/play.py). Both have a result in this repository now, so from a fresh clone it runs neither. `LIVE=yes` asks for the live tests, and without
`results.jsonl` in this folder the recordings play again. Started again, it goes on where it stopped: finished parts do not run again, and a replay that
broke off starts from its beginning. Everything is in
`~/debug-results/again`: `results.jsonl` has one line for each recording and each planted error.

## What was tried without a board

On the Verilator model of the board (`fpga/acorn/build.sh sim`), with the same Python code:

- All 13 recordings were played to their end, 1,057,625,869 clocks, and none differs.
- Each of the 13 was played again with one wrong output bit, and each was reported at its clock and for its length.
  The 40 places of the board run are other ones, and I did not simulate them.
- [test_again.py](../sim/test_again.py) is the short check, about a minute. It plays the shortest recording and four planted errors.
  It also shows that a board that notices nothing gets no result that counts, that a hanging host is stopped,
  that Ctrl+C stops a recording in about a second, and that no finished part runs twice. For the script around the
  recordings, small stand-ins take the place of `run.sh`, `load.sh`, `all.sh clean`, `sudo` and the host program.
- The self-test of the live part passes on the model. **The rest of the live tests cannot run there**, because they need the
  drivers of Linux on a Raspberry Pi.

Not tried there: loading the bitstream with this script, its use of `sudo` on a Pi, and the time on a board. On the board all three
worked, and the replay with its planted errors took 90 seconds.
