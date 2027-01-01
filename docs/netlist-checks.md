# Netlist checks

Three checks tie the routed netlist back to the RTL: logical equivalence
(EQY), a slow-corner simulation with SDF delays, and line and toggle
coverage of the chip tests.

The [netlist workflow](../.github/workflows/netlist.yaml) runs the first two
on every successful `gds` run, with one job per chip test module, and one per
test of the breakpoint programs. It first
checks that the layout was made from the committed Verilog. To run the checks
by hand, use the repo root after sourcing `~/asic/env.sh`.

```sh
scripts/eqy.sh
scripts/sdf_sim.sh
scripts/coverage.sh
```

## Layout to submit

CI [gds run 51630964140](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51630964140)
on `4f2eff7`, the commit of tag `rtl-freeze-2`, with LibreLane 3.1.0, the version
of the Tiny Tapeout action (PLAN D-49). It has 39,530 standard cells, a slow setup
slack of +0.890 ns and a fast hold slack of +0.091 ns. Design rules, LVS, antenna
and precheck are clean.

The flow repeats. Run
[51440348533](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51440348533)
on `10b80b8` has the same `src/` and used the same version. Both gave the same
netlist, byte for byte, and KLayout finds no difference between the two GDS files.

The version before gave a slightly different layout. Runs
[50956439588](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/50956439588),
[50984152748](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/50984152748) and
[50992173614](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/50992173614)
have the same `src/` and used 3.1.0rc1. All three gave one netlist and one OASIS
layout, byte for byte: 39,531 cells, +0.897 ns and +0.092 ns. The one cell more is
an antenna diode, 109 against 108.

```text
3964163ec66edfb73d52f819495b33b8219bda987042f622f4020ddd37c0a7fd  src/chameleon.v
83f88d8b8680fec399ff0a8c79a67b425a5471d91dbd7894878ec440b8d5ce22  final/nl/tt_um_vignesh_nagarajan_vn_chameleon.nl.v
```

**The layout can be made again.** The `gds` workflow ran twice on the frozen
hardware, on `4f2eff7`
([run 51630964140](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51630964140))
and on `683d401`
([run 51751824255](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51751824255)).
The netlists are the same file. The GDS and the parasitics differ only in their
date stamps.

**EQY: equivalent.** All 4,414 state bits match, and all six partitions pass
in CI, on a layout made again on 2026-12-24
[run 51786139690](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51786139690).

**Gate level, without delays: 215 of 215 chip tests pass** in CI
[run 53072235944](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/53072235944), and 207 of 207 in the first
[run 51645960153](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51645960153) with the tests of its day, one job per
test ([gates.yaml](../.github/workflows/gates.yaml)). This includes the tests
of the firmware written after the layout, such as CAN, ping and the
breakpoints, and the long tests that the `gds` workflow leaves out. The
sealed list has its own gate-level run ([blind.yaml](../.github/workflows/blind.yaml)).
The 11 tests of the USB breakpoint program ran again after its repair (FV-59) and pass
([run 51779194647](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51779194647)).
The `gds` workflow runs 80 of the tests
that existed at the freeze, one after another, and all pass.

<!-- second tests: begin, written by scripts/second_gates.py -->

**The second reader's tests, without delays: 366 of 366 pass** in CI
([run 52798523120](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52798523120)), from 85 modules
(`test_cross_*` and `test_blind_*`), on commit `6088f47`. The netlist is the frozen one, and
its SHA-256 is compared first. A test counts only if it ran and passed there.

6 did not pass at first. They ran once more, each alone ([run 52828142370](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52828142370), [run 52835529822](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52835529822), [run 52861308609](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/52861308609)):

| Test | First | Why | Alone |
| --- | --- | --- | --- |
| `test_cross_usb_break_chip.cross_usb_break_idle` | not shown |  | passed |
| `test_cross_usb_break_chip.cross_usb_break_long_stop` | not shown |  | passed |
| `test_cross_usb_break_chip.cross_usb_break_reset` | not shown |  | passed |
| `test_cross_usb_break_chip.cross_usb_break_reset_old_report` | not shown |  | passed |
| `test_cross_usb_break_chip.cross_usb_break_silence` | not shown |  | passed |
| `test_cross_usb_break_chip.cross_usb_break_stops` | failed | ([], []) assert 38747479256.0 < (14 * 1000000000)  +  where 38747479256.0 = now() | passed |

<!-- second tests: end -->

The test that failed compares with the time since the simulation began, and others had run before it in the
same simulation. It fails in the same way on the RTL then. `scripts/chip_modules.py` now gives it a job of its own.
The other five were in the same job, so the first run does not show them.

**SDF slow corner: 104 of 104 chip tests pass**, at `nom_slow_1p08V_125C` and the
tests' 60 MHz clock, in the same run as EQY.
The newest run, of 2027-01-01, passed 107 of 107 ([evidence](evidence.md)).
The breakpoint programs, the CAN node and two of the ping tests are among
them. Of the 207 tests of the first run above, 108 did not run here. 26 are the demo-board and
lookup-table modules, which are 275 ms of line time. 82 are marked RTL only.
An earlier run on the 3.1.0rc1 layout passed 73 of 73
([run 51035116771](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/51035116771)), with this report:

```text
Annotating 83476 cell paths, 88181 interconnects, 32 SRAM outputs
Verified 83476 elaborated cells delays
Verified 88213 elaborated links delays
```

Icarus does not enforce the timing checks. Static timing for this layout
shows setup and hold met in every corner (slow setup +0.890 ns, fast hold
+0.091 ns).

## Previous v1.4 layout with B-02

Inputs: the `GDS_logs` artifact of CI
[gds run 50853495624](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/50853495624)
on `609ec97`. Tools: OSS CAD Suite 2026-12-21 (Yosys
and EQY), Icarus Verilog 12.0, cocotb 2.1.0, Verilator 5.038, in a cloud
container.

```text
3964163ec66edfb73d52f819495b33b8219bda987042f622f4020ddd37c0a7fd  src/chameleon.v
656b1ab35677ffdfb37bb0ca95bc4a78a6265b6765fb0ef3fd40b21fb356d1bb  final/nl/tt_um_vignesh_nagarajan_vn_chameleon.nl.v
```

**EQY: equivalent.** All 4,414 state bits match, with no RTL-only
inputs, and all six partitions pass in 49 s. The method is the one in the
B-01 section below.

```text
chip.uo_out       PASS
chip.uio_out      PASS
chip.uio_oe       PASS
chip.next_0000    PASS
chip.reset_0000   PASS
chip.clock_0000   PASS
EQY: Successfully proved designs equivalent
```

**SDF slow corner: 34 of 34 chip tests pass, with 0 timing or SDF diagnostics.** `nom_slow_1p08V_125C` at the chip tests'
60 MHz clock, the 34 chip tests of the B-02 run. All delays bound and
checked:

```text
Annotating 82580 cell paths, 87419 interconnects, 32 SRAM outputs
Verified 82580 elaborated cells delays
Verified 87451 elaborated links delays
```

Icarus does not enforce the 4,415 TIMINGCHECK blocks, so this is a
propagation-delay simulation. Static timing for the same layout shows
setup and hold met in every corner (slow setup +0.253 ns, fast hold
+0.088 ns).

**Coverage: line 95.01% (5,748 of 6,050), toggle 75.84% (33,047 of
43,577),** from the 61 RTL chip tests on the same RTL, with the SRAM model
and testbench excluded ([coverage/summary.txt](coverage/summary.txt)). The
34 tests of the B-02 run reached 36.50% of lines and 64.70% of toggles; the
crossbar sweep, host register and lane matrix tests account for the rise.
The missed lines are traced since: 18 more chip tests reach all of them, and
the toggle count is explained by group ([coverage/README.md](coverage/README.md)).
That page also keeps this run's numbers. The summary file now holds the
later run.

## Earlier: B-01 layout

These results cover the first frozen ISA with the B-01 fix. They predate
the v1.4 hardware.

### Inputs and provenance

The default layout directory is `~/build/chameleon/runs/wokwi/final`.
Set `BUILD` to the project directory above `runs` for another local build.
Keep the matching Yosys synthesis step and PDK. The scripts print the
scratch directories for the logs. No command runs a harden.

The local build metadata names `0b70c0ac`. The GitHub
[gds run 50710868472](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/50710868472)
names `aa30338`. The input RTL and the final logical netlist match the
downloaded submission byte for byte. Their SHA-256 digests follow.

```text
0c13f13cc03a0cc172416c5727a6c00e891c904ebd720568414961a0eda39dd3  src/chameleon.v
f5855241b4a03d0a07c7f6a3161769ab886759d20f61cb8f67a85f04262d51cd  final/nl/tt_um_vignesh_nagarajan_vn_chameleon.nl.v
```

```sh
gh run list --workflow gds
gh run download 50710868472 -n tt_submission -n gatelevel_test_results -n precheck_reports -D test/sim_build/ci50710868472
```

That run passed 10 prechecks. Its gate-level XML has 17 passes and one
`<skipped message="Test was skipped" />` for `chip_uart_tx_sigrok`.
[Later RTL CI](https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC/actions/runs/50735215514)
reported `TESTS=23 PASS=23 FAIL=0 SKIP=0` including UART.
The results below are local.

### L9 · Logical equivalence

Yosys 0.71+245 (db1aa28dd), EQY v0.71-3-gd35005d, ABC via SBY.
[Run script](../scripts/eqy.sh) and [configuration](../eqy/chip.eqy).

The SRAM uses `src/sram_bb.v` on both sides. Its read data is a shared
arbitrary input. Its request and control pins are compared as outputs.
The script drops physical-only cells and reads buffer logic from Liberty.
Yosys flattens the designs. Boolean simplification merges five duplicate
flops and removes a constant bit. [State matching](../eqy/state.py)
uses preserved names and source locations from the same run's
`*-yosys-synthesis/*.nl.v.json`. A changed synthesis naming convention
or an ambiguous mapping can stop the script.

All 3,937 state bits match. Both copies receive the same arbitrary current
state after reset polarity normalization. EQY checks the outputs and every
clock, reset and next-state equation. This establishes the digital transition
relation for matching states. It assumes the SRAM contract and equivalent
initialization. It cannot prove the memory array or physical timing.

The first split produced counterexamples with inconsistent internal
cut points. Keeping the SRAM requests and next state together closed the
proof. The final `partitions.tsv` contains all six results.

```text
chip.uo_out       PASS
chip.uio_out      PASS
chip.uio_oe       PASS
chip.next_0000    PASS
chip.reset_0000   PASS
chip.clock_0000   PASS
EQY: Successfully proved designs equivalent
```

### L5 · Slow-corner gate simulation

Icarus Verilog 13.0 stable, cocotb 2.1.0, IHP SG13CMOS5L.
The [wrapper](../scripts/sdf_sim.sh) copies the chip bench, uses its
`GATES=yes` path and suppresses the waveform dump in the copy. It uses
`nom_slow_1p08V_125C` and the chip tests' 16,666 ps clock (about 60 MHz).
Set `SDF_JOBS` to split the registered modules among workers. Default 1.

An early direct annotation attempt gave
`SDF ERROR: cell.sdf:9752: Unable to match ModPath A1 -> Y`.
[The translator](../scripts/sdf_prepare.py) instead binds the SDF
rise and fall delays at elaboration. It takes the maximum entry and
combines conditional variants by the largest delay per edge. It retains
IHP logic, inserts specify paths and models each wire endpoint and SRAM
data output with a delayed assignment. The [runner](../scripts/sdf_run.py)
checks the two histograms of compiled delay pairs against the source
values. That check detects missing or altered values but cannot detect
two delays swapped between endpoints.

```text
Annotating 74975 cell paths, 79305 interconnects, 32 SRAM outputs
Verified 74975 elaborated cells delays
Verified 79337 elaborated links delays
```

Icarus does not enforce the 3,938 SDF TIMINGCHECK blocks. No timing
diagnostic appeared in completed tests. This is a propagation-delay
simulation. Separate static timing results from `final/metrics.csv`
show zero setup and zero hold violations at this corner. Worst slacks
are +1.140 ns setup and +0.586 ns hold.

The runs overlap. Count each distinct cocotb pass once. The original
suite started before registration of the board test. Two more workers
used the same compiled model with selected modules, including bring-up.

**20 of 24 distinct tests passed at the snapshot.** No failures or
skips in the completed tests. Four results are pending. The full
slow-corner suite is not yet green.

```text
PASS chip_id_and_program_memory chip_uart_tx_sigrok chip_debug_and_flags
PASS chip_uart_rx chip_spi_controller chip_spi_stream chip_spi_target
PASS chip_i2c_controller chip_i2c_target chip_crossbar_registers
PASS chip_crossbar_passthrough chip_crossbar_uart_bridge
PASS chip_lane_registers chip_lane_uart_loop chip_usb_ls_data0 chip_usb_ls_rx
PASS chip_swd chip_sniff_and_mitm chip_ws2812 chip_bringup
PENDING chip_can_tx chip_four_protocols_at_once chip_jtag chip_ps2_device
```

### L6 · RTL coverage

Verilator 5.055 devel rev v5.054-621-gdca5d296d (mod), cocotb 2.1.0.
[The coverage wrapper](../scripts/coverage.sh) ran the chip suite with
`--coverage-line --coverage-toggle --coverage-underscore`. The last
flag includes internal Hardcaml names. Without it the initial run counted
only 90 toggle directions. The final run passed all 24 tests. No skips.

| Measure | Hit | Total | Percent |
| --- | ---: | ---: | ---: |
| Instrumented lines | 3,309 | 7,076 | 46.76% |
| Bit transition directions | 48,797 | 81,232 | 60.07% |

[The report](coverage/summary.txt) includes the RTL digest and missed
line ranges. The [parser](../scripts/coverage_report.py) counts nonzero
DA lines from the line-only LCOV export. It counts both bit directions
separately in the raw toggle records. Both include reset and only count
`src/chameleon.v`. The bench and SRAM model are excluded. These figures
do not measure functional coverage of the ISA.
