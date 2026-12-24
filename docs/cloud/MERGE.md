# To merge the branch `cloud/firmware-checks`

The branch only adds files. Nothing in `hw/`, `src/`, `tools/` or a sealed
program's folder is changed. All results are simulations. This page has what a
merge should add to the pages that exist.

## Open findings

| Finding | Program | What | Test, marked `expect_fail` |
|---|---|---|---|
| CF-1 | `modbus` | A host that answers at once starts the reply 3.46 character times after the request at 19200 bit/s. The Modbus serial line guide asks for 3.5 | `test/test_cross_modbus_reply_chip.py` |
| CF-2 | `dali_controller` | Two gears that both answer 0xFF, 1.1 to 1.6 half bits apart, give 0xFF and not 0x200 as the README says | `test/test_cross_dali_overlap_chip.py` |
| CF-3 | `tlc5620`, DAC side | A whole frame is lost when LDAC falls up to 170 ns before the last CLK edge and a LOAD pulse of 250 ns follows 500 ns after CLK falls. LOAD is seen only if it is still low about 1.1 us after CLK fell. FV-14 was the same path and its fix left this case. Found with `BLIND_SEED` 103 and 107 | `test/test_cross_tlc5620_load_chip.py` |

All three programs are on the sealed list. A fix changes the folder and voids the
saved score, so `scripts/blind_score.py` has to run again afterwards. After a fix
the `expect_fail=True` has to go, or the test fails.

Without a fix, three sentences for the READMEs or for `docs/limitations.md`:

- `modbus`: the host must wait half a character more before it answers.
- `dali`: two gears that answer yes at nearly the same time can look like one.
- `tlc5620`: the DAC side needs 200 ns between a fall of LDAC and the last CLK edge
  of a frame, or a LOAD pulse of 600 ns.

## Sentences for the pages

The links are written for the page they go to, so they do not work here.

**README.md**, "Outside judges": "Eight of the sealed protocols have a second
judge besides sigrok: the Linux kernel's infrared decoders, pymodbus,
python-dali, rtl_433 and multimon-ng
([second judges](docs/second-judges.md))."

**docs/limitations.md**, row "Sealed list": "Eleven slow protocols also ran
once at their real rate ([real-rate.md](real-rate.md))." A new row, "Firmware
tests": "Of 330 random one-word changes in the programs, the tests noticed 247.
64 of the other 83 have no effect, by one reader's verdict, and 18 showed holes
that new tests close. In a second sample of 132 changes, 4 more holes appeared
([mutation-firmware.md](mutation-firmware.md))."

**docs/verification.md**, table of layers:

| Layer | What it checks | Numbers |
|---|---|---|
| Firmware mutation | One instruction word changed at a time in 66 program files, judged by the two chip tests of the protocol | 247 of 330 noticed, 64 have no effect, 18 holes closed. Second sample: 105 of 132 noticed, 22 have no effect, 4 holes closed ([mutation-firmware.md](mutation-firmware.md)) |
| Second outside judges | Linux infrared decoders, pymodbus, python-dali, rtl_433, multimon-ng | 8 sealed protocols and 3 new ones ([second-judges.md](second-judges.md)) |
| Real rate | Slow protocols at the divider a user would set, in Verilator, read by sigrok | 11 protocols ([real-rate.md](real-rate.md)) |
| More seeds | The tests with random data, on seeds 101 and up | 12 whole rounds and part of a 13th, 1704 tests passed, 2 failed, both CF-3 ([seed-runs.md](seed-runs.md)) |

**docs/writeup.md**, after "a decoder can be more tolerant than a standard":
"So eight of them got a second judge. The Linux kernel read the infrared
remotes, pymodbus talked to the Modbus programs, and python-dali gave addresses
to lamps through the chip. Each judge read the chip's messages. Connecting them still showed two faults that the tests with sigrok
had missed: a Modbus answer that can come too early, and two lamps that can pass
for one."

**docs/writeup.md**, new protocols: "Three more protocols came after the
freeze and have judges other than sigrok: a pager transmitter, packet radio
with a synthesized sine, and weather sensors of two makers from one program
with two tables. From the first look at the format to the first message that
the judge read, the container's clock counted 105, 27 and 173 seconds."

**docs/ai-log.md**: "Cloud session (2026-12-24): one session in a clean
container worked on the branch `cloud/firmware-checks` while another session
worked on the repository. It added files only. It read the programs it changed
for the mutation run and their tests. It wrote the judge scripts, three new
programs with their tests, and the tests for the holes. So the tests of the
three new programs are by the author of the programs. It found CF-1, CF-2 and
CF-3 and fixed none of them."

## Generated pages

These go stale because of the new folders and tests. Checked in a scratch
merge with `main` at `be75ef9`.

| Page | Command |
|---|---|
| `docs/lane-matrix.md` and its figure | `python3 scripts/lane_matrix.py` (17 of 102 programs use a lane) |
| `docs/rates.md` | `python3 scripts/rates.py --render` (four new rows, "no sweep is defined") |
| `docs/evidence.md` | `python3 scripts/evidence.py --fetch` after a CI run on `main`, for the new test count |

`scripts/bench.py --check` passes after the merge, and `scripts/evidence.py --check`
until new CI results are fetched. `scripts/blind_score.py --check` cannot be
judged here: it needs the full git history, and this clone is shallow. It has to
run once on the owner's computer. No sealed folder is changed, so nothing should
be stale. `demos/breakpoints/wires.py --check` was
not run; no file it uses is changed.

## The last check

`scripts/check_jobs.py --no-ocaml --only "_mutants_chip|cross_(ax25|pocsag|ook_sensor|modbus_reply|dali_overlap|tlc5620_load)_chip"`:
22 of 22 modules, 39 chip tests, 182 s on four cores. Three of the 39 are the
expected failures of CF-1 to CF-3. `scripts/check_jobs.py` finds the modules by
itself, so CI runs them after a merge. The whole `scripts/check.sh` was not run
on this branch.
