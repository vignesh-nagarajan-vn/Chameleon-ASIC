# The repaired programs, on a board again

Written and pushed before the run. Results go into this folder, also the bad ones.

On 2026-12-30 six programs were repaired ([FV-85 to FV-90](../../../docs/firmware-verification.md#slow-wires)),
after all runs on the boards. This run repeats, with the repaired programs, the live tests that used
`i2c_break` and `am230x_sensor`. The hardware, the bitstream and the test scripts are the ones of
[the first runs](../README.md), unchanged. One board, 60 MHz.

| Part | What | A pass |
| --- | --- | --- |
| A | `pi/all.sh`, once: self-test, nine Linux drivers, GDB on the bus, the thermostat | The rules of the first runs, 14 tests |
| B | `gdb-i2c`, `gdb-history` and `humidity`, ten times each, with the seeds `again1` to `again10` | The rules of the first runs, 30 tests |
| C | From a byte to the line of C: `who.py` with the seeds 401 to 600, five random bytes of each program, 1,000 bytes | Counted as before: the right process, the right line, the whole call stack. A byte where GDB does not stop, or stops at another one, is a miss in all three |

- No board has run the seeds of B and C when this is pushed.
- There is one run. It is repeated only if the board or the network broke it off, and the cause is
  written down with what the broken run said. If C breaks off, the seeds that are missing run
  afterwards, and seeds that have a result do not run again.
- The numbers are never added to those of the earlier runs.
- **Not covered:** the replays of `cec`, `lin`, `ps2`, `sle44xx`, `am230x`, `i2c_break` and `uart_break`.
  They need new recordings of the simulation.
